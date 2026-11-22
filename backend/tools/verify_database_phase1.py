"""Fail-closed Phase 1 verification against a disposable local PostgreSQL server.

No application DATABASE_URL or Supabase credentials are used. This command runs
destructive TEST fixtures, so it accepts only the dedicated loopback test DB,
an explicit disposable-server assertion, and an empty or previously marked DB.
"""

import argparse
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa

DATABASE = "questraa_phase1_test"
MARKER = "questraa-phase1-disposable-v1"
PG_OVERRIDES = {
    "PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGPASSFILE",
    "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS",
}
REQUIRED = (
    "backend/tests/test_workflow_permissions.py::test_workflow_restricted_role_permissions",
    "backend/tests/test_database_stabilization.py::test_deployed_upgrade_rerun_rollback_preserves_legacy_evidence[postgres]",
    "backend/tests/test_phase1_verification.py::test_phase1_complete_domain_preservation[postgres]",
    "backend/tests/test_phase1_verification.py::test_phase1_readiness_database_transition[postgres]",
    "backend/tests/test_phase1_verification.py::test_phase1_health_readiness_http_transition[postgres]",
    "backend/tests/test_phase1_verification.py::test_phase1_immutable_evidence[postgres]",
    "backend/tests/test_production_config.py::test_multiple_environment_origins_apply_to_cors_and_mutation_boundary",
    "backend/tests/test_production_config.py::test_unexpected_failure_does_not_log_exception_secrets",
    "backend/tests/test_idempotency.py::test_same_uuid_same_payload_is_idempotent",
    "backend/tests/test_practice.py::test_server_scoring_result_review_retry_and_conflict[postgres]",
)
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# Only tests needing a separate device checkout may skip in the core DB job.
# Pillow is locked and required now; image preparation is no longer optional.
# All other backend/API/security suites are mandatory,
# including future test files discovered in these two directories.
OPTIONAL_FILES = {
    "backend/tests/test_auto_sync_e2e.py", "backend/tests/test_content_end_to_end.py",
    "backend/tests/test_end_to_end.py", "backend/tests/test_institute_e2e.py",
    "backend/tests/test_library_e2e.py", "backend/tests/test_postgresql.py",
    "backend/tests/test_profile_link_e2e.py", "backend/tests/test_unified_device_sync.py",
    "backend/tests/test_workflow_e2e.py", "tests/test_contract_files.py",
}
DEVICE_FILES = frozenset(OPTIONAL_FILES)
MANDATORY_FILES = frozenset(
    path.relative_to(REPOSITORY_ROOT).as_posix()
    for folder in ("backend/tests", "tests")
    for path in (REPOSITORY_ROOT / folder).glob("test_*.py")
) - OPTIONAL_FILES


class UnsafeTarget(ValueError):
    pass


def target_url(environment):
    """Validate before opening a connection; never use/print production settings."""
    if environment.get("PHASE1_DISPOSABLE_SERVER") != MARKER:
        raise UnsafeTarget("Explicit PHASE1_DISPOSABLE_SERVER assertion required")
    if any(environment.get(key) for key in PG_OVERRIDES):
        raise UnsafeTarget("Use a clean verification shell without libpq routing/auth overrides")
    raw = environment.get("WORKFLOW_TEST_ADMIN_URL")
    if not raw:
        raise UnsafeTarget("WORKFLOW_TEST_ADMIN_URL is required; no application URL fallback")
    try:
        url = sa.engine.make_url(raw)
    except Exception:
        raise UnsafeTarget("Invalid test URL") from None
    if (url.drivername not in {"postgresql", "postgresql+psycopg"}
            or url.host not in {"localhost", "127.0.0.1"}
            or url.database != DATABASE or url.query or not url.username or not url.port):
        raise UnsafeTarget("Only the dedicated loopback PostgreSQL test database without URL overrides is allowed")
    if environment.get("TEST_DATABASE_URL"):
        try:
            other = sa.engine.make_url(environment["TEST_DATABASE_URL"])
        except Exception:
            raise UnsafeTarget("Invalid TEST_DATABASE_URL") from None
        if other.set(drivername="postgresql+psycopg") != url.set(drivername="postgresql+psycopg"):
            raise UnsafeTarget("Test database URLs must identify exactly the same disposable database")
    return url.set(drivername="postgresql+psycopg")


