"""Private exact-byte object storage; credentials stay on the server."""

import os
import re
import tempfile
from pathlib import Path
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

    def put(self, key: str, data: bytes) -> None:
        with httpx.Client(transport=self.transport, timeout=30) as client:
            response = client.post(
                f"{self.url}/{safe_key(key)}",
                content=data,
                headers={
                    **self.headers,
                    "Content-Type": "application/octet-stream",
                    "x-upsert": "false",
                },
            )
            # Hash-addressed objects can already exist after a retry.
            if response.status_code in (400, 409):
                if self.get(key) == data:
                    return
            response.raise_for_status()

    def get(self, key: str) -> bytes:
        with httpx.Client(transport=self.transport, timeout=30) as client:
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
