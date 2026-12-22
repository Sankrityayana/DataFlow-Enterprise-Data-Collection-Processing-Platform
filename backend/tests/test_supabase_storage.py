import httpx
import pytest

from app.core import storage as storage_module
from app.core.settings import get_settings
from app.core.storage import LocalStorage, SupabaseStorage, get_storage


class FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b""):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", "https://example.test")
            raise httpx.HTTPStatusError(
                "failed", request=request, response=httpx.Response(self.status_code)
            )


@pytest.fixture
def adapter():
    return SupabaseStorage("https://project.supabase.co/", "service-key", "dataflow")


def test_put_posts_the_bytes_with_auth_headers(monkeypatch, adapter):
    calls = []

    def fake_post(url, headers=None, content=None, timeout=None):
        calls.append((url, headers, content))
        return FakeResponse(200)

    monkeypatch.setattr(storage_module.httpx, "post", fake_post)
    assert adapter.put("datasets/1/x.csv", b"id\n1\n") == "datasets/1/x.csv"
    url, headers, content = calls[0]
    assert url == "https://project.supabase.co/storage/v1/object/dataflow/datasets/1/x.csv"
    assert headers["Authorization"] == "Bearer service-key"
    assert headers["apikey"] == "service-key"
    assert content == b"id\n1\n"


def test_put_raises_when_storage_rejects_it(monkeypatch, adapter):
    monkeypatch.setattr(storage_module.httpx, "post", lambda *a, **k: FakeResponse(403))
    with pytest.raises(httpx.HTTPStatusError):
        adapter.put("k", b"x")


def test_get_returns_the_bytes(monkeypatch, adapter):
    monkeypatch.setattr(storage_module.httpx, "get", lambda *a, **k: FakeResponse(200, b"payload"))
    assert adapter.get("k") == b"payload"


def test_get_raises_when_missing(monkeypatch, adapter):
    monkeypatch.setattr(storage_module.httpx, "get", lambda *a, **k: FakeResponse(404))
    with pytest.raises(httpx.HTTPStatusError):
        adapter.get("k")


def test_exists_is_true_only_on_200(monkeypatch, adapter):
    monkeypatch.setattr(storage_module.httpx, "head", lambda *a, **k: FakeResponse(200))
    assert adapter.exists("k")
    monkeypatch.setattr(storage_module.httpx, "head", lambda *a, **k: FakeResponse(404))
    assert not adapter.exists("k")


def test_local_storage_is_used_without_supabase_settings():
    assert isinstance(get_storage(), LocalStorage)


def test_supabase_storage_is_used_when_configured(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "service-key")
    get_settings.cache_clear()
    assert isinstance(get_storage(), SupabaseStorage)