def prepare_database(url):
    engine = sa.create_engine(url, connect_args={"connect_timeout": 3}, hide_parameters=True)
    try:
        with engine.begin() as connection:
            if connection.scalar(sa.text("SELECT current_database()")) != DATABASE:
                raise UnsafeTarget("Unexpected database identity")
            if connection.scalar(sa.text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='supabase_admin')")):
                raise UnsafeTarget("Supabase servers are forbidden for destructive verification")
            version = int(connection.scalar(sa.text("SELECT current_setting('server_version_num')")))
            if not 170000 <= version < 180000:
                raise UnsafeTarget("The Phase 1 gate requires PostgreSQL major version 17")
            if not connection.scalar(sa.text(
                "SELECT rolcreatedb AND rolcreaterole FROM pg_roles WHERE rolname=current_user"
            )):
                raise UnsafeTarget("Disposable operator requires CREATEDB and CREATEROLE")
            marked = connection.scalar(sa.text(
                "SELECT to_regclass('phase1_verification_guard.disposable') IS NOT NULL"
            ))
            if marked:
                if connection.scalar(sa.text(
                    "SELECT marker FROM phase1_verification_guard.disposable"
                )) != MARKER:
                    raise UnsafeTarget("Disposable marker mismatch")
            else:
                if connection.scalar(sa.text(
                    "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
                    "AND n.nspname NOT LIKE 'pg_toast%' AND n.nspname NOT LIKE 'pg_temp%' "
                    "AND c.relkind IN ('r','p','v','m','f')"
                )):
                    raise UnsafeTarget("Unmarked database is not empty; refusing to run reset fixtures")
                connection.execute(sa.text("CREATE SCHEMA phase1_verification_guard"))
                connection.execute(sa.text(
                    "CREATE TABLE phase1_verification_guard.disposable (marker text PRIMARY KEY)"
                ))
                connection.execute(sa.text(
                    "INSERT INTO phase1_verification_guard.disposable VALUES (:marker)"
                ), {"marker": MARKER})
    finally:
        engine.dispose()


