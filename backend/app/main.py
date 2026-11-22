"""FastAPI application factory and default development app."""

import logging
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.app.api.limits import RequestBodyLimitMiddleware
from backend.app.api.routes import (
    account_devices,
    admin,
    attempts,
    concepts,
    content,
    health,
    heartbeat,
    imports,
    institutes,
    jee_main,
    learning,
    library,
    mobile_upload,
    pairing,
    practice,
    profile_links,
    student,
    updates,
    uploads,
)
from backend.app.config import Settings
from backend.app.db.models import Base
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.auth import password_hash
from backend.app.services.password_recovery import configured_delivery
from backend.app.services.storage import make_storage
from backend.app.services.student_auth import PasswordAuthentication, StudentAuthentication


def create_app(
    settings: Settings | None = None,
    *,
    clock: Callable[[], datetime] | None = None,
    student_auth: StudentAuthentication | None = None,
    password_reset_delivery: Callable[[str, str], None] | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_environment()
    if resolved.environment == "production":
        if len(resolved.admin_auth_secret) < 32 or not resolved.database_url.startswith(
            ("postgresql", "postgres://")
        ):
            raise ValueError("Production requires PostgreSQL and a 32+ character ADMIN_AUTH_SECRET")
        if not resolved.allowed_origins or any(
            not origin.startswith("https://") or "*" in origin
            for origin in resolved.allowed_origins
        ):
            raise ValueError("Production CORS origins must be explicit HTTPS origins")
        if resolved.storage_backend != "supabase":
            raise ValueError("Production requires STORAGE_BACKEND=supabase")
        if not resolved.public_frontend_url or not resolved.public_frontend_url.startswith('https://') or any(h in resolved.public_frontend_url for h in ('localhost', '127.0.0.1', '0.0.0.0')):
            raise ValueError('Production requires an explicit HTTPS PUBLIC_FRONTEND_URL')
    if resolved.log_level not in {"debug", "info", "warning", "error", "critical"}:
        raise ValueError("Invalid LOG_LEVEL")
    logging.basicConfig(format="%(levelname)s %(name)s %(message)s")
    logger = logging.getLogger("assessment")
    logger.disabled = False
    logger.setLevel(resolved.log_level.upper())
    engine = create_database_engine(
        resolved.database_url, pool_size=resolved.db_pool_size,
        max_overflow=resolved.db_max_overflow,
    )

    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        # SQLite remains a zero-setup test/smoke mode. PostgreSQL schema is Alembic-owned.
        if engine.dialect.name == "sqlite":
            Base.metadata.create_all(engine)
        logger.info("Application started environment=%s storage=%s", resolved.environment,
                    resolved.storage_backend)
        try:
            yield
        finally:
            engine.dispose()
            logger.info("Application stopped")

    application = FastAPI(title="Assessment Cloud", version="0.1.0", lifespan=lifespan)
    application.state.settings = resolved
    application.state.engine = engine
    application.state.session_factory = create_session_factory(engine)
    application.state.clock = clock or (lambda: datetime.now(UTC))
    application.state.storage = make_storage(resolved)
    application.state.auth_secret = (
        resolved.admin_auth_secret or secrets.token_urlsafe(48)
    ).encode()
    application.state.student_auth = student_auth or PasswordAuthentication()
    application.state.password_reset_delivery = password_reset_delivery or configured_delivery(resolved)
    application.state.dummy_password_hash = password_hash(secrets.token_urlsafe(32))
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "Idempotency-Key",
            "X-Attempt-Payload-Version",
            "X-Pairing-Claim",
        ],
    )
    application.add_middleware(RequestBodyLimitMiddleware, settings=resolved)
    attempts_by_ip = defaultdict(deque)

    @application.middleware("http")
    async def security_boundary(request, call_next):
        path = request.url.path
        if path.startswith(("/api/v1/admin", "/api/v1/student")) and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            # Browser mutations require exact Origin. CLI clients have no ambient cookies.
            if origin not in resolved.allowed_origins and (
                origin is not None or request.cookies.get("assessment_session") or request.cookies.get("assessment_student_session")
            ):
                return JSONResponse({"detail": "Untrusted origin"}, status_code=403)
        if request.method == "POST" and (
            path.endswith("/auth/login") or path.endswith("/auth/register") or path.endswith("/auth/forgot-password") or path.endswith("/auth/reset-password") or path.endswith("/pairing/request") or path == "/api/v1/profile-links/claim" or path.endswith("/link-sessions") or path.endswith("/devices/preview") or path.endswith("/devices/connect") or "/institute-invitations/" in path
        ):
            key = (request.client.host if request.client else "unknown", path)
            now = time.monotonic()
            if len(attempts_by_ip) > 10000:
                for old_key in list(attempts_by_ip):
                    if not attempts_by_ip[old_key] or now - attempts_by_ip[old_key][-1] > 60:
                        del attempts_by_ip[old_key]
            entries = attempts_by_ip[key]
            while entries and now - entries[0] > 60:
                entries.popleft()
            if len(entries) >= 20:
                return JSONResponse(
                    {"detail": "Try again later"}, status_code=429, headers={"Retry-After": "60"}
                )
            entries.append(now)
        try:
            response = await call_next(request)
        except Exception as error:
            # Catch before ServerErrorMiddleware re-raises into Uvicorn's raw traceback log.
            logger.error("Unhandled request failure type=%s", type(error).__name__)
            response = JSONResponse({"detail": "Internal server error"}, status_code=500)
        if path.startswith(("/api/v1/admin", "/api/v1/student", "/api/v1/profile-content", "/api/v1/institute-content")):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        if request.url.path.startswith(("/api/v1/student/auth/", "/api/v1/profile-links/", "/api/v1/student/institute-invitations/")):
            # FastAPI's default validation response includes raw rejected input.
            return JSONResponse({"detail": [
                {key: item[key] for key in ("loc", "msg", "type")}
                for item in error.errors()
            ]}, status_code=422)
        return await request_validation_exception_handler(request, error)

    @application.exception_handler(IntegrityError)
    async def constraint_error(request, error):
        logger.warning("Database constraint conflict")
        return JSONResponse({"detail": "Record conflicts with existing data"}, status_code=409)

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request, error):
        logger.error("Database operation unavailable")
        if request.url.path.startswith(("/api/v1/mobile-upload-sessions", "/api/v1/mobile-upload/")):
            return JSONResponse(
                {"detail": {"code": "QR_SESSION_STORAGE_UNAVAILABLE", "message": "QR session storage service is temporarily unavailable."}},
                status_code=503,
            )
        return JSONResponse({"detail": "Database temporarily unavailable"}, status_code=503)

    @application.exception_handler(Exception)
    async def unexpected_error(request, error):
        # Exception strings and tracebacks can contain SQL parameters or object URLs.
        logger.error("Unhandled request failure type=%s", type(error).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    application.include_router(admin.router)
    application.include_router(concepts.router)
    application.include_router(student.router)
    application.include_router(account_devices.router)
    application.include_router(uploads.router)
    application.include_router(imports.router)
    application.include_router(learning.router)
    application.include_router(mobile_upload.router)
    application.include_router(profile_links.router)
    application.include_router(library.router)
    application.include_router(jee_main.router)
    application.include_router(practice.router)
    application.include_router(institutes.router)
    application.include_router(heartbeat.router)
    application.include_router(health.router)
    application.include_router(pairing.router)
    application.include_router(updates.router)
    application.include_router(content.router)
    application.include_router(attempts.router)
    # Preserve canonical device paths and provide a consistent optional namespace.
    for source, prefix in (
        (pairing.router, "/api/v1/pairing"),
        (content.router, "/api/v1/content"),
        (updates.router, "/api/v1/device-updates"),
        (attempts.router, "/api/v1"),
    ):
        for route in list(source.routes):
            suffix = route.path.removeprefix(prefix)
            domain = (
                ""
                if source is attempts.router
                else "/" + ("updates" if source is updates.router else prefix.rsplit("/", 1)[1])
            )
            application.add_api_route(
                "/api/v1/device" + domain + suffix,
                route.endpoint,
                methods=list(route.methods),
                response_model=route.response_model,
                status_code=route.status_code,
                tags=["device aliases"],
            )
    return application


app = create_app()
