import httpx
import pytest

from backend.app.services import storage


def test_bulk_upload_resumes_after_connection_reset(monkeypatch):
    waits = []
    calls = []
    monkeypatch.setattr(storage, "sleep", waits.append)
    payload = b"figure"

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, content=payload)
        assert request.headers["x-upsert"] == "false"
        assert request.content == payload
        if len(calls) == 1:
            raise httpx.ConnectError("connection reset", request=request)
        return httpx.Response(409)

    with storage.SupabaseStorageBackend(
        "https://test.supabase.co", "sb_secret_test", "assessment-packs",
        transport=httpx.MockTransport(handle),
    ) as backend:
        backend.put("figure.png", payload)

    assert calls == ["POST", "POST", "GET"]
    assert waits == [1]


def test_bulk_upload_retries_transient_status_but_rejects_different_bytes(monkeypatch):
    waits = []
    monkeypatch.setattr(storage, "sleep", waits.append)
    statuses = iter([503, 409])

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, content=b"existing different bytes")
        assert request.headers["x-upsert"] == "false"
        return httpx.Response(next(statuses))

    with storage.SupabaseStorageBackend(
        "https://test.supabase.co", "sb_secret_test", "assessment-packs",
        transport=httpx.MockTransport(handle),
    ) as backend, pytest.raises(httpx.HTTPStatusError) as caught:
        backend.put("figure.png", b"new bytes")

    assert caught.value.response.status_code == 409
    assert waits == [1]


def test_bulk_upload_retry_limit(monkeypatch):
    waits = []
    monkeypatch.setattr(storage, "sleep", waits.append)

    def handle(request):
        raise httpx.ConnectError("connection reset", request=request)

    with storage.SupabaseStorageBackend(
        "https://test.supabase.co", "sb_secret_test", "assessment-packs",
        transport=httpx.MockTransport(handle),
    ) as backend, pytest.raises(httpx.ConnectError):
        backend.put("figure.png", b"figure")

    assert waits == [1, 2, 4, 8]
