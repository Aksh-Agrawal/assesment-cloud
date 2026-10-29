"""Private PostgreSQL custom-format backup; credentials stay out of argv/output."""
import argparse
import getpass
import hashlib
import json
import os
import subprocess
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from backend.tools.inventory import inventory


def pg_environment(url):
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        raise ValueError("PostgreSQL required")
    env = dict(os.environ)
    for name, value in {"PGHOST": parsed.host, "PGPORT": str(parsed.port or 5432),
                        "PGUSER": parsed.username, "PGPASSWORD": parsed.password,
                        "PGDATABASE": parsed.database, "PGCONNECT_TIMEOUT": "15",
                        "PGSSLMODE": parsed.query.get("sslmode", "prefer")}.items():
        if value is not None:
            env[name] = value
    return env


def backup(url, destination, *, pg_bin=Path(".")):
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    if os.name == "nt":
        subprocess.run(["icacls", str(destination), "/inheritance:r", "/grant:r",
                        getpass.getuser() + ":(OI)(CI)F"], check=True, capture_output=True)
    engine = create_engine(url, connect_args={"connect_timeout": 15})
    try:
        before = inventory(engine)
    finally:
        engine.dispose()
    output = destination / "database.dump"
    executable = str(pg_bin / ("pg_dump.exe" if os.name == "nt" else "pg_dump")) if pg_bin != Path(".") else "pg_dump"
    with output.open("xb") as stream:
        os.chmod(output, 0o600)
        result = subprocess.run([executable, "--format=custom", "--no-owner", "--no-acl"],
                                env=pg_environment(url), stdout=stream, stderr=subprocess.PIPE)
    if result.returncode:
        message = result.stderr.decode(errors="replace").lower()
        category = next((name for name in ("permission denied", "row-level security", "server version mismatch", "connection", "authentication failed") if name in message), "unclassified failure")
        raise RuntimeError("PostgreSQL backup failed: " + category)
    manifest = {"format": "pg_dump_custom", "inventory_before_dump": before,
                "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "restore_verified": False}
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--pg-bin", type=Path, default=Path("."))
    args = parser.parse_args()
    try:
        backup(os.environ["DATABASE_URL"], args.destination, pg_bin=args.pg_bin)
        print("Backup created. Restore into an isolated database and reconcile before approval.")
        return 0
    except Exception as error:
        print("Backup NOT verified: " + type(error).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
