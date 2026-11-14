"""Resumable, connection-pooled wrapper for Questraa's guarded JEE cloud publisher.

Place this file at the root of startup-cloud. It does not alter the prepared
pack directory, schema, authentication checks, or production publication guard.
Only the bulk Supabase Storage upload transport is replaced.
"""
from __future__ import annotations

import random
import sys
import time
from pathlib import Path

import httpx

from backend.app.services.storage import SupabaseStorageBackend, safe_key
from backend.tools import publish_jee_pi_cloud as publisher

EXPECTED_PACKS = 620
EXPECTED_QUESTIONS = 14219
EXPECTED_FIGURES = 5772
MAX_ATTEMPTS = 8
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524, 555}
UPLOAD_PACE_SECONDS = 0.10  # Modest pacing for high-volume Storage uploads.


class ResumableStorage(SupabaseStorageBackend):
    """Uploads original bytes; validates a remote object before skipping it."""

    def __init__(self, url, service_key, bucket, *, transport=None):
        super().__init__(url, service_key, bucket, transport=transport)
        self.count = 0
        self.client = self._open_client()

    def _open_client(self):
        return httpx.Client(
            transport=self.transport,
            timeout=httpx.Timeout(90.0, connect=20.0),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
            follow_redirects=False,
        )

    def close(self):
        self.client.close()

    def _reset_client(self):
        self.close()
        self.client = self._open_client()

    def _progress(self, key: str, state: str):
        self.count += 1
        # Space requests apart to avoid overwhelming upstream gateways.
        time.sleep(UPLOAD_PACE_SECONDS)
        if self.count % 100 == 0:
            print(f"Verified {self.count} Storage objects (last: {state}, {key})", flush=True)

    def put(self, key: str, data: bytes) -> None:
        url = f"{self.url}/{safe_key(key)}"
        headers = {
            **self.headers,
            "Content-Type": "application/octet-stream",
            "x-upsert": "false",
        }
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self.client.post(url, content=data, headers=headers)
                if response.status_code in (400, 409):
                    # Duplicate uploads or unknown completion status: compare
                    # the exact remote bytes, never trust the filename alone.
                    existing = self.client.get(url, headers=self.headers)
                    if existing.status_code in RETRYABLE_STATUS:
                        existing.raise_for_status()
                    if existing.status_code == 200 and existing.content == data:
                        self._progress(key, "already present")
                        return
                    raise RuntimeError(
                        f"Storage key {key} already exists with different data, "
                        f"or cannot be verified (GET status {existing.status_code}). "
                        "Refusing overwrite."
                    )
                response.raise_for_status()
                self._progress(key, "uploaded")
                return
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code not in RETRYABLE_STATUS or attempt == MAX_ATTEMPTS:
                    raise
                reason = f"HTTP {code}"
                ray = exc.response.headers.get("cf-ray")
                if ray:
                    reason += f" (Cloudflare ray {ray})"
            except httpx.TransportError as exc:
                if attempt == MAX_ATTEMPTS:
                    raise
                reason = type(exc).__name__
            # A reset can happen *after* Supabase stored the object. The next
            # POST is safe because a duplicate is verified via GET above.
            self._reset_client()
            delay = min(20.0, 0.5 * (2 ** (attempt - 1))) + random.uniform(0, 0.5)
            print(f"Transient {reason} for {key}; retry {attempt}/{MAX_ATTEMPTS - 1}", flush=True)
            time.sleep(delay)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(
            "Usage: python resume_jee_publication.py <prepared-folder> "
            "[--apply --rights-confirmed --confirm-project-ref REF]"
        )
    root = Path(sys.argv[1]).resolve()
    summary = publisher.inspect(root)
    expected = (EXPECTED_PACKS, EXPECTED_QUESTIONS, EXPECTED_FIGURES)
    actual = (summary["packs"], summary["questions"], summary["figures"])
    if actual != expected:
        raise SystemExit(
            f"Prepared release mismatch: expected {expected}, found {actual}. "
            "Aborting before production access."
        )
    instances = []

    def make_resumable_storage(settings):
        if settings.storage_backend != "supabase":
            raise RuntimeError("Expected production Supabase Storage backend")
        storage = ResumableStorage(
            settings.supabase_url,
            settings.supabase_service_role_key,
            settings.supabase_storage_bucket,
        )
        instances.append(storage)
        return storage

    publisher.make_storage = make_resumable_storage
    sys.argv = ["publish_jee_pi_cloud", *sys.argv[1:]]
    try:
        publisher.main()  # retain original target, rights, migration guards
    finally:
        for storage in instances:
            storage.close()


if __name__ == "__main__":
    main()
