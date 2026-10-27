from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


def test_production_requires_postgres_secret_https_and_remote_storage():
    settings = Settings(database_url="sqlite://", environment="production")
    with pytest.raises(ValueError):
        create_app(settings)
    settings = replace(settings, database_url="postgresql://user:pass@invalid/db",
                       admin_auth_secret="x" * 40, cors_allowed_origins="https://admin.test")
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        create_app(settings)
    settings = replace(settings, storage_backend="supabase", supabase_url="https://storage.test",
                       supabase_service_role_key="test-only")
    for origin in ("*", "http://admin.test", "https://*.test"):
        with pytest.raises(ValueError, match="CORS"):
            create_app(replace(settings, cors_allowed_origins=origin))
    app = create_app(settings)
    app.state.engine.dispose()


def test_multiple_environment_origins_apply_to_cors_and_mutation_boundary(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'cors.db'}")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://one.test, https://two.test")
    app = create_app(Settings.from_environment())
    with TestClient(app) as client:
        for origin in ("https://one.test", "https://two.test"):
            response = client.options("/api/v1/admin/auth/login", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
            })
            assert response.headers["access-control-allow-origin"] == origin
            response = client.post("/api/v1/admin/auth/login", headers={"Origin": origin},
                                   json={"email": "absent@test.invalid", "password": "invalid"})
            assert response.status_code == 401
        assert client.post("/api/v1/admin/auth/login", headers={"Origin": "https://evil.test"},
                           json={"email": "absent@test.invalid", "password": "invalid"}
                           ).status_code == 403


def test_unexpected_failure_does_not_log_exception_secrets(caplog):
    app = create_app(Settings(database_url="sqlite://"))

    @app.get("/test-failure")
    def failure():
        raise RuntimeError("private-password bearer-token database-url")

    with TestClient(app) as client:
        response = client.get("/test-failure?token=private-query")
        assert response.status_code == 500
        assert response.json() == {"detail": "Internal server error"}
    assert "RuntimeError" in caplog.text
    for secret in ("private-password", "bearer-token", "database-url", "private-query"):
        assert secret not in caplog.text
