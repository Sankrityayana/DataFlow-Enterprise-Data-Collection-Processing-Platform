import pytest

from app.api.deps import csrf_protect
from app.core.exceptions import ServiceError


class StubRequest:
    def __init__(self, method: str, cookies: dict, headers: dict):
        self.method = method
        self.cookies = cookies
        self.headers = headers


def test_safe_methods_are_not_checked():
    # Reads change nothing, so requiring a token there would break every page load.
    assert csrf_protect(StubRequest("GET", {}, {})) is None


def test_a_write_without_a_cookie_or_header_is_refused():
    with pytest.raises(ServiceError) as caught:
        csrf_protect(StubRequest("POST", {}, {}))
    assert caught.value.code == "CSRF_FAILED"


def test_a_matching_pair_is_accepted():
    request = StubRequest("POST", {"csrf_token": "abc"}, {"X-CSRF-Token": "abc"})
    assert csrf_protect(request) is None
