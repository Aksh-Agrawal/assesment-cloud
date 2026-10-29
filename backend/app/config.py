"""Environment-backed backend configuration."""

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class Settings:
    """Environment configuration shared by development and production."""

    database_url: str
    profile_link_ttl_seconds: int = 600
    pairing_code_ttl_seconds: int = 600
    update_catalog_directory: Path = BACKEND_ROOT / "releases"
    content_storage_path: Path = BACKEND_ROOT / "runtime" / "content"
    environment: str = "development"
    admin_auth_secret: str = ""
    web_origin: str = "http://localhost:3000"
    cors_allowed_origins: str = ""
    log_level: str = "info"
    db_pool_size: int = 5
    db_max_overflow: int = 5
    storage_backend: str = "local"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "assessment-packs"
    max_upload_bytes: int = 25 * 1024 * 1024
    online_seconds: int = 900
    release_public_keys: str = "{}"

    @property
    def allowed_origins(self) -> list[str]:
        return list(dict.fromkeys(
            item.strip() for item in (self.cors_allowed_origins or self.web_origin).split(",")
            if item.strip()
        ))

    @classmethod
    def from_environment(cls) -> "Settings":
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            database_url = f"sqlite:///{(BACKEND_ROOT / 'dev.db').as_posix()}"
        return cls(
            database_url=database_url,
            environment=os.environ.get("ENVIRONMENT", "development"),
            admin_auth_secret=os.environ.get("ADMIN_AUTH_SECRET", ""),
            web_origin=os.environ.get("WEB_ORIGIN", "http://localhost:3000"),
            cors_allowed_origins=os.environ.get("CORS_ALLOWED_ORIGINS", ""),
            log_level=(os.environ.get("LOG_LEVEL") or "info").lower(),
            db_pool_size=int(os.environ.get("DB_POOL_SIZE") or "5"),
            db_max_overflow=int(os.environ.get("DB_MAX_OVERFLOW") or "5"),
            storage_backend=os.environ.get("STORAGE_BACKEND", "local"),
            supabase_url=os.environ.get("SUPABASE_URL", ""),
            supabase_service_role_key=os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
            supabase_storage_bucket=os.environ.get("SUPABASE_STORAGE_BUCKET", "assessment-packs"),
            max_upload_bytes=int(os.environ.get("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024))),
            release_public_keys=os.environ.get("RELEASE_PUBLIC_KEYS", "{}"),
            profile_link_ttl_seconds=int(os.environ.get("PROFILE_LINK_TTL_SECONDS", "600")),
            pairing_code_ttl_seconds=int(os.environ.get("ASSESS_PAIRING_CODE_TTL_SECONDS", "600")),
            update_catalog_directory=Path(
                os.environ.get("ASSESS_UPDATE_CATALOG", str(BACKEND_ROOT / "releases"))
            ),
            content_storage_path=Path(
                os.environ.get("CONTENT_STORAGE_PATH", str(BACKEND_ROOT / "runtime" / "content"))
            ),
        )