def child_environment(environment, url):
    child = {key: value for key, value in environment.items()
             if not key.startswith(("SUPABASE_", "ASSESS_")) and key not in PG_OVERRIDES and key not in {
                 "DATABASE_URL", "DATABASE_AUDIT_URL", "WORKFLOW_TEST_ADMIN_URL", "TEST_DATABASE_URL",
                 "ADMIN_AUTH_SECRET", "PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_CURRENT_TEST",
             }}
    raw = url.render_as_string(hide_password=False)
    child.update(DATABASE_URL=raw, WORKFLOW_TEST_ADMIN_URL=raw, TEST_DATABASE_URL=raw,
                 ENVIRONMENT="development", STORAGE_BACKEND="local", PYTHONUNBUFFERED="1",
                 PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return child


class ExecutionEvidence:
    """Pytest hooks record selection and all execution phases by full node ID."""

    def __init__(self, path, token):
        self.path, self.token = Path(path), token
        self.collected, self.deselected, self.collection_errors = [], [], []
        self.collection_skips, self.reports = [], defaultdict(list)

    def pytest_collection_finish(self, session):
        self.collected = [item.nodeid for item in session.items]

    def pytest_deselected(self, items):
        self.deselected.extend(item.nodeid for item in items)

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_errors.append(report.nodeid)
        elif report.skipped:
            self.collection_skips.append(report.nodeid)

    def pytest_runtest_logreport(self, report):
        self.reports[report.nodeid].append({
            "phase": report.when, "outcome": report.outcome,
            "xfail": hasattr(report, "wasxfail"),
        })

    def pytest_sessionfinish(self, session, exitstatus):
        self.path.write_text(json.dumps({
            "token": self.token, "collected": self.collected, "deselected": self.deselected,
            "collection_errors": self.collection_errors, "collection_skips": self.collection_skips,
            "reports": self.reports, "exitstatus": int(exitstatus),
        }, indent=2), encoding="utf-8")


def pytest_addoption(parser):
    parser.addoption("--phase1-evidence")
    parser.addoption("--phase1-token")


def pytest_configure(config):
    path = config.getoption("--phase1-evidence")
    if path:
        config.pluginmanager.register(ExecutionEvidence(path, config.getoption("--phase1-token")),
                                      "questraa-phase1-evidence")


def evidence_summary(path, token, *, required=REQUIRED, mandatory_files=MANDATORY_FILES):
    evidence = json.loads(Path(path).read_text(encoding="utf-8"))
    if evidence["token"] != token:
        raise ValueError("Stale or unrelated execution evidence")
    collected, reports = evidence["collected"], evidence["reports"]
    passed = {node for node, phases in reports.items()
              if Counter(p["phase"] for p in phases) == {"setup": 1, "call": 1, "teardown": 1}
              and all(p["outcome"] == "passed" and not p["xfail"] for p in phases)}
    mandatory = {node for node in collected if node.split("::", 1)[0] in mandatory_files}
    return {
        "cases": len(collected), "passed": len(passed),
        "mandatory_cases": len(mandatory),
        "skipped": sorted(node for node, phases in reports.items()
                          if any(p["outcome"] == "skipped" for p in phases)),
        "collection_skips": evidence["collection_skips"],
        "optional_collection_skips": sorted(node for node in evidence["collection_skips"]
                                            if node.split("::", 1)[0] not in mandatory_files),
        "required_collection_skips": sorted(node for node in evidence["collection_skips"]
                                            if node.split("::", 1)[0] in mandatory_files),
        "required_not_passed": sorted((set(required) | mandatory) - passed),
        "deselected_required": sorted(node for node in evidence["deselected"]
                                      if node.split("::", 1)[0] in mandatory_files or node in required),
        "missing_mandatory_files": sorted(mandatory_files - {n.split("::", 1)[0] for n in collected}),
        "duplicate_nodes": sorted(n for n, count in Counter(collected).items() if count != 1),
        "unexpected_reports": sorted(set(reports) - set(collected)),
        "collection_errors": evidence["collection_errors"],
        "pytest_exitstatus": evidence["exitstatus"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("artifacts/phase1"))
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--require-device", action="store_true",
                        help="Require the separate device checkout and every device/cloud suite")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    result = {"status": "RUNNING", "production_access": False}
    (output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    result["status"] = "BLOCKED"
    code = 2
    try:
        url = target_url(os.environ)
        environment = child_environment(os.environ, url)
        result["cloud_revision"] = subprocess.run(
            ["git", "-C", str(REPOSITORY_ROOT), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=10).stdout.strip()
        mandatory_files = MANDATORY_FILES
        if args.require_device:
            device = Path(environment.get("DEVICE_REPO_PATH", ""))
            if not (device / "app/data/repo.py").is_file():
                raise UnsafeTarget("--require-device needs DEVICE_REPO_PATH with the device source")
            revision = subprocess.run(["git", "-C", str(device), "rev-parse", "HEAD"],
                                      check=True, capture_output=True, text=True, timeout=10).stdout.strip()
            expected = environment.get("PHASE6_DEVICE_REVISION")
            if expected and revision != expected:
                raise UnsafeTarget("Device checkout does not match PHASE6_DEVICE_REVISION")
            result["device_revision"] = revision
            mandatory_files = MANDATORY_FILES | DEVICE_FILES
        prepare_database(url)
        probe = (
            "from fastapi import FastAPI; from fastapi.testclient import TestClient; "
            "app=FastAPI(); "
            "client=TestClient(app); client.__enter__(); "
            "assert client.get('/openapi.json').status_code == 200; "
            "client.__exit__(None,None,None)"
        )
        subprocess.run([sys.executable, "-c", probe], env=environment,
                       check=True, capture_output=True, timeout=20)
        if args.preflight_only:
            result["status"] = "PREFLIGHT_PASSED"
            code = 0
        else:
            junit = output / "pytest.xml"
            token = uuid4().hex
            evidence = output / f"execution-{token}.json"
            with (output / "pytest.log").open("w", encoding="utf-8") as log:
                completed = subprocess.run([
                    sys.executable, "-m", "pytest", "-c", "pyproject.toml", "backend/tests", "tests",
                    "-o", "addopts=", "-p", "backend.tools.verify_database_phase1",
                    "--phase1-evidence", str(evidence), "--phase1-token", token,
                    "-q", f"--junitxml={junit}",
                ], env=environment, stdout=log, stderr=subprocess.STDOUT, timeout=1200)
            result.update(evidence_summary(evidence, token, mandatory_files=mandatory_files))
            success = completed.returncode == result["pytest_exitstatus"] == 0 and not any(
                result[key] for key in ("required_not_passed", "deselected_required",
                                       "required_collection_skips",
                                       "missing_mandatory_files", "duplicate_nodes",
                                       "unexpected_reports", "collection_errors")
            )
            result["status"] = "PASSED" if success else "FAILED"
            code = 0 if success else 1
    except UnsafeTarget as error:
        result["blocker"] = str(error)
    except subprocess.TimeoutExpired:
        result["blocker"] = "Bounded TestClient probe or test process timed out; verification incomplete"
    except subprocess.CalledProcessError:
        result["blocker"] = "Minimal TestClient probe failed; API tests were not started"
    except Exception as error:
        # Driver exceptions may contain connection strings. Record only type,
        # errno and SQLSTATE, never the exception text or environment.
        original = getattr(error, "orig", error)
        result["blocker"] = type(original).__name__
        result["errno"] = getattr(original, "errno", None)
        result["sqlstate"] = getattr(original, "sqlstate", None)
    (output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
