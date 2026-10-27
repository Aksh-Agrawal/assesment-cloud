"""Read-only checks; run with production environment already loaded. Never migrates."""

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from backend.app.config import Settings
from backend.app.main import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-web", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    required = (
        "ENVIRONMENT", "DATABASE_URL", "ADMIN_AUTH_SECRET", "CORS_ALLOWED_ORIGINS",
        "STORAGE_BACKEND", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_STORAGE_BUCKET",
    )
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit("Missing configuration names: " + ", ".join(missing))
    if os.environ["ENVIRONMENT"] != "production":
        raise SystemExit("ENVIRONMENT must be production")
    app = create_app(Settings.from_environment())
    app.state.engine.dispose()
    print("PASS: backend imports and production configuration", flush=True)
    # Read-only bucket metadata verifies reachability and privacy without creating objects.
    settings = app.state.settings
    storage = app.state.storage
    response = httpx.get(
        f"{settings.supabase_url.rstrip('/')}/storage/v1/bucket/"
        f"{settings.supabase_storage_bucket}", headers=storage.headers, timeout=30,
    )
    if response.status_code != 200 or response.json().get("public") is not False:
        raise SystemExit("FAIL: private storage bucket check")
    print("PASS: storage reachable and bucket private", flush=True)
    env = {**os.environ, "PORT": str(args.port)}
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError:
            raise SystemExit("FAIL: check port already occupied; select --port") from None
    command = [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host",
               "0.0.0.0", "--port", env["PORT"], "--log-level",
               env.get("LOG_LEVEL", "info"), "--no-access-log"]
    # Discard raw Uvicorn tracebacks: configuration failures may contain private paths/URLs.
    with subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as server:
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{args.port}") as client:
                for _ in range(100):
                    if server.poll() is not None:
                        raise SystemExit("FAIL: production server exited")
                    try:
                        response = client.get("/health")
                        break
                    except httpx.ConnectError:
                        time.sleep(0.1)
                else:
                    raise SystemExit("FAIL: production startup timeout")
                assert response.status_code == 200 and response.json() == {"status": "ok"}
                assert client.get("/ready").status_code == 200
                assert client.get("/api/v1/admin/devices").status_code == 401
                assert client.get("/api/v1/content/catalog").status_code == 401
                print("PASS: exact production command, health, database, migration, auth boundaries",
                      flush=True)
        finally:
            server.terminate()
            server.wait(timeout=15)
    if args.build_web:
        npm = "npm.cmd" if os.name == "nt" else "npm"
        subprocess.run([npm, "run", "build"], cwd=Path("web"), check=True)
        print("PASS: frontend production build", flush=True)
    else:
        print("Frontend build not checked; use --build-web", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"FAIL: deployment check ({type(error).__name__}); no secret details printed")
        raise SystemExit(1) from None
