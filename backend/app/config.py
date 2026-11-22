"""Environment-backed backend configuration."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def validate_frontend_url(url: str, *, environment: str = "development") -> str:
    """Validate and normalize public frontend base URL.

    Ensures http/https scheme, rejects loopback/localhost in production,
    and strips trailing slashes to guarantee clean path joins.
    """
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        if environment == "production":
            raise ValueError("PUBLIC_FRONTEND_URL is required in production and cannot be empty")
        return "http://localhost:3000"

    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"Invalid PUBLIC_FRONTEND_URL '{cleaned}': must include http:// or https:// with a valid domain/host."
        )

    hostname = (parsed.hostname or "").lower()
    if environment == "production":
        if parsed.scheme != "https":
            raise ValueError(f"Production PUBLIC_FRONTEND_URL must use https:// (got '{cleaned}').")
        if hostname in {"localhost", "127.0.0.1", "0.0.0.0"} or hostname.endswith(".local"):
            raise ValueError(
                f"Production PUBLIC_FRONTEND_URL cannot be localhost or loopback (got '{cleaned}')."
            )

    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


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
    public_frontend_url: str = ""
    web_origin: str = ""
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
    password_reset_ttl_seconds: int = 900
    recovery_email_verified: bool = False
    recovery_smtp_host: str = ""
    recovery_smtp_port: int = 587
    recovery_smtp_user: str = ""
    recovery_smtp_password: str = ""
    recovery_smtp_from: str = ""

    def __post_init__(self) -> None:
        if not 60 <= self.password_reset_ttl_seconds <= 1800:
            raise ValueError("PASSWORD_RESET_TTL_SECONDS must be between 60 and 1800")
        url = (self.public_frontend_url or self.web_origin or "").strip().rstrip("/")
        if not url:
            if self.environment == "production":
                first_origin = next(
                    (o.strip() for o in self.cors_allowed_origins.split(",") if o.strip().startswith("https://") and "*" not in o),
                    ""
                )
                if first_origin:
                    url = first_origin
            else:
                url = "http://localhost:3000"
        elif self.environment == "production":
            url = validate_frontend_url(url, environment="production")
        else:
            url = validate_frontend_url(url, environment="development")

        object.__setattr__(self, "public_frontend_url", url)
        if not self.web_origin:
            object.__setattr__(self, "web_origin", url)
        else:
            object.__setattr__(self, "web_origin", self.web_origin.strip().rstrip("/"))

    @property
    def allowed_origins(self) -> list[str]:
        return list(dict.fromkeys(
            item.strip() for item in (self.cors_allowed_origins or self.web_origin or self.public_frontend_url).split(",")
            if item.strip()
        ))

    @classmethod
    def from_environment(cls) -> "Settings":
        database_url = os.environ.get("DATABASE_URL")
        if not database_url:
            database_url = f"sqlite:///{(BACKEND_ROOT / 'dev.db').as_posix()}"
        env = os.environ.get("ENVIRONMENT", "development")
        raw_frontend = (
            os.environ.get("PUBLIC_FRONTEND_URL")
            or os.environ.get("WEB_ORIGIN")
            or ""
        )
        if env == "production" and not raw_frontend and not os.environ.get("CORS_ALLOWED_ORIGINS"):
            raise ValueError("PUBLIC_FRONTEND_URL is required in production and cannot fall back to localhost")

        return cls(
            database_url=database_url,
            environment=env,
            admin_auth_secret=os.environ.get("ADMIN_AUTH_SECRET", ""),
            public_frontend_url=raw_frontend,
            web_origin=raw_frontend,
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
            password_reset_ttl_seconds=int(os.environ.get("PASSWORD_RESET_TTL_SECONDS", "900")),
            recovery_email_verified=os.environ.get("RECOVERY_EMAIL_VERIFIED", "false").lower() == "true",
            recovery_smtp_host=os.environ.get("RECOVERY_SMTP_HOST", ""),
            recovery_smtp_port=int(os.environ.get("RECOVERY_SMTP_PORT", "587")),
            recovery_smtp_user=os.environ.get("RECOVERY_SMTP_USER", ""),
            recovery_smtp_password=os.environ.get("RECOVERY_SMTP_PASSWORD", ""),
            recovery_smtp_from=os.environ.get("RECOVERY_SMTP_FROM", ""),
            profile_link_ttl_seconds=int(os.environ.get("PROFILE_LINK_TTL_SECONDS", "600")),
            pairing_code_ttl_seconds=int(os.environ.get("ASSESS_PAIRING_CODE_TTL_SECONDS", "600")),
            update_catalog_directory=Path(
                os.environ.get("ASSESS_UPDATE_CATALOG", str(BACKEND_ROOT / "releases"))
            ),
            content_storage_path=Path(
                os.environ.get("CONTENT_STORAGE_PATH", str(BACKEND_ROOT / "runtime" / "content"))
            ),
        )
