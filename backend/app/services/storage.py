"""Private exact-byte object storage; credentials stay on the server."""

import os
import re
import tempfile
from contextlib import nullcontext
from pathlib import Path
from time import sleep
from typing import Protocol
from urllib.parse import quote

import httpx


def safe_key(key: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", key):
        raise ValueError("Unsafe storage key")
    return key


class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorageBackend:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        result = (self.root / safe_key(key)).resolve()
        if result.parent != self.root:
            raise ValueError("Unsafe storage key")
        return result

    def put(self, key: str, data: bytes) -> None:
        destination = self.path(key)
        self.root.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, destination)
        finally:
            Path(name).unlink(missing_ok=True)

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)


class SupabaseStorageBackend:
    _RETRYABLE_UPLOAD_STATUS = {408, 429, 500, 502, 503, 504}

    def __init__(self, url: str, service_key: str, bucket: str, *, transport=None):
        if not url.startswith("https://") or not service_key:
            raise ValueError("Supabase HTTPS URL and server secret key required")
        self.url = f"{url.rstrip('/')}/storage/v1/object/{quote(bucket, safe='')}"
        self.headers = {"apikey": service_key}
        # Modern secret keys are not JWTs. Only legacy service-role JWTs belong
        # in Authorization; the gateway authenticates modern keys via apikey.
        if not service_key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {service_key}"
        self.transport = transport
        self._upload_client: httpx.Client | None = None

    def __enter__(self):
        if self._upload_client is not None:
            raise RuntimeError("Storage upload session is already open")
        self._upload_client = httpx.Client(transport=self.transport, timeout=30)
        return self

    def __exit__(self, *_exc):
        client = self._upload_client
        self._upload_client = None
        if client is not None:
            client.close()

    def _client(self):
        if self._upload_client is not None:
            return nullcontext(self._upload_client)
        return httpx.Client(transport=self.transport, timeout=30)

    def put(self, key: str, data: bytes) -> None:
        url = f"{self.url}/{safe_key(key)}"
        # Bulk publication can safely replay immutable, non-upserting writes.
        attempts = 5 if self._upload_client is not None else 1
        with self._client() as client:
            for attempt in range(attempts):
                try:
                    response = client.post(
                        url, content=data, headers={
                            **self.headers,
                            "Content-Type": "application/octet-stream",
                            "x-upsert": "false",
                        },
                    )
                    if response.status_code in (400, 409):
                        # A previous request may have completed before its connection reset.
                        try:
                            if self.get(key) == data:
                                return
                        except FileNotFoundError:
                            pass
                    response.raise_for_status()
                    return
                except httpx.HTTPStatusError as error:
                    if (attempt + 1 == attempts
                            or error.response.status_code not in self._RETRYABLE_UPLOAD_STATUS):
                        raise
                except httpx.TransportError:
                    if attempt + 1 == attempts:
                        raise
                sleep(2 ** attempt)

    def get(self, key: str) -> bytes:
        with self._client() as client:
            response = client.get(f"{self.url}/{safe_key(key)}", headers=self.headers)
            if response.status_code == 404:
                raise FileNotFoundError(key)
            if response.status_code == 400:
                # The Storage download endpoint may wrap a missing key in HTTP 400.
                try:
                    error = response.json()
                except ValueError:
                    error = None
                if isinstance(error, dict) and error.get("code") == "NoSuchKey":
                    raise FileNotFoundError(key)
            response.raise_for_status()
            return response.content

    def delete(self, key: str) -> None:
        # Use the Storage API, never SQL DELETE against storage.objects.
        with httpx.Client(transport=self.transport, timeout=30) as client:
            response = client.request(
                "DELETE", self.url, json={"prefixes": [safe_key(key)]}, headers=self.headers
            )
            response.raise_for_status()


def make_storage(settings) -> ObjectStorage:
    if settings.storage_backend == "local":
        return LocalStorageBackend(settings.content_storage_path)
    if settings.storage_backend == "supabase":
        return SupabaseStorageBackend(
            settings.supabase_url,
            settings.supabase_service_role_key,
            settings.supabase_storage_bucket,
        )
    raise ValueError("Unknown STORAGE_BACKEND")
