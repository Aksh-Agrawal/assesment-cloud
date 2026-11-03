"""Cloud API client connecting the Qt frontend to the FastAPI cloud backend."""

import logging
from typing import Any

import httpx

LOGGER = logging.getLogger(__name__)

DEFAULT_API_URL = "http://localhost:8000"


class CloudClient:
    """HTTP client communicating with startup-cloud FastAPI backend."""

    def __init__(self, base_url: str = DEFAULT_API_URL):
        self.base_url = base_url.rstrip("/")
        self._session_cookie: str | None = None
        self._timeout = 3.0

    def check_health(self) -> dict[str, Any]:
        """Check cloud backend health status."""
        try:
            with httpx.Client(base_url=self.base_url, timeout=self._timeout) as client:
                res = client.get("/api/v1/health")
                if res.status_code == 200:
                    return res.json()
        except Exception as e:
            LOGGER.debug("Cloud health check failed: %s", e)
        return {"status": "offline", "database": "unknown"}

    def get_public_catalog(self) -> list[dict[str, Any]]:
        """Fetch general question library catalog from the cloud backend."""
        try:
            with httpx.Client(base_url=self.base_url, timeout=self._timeout) as client:
                res = client.get("/api/v1/content/catalog")
                if res.status_code == 200:
                    return res.json().get("sets", [])
        except Exception as e:
            LOGGER.debug("Failed to fetch cloud catalog: %s", e)
        return []

    def get_student_profiles(self) -> list[dict[str, Any]]:
        """Fetch current student profiles if authenticated."""
        if not self._session_cookie:
            return []
        try:
            headers = {"Cookie": f"student_session={self._session_cookie}"}
            with httpx.Client(base_url=self.base_url, timeout=self._timeout) as client:
                res = client.get("/api/v1/student/profiles", headers=headers)
                if res.status_code == 200:
                    return res.json()
        except Exception as e:
            LOGGER.debug("Failed to fetch student profiles: %s", e)
        return []
