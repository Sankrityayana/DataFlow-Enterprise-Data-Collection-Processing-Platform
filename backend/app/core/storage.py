import hashlib
from pathlib import Path
from typing import Protocol

import httpx

from app.core.settings import get_settings


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> str: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...


def content_key(prefix: str, data: bytes, filename: str) -> str:
    # The digest makes the same bytes land on the same key, and the name is never a path.
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "._-")[:80]
    # Collapse dot runs so a fragment can never read as a parent-directory hop.
    while ".." in safe:
        safe = safe.replace("..", ".")
    safe = safe.strip(".")
    digest = hashlib.sha256(data).hexdigest()[:32]
    return f"{prefix}/{digest}/{safe or 'upload'}"


class LocalStorage:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _resolve(self, key: str) -> Path:
        target = (self.root / key).resolve()
        # Keys are generated, but a traversal attempt must still fail loudly rather than read /etc.
        if not target.is_relative_to(self.root.resolve()):
            raise ValueError("storage key escapes the root")
        return target

    def put(self, key: str, data: bytes) -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()


class SupabaseStorage:
    # Written against the Storage API but never executed here: the sandbox cannot reach
    # *.supabase.co. Treat it as unverified until a live upload proves it.
    def __init__(self, url: str, service_key: str, bucket: str):
        self.url = url.rstrip("/")
        self.service_key = service_key
        self.bucket = bucket

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.service_key}", "apikey": self.service_key}

    def put(self, key: str, data: bytes) -> str:
        response = httpx.post(
            f"{self.url}/storage/v1/object/{self.bucket}/{key}",
            headers={**self._headers(), "Content-Type": "application/octet-stream"},
            content=data,
            timeout=60.0,
        )
        response.raise_for_status()
        return key

    def get(self, key: str) -> bytes:
        response = httpx.get(
            f"{self.url}/storage/v1/object/{self.bucket}/{key}",
            headers=self._headers(),
            timeout=60.0,
        )
        response.raise_for_status()
        return response.content

    def exists(self, key: str) -> bool:
        response = httpx.head(
            f"{self.url}/storage/v1/object/{self.bucket}/{key}",
            headers=self._headers(),
            timeout=30.0,
        )
        return response.status_code == 200


def get_storage() -> Storage:
    settings = get_settings()
    if settings.supabase_url and settings.supabase_service_key:
        return SupabaseStorage(
            settings.supabase_url, settings.supabase_service_key, settings.supabase_bucket
        )
    return LocalStorage(settings.storage_root)
