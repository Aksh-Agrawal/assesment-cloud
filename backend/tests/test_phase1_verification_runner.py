"""Safety boundaries for the destructive-test runner; these tests use no sockets."""

import json
from pathlib import Path

import pytest

from backend.tools.verify_database_phase1 import (
    DATABASE,
    DEVICE_FILES,
    MANDATORY_FILES,
    MARKER,
    REQUIRED,
    ExecutionEvidence,
    UnsafeTarget,
    child_environment,
    evidence_summary,
    main,
    prepare_database,
    target_url,
)

LOCAL = f"postgresql+psycopg://test_user:test_only@127.0.0.1:5432/{DATABASE}"


def test_all_core_api_security_and_connected_migration_suites_are_mandatory():
    assert {"backend/tests/test_pairing.py", "backend/tests/test_content.py",
            "backend/tests/test_workflow_permissions.py", "backend/tests/test_migrations.py",
            "backend/tests/test_phase1_verification.py", "backend/tests/test_mobile_upload.py",
            "backend/tests/test_phase5_intelligence.py", "backend/tests/test_phase5_migration.py",
            "backend/tests/test_phase6_migrations.py", "backend/tests/test_phase6_journeys.py",
            "backend/tests/test_production_config.py", "tests/test_cloud.py"} <= MANDATORY_FILES


def test_phase6_device_gate_requires_every_cross_repository_suite():
    assert {"backend/tests/test_unified_device_sync.py", "backend/tests/test_postgresql.py",
            "backend/tests/test_end_to_end.py", "tests/test_contract_files.py"} <= DEVICE_FILES
    assert "backend/tests/test_jee_pack_preparation.py" not in DEVICE_FILES
    assert "backend/tests/test_jee_pack_preparation.py" in MANDATORY_FILES


def test_device_environment_preserves_required_cloud_source_and_scrubs_live_settings(tmp_path):
    from backend.tools.verify_device_phase6 import device_environment

    device, output = tmp_path / "device", tmp_path / "results"
    child = device_environment({"DATABASE_URL": "production-secret", "SUPABASE_URL": "production-secret",
        "ASSESS_API_URL": "production-secret", "ASSESS_CREDENTIAL_PATH": "production-secret",
        "TEST_DATABASE_URL": "production-secret", "ADMIN_AUTH_SECRET": "production-secret",
        "PYTEST_ADDOPTS": "-m not_cloud_integration"}, device, output)
    assert child["DEVICE_REPO_PATH"] == str(device)
    assert "production-secret" not in json.dumps(child)
    assert "ASSESS_API_URL" not in child and "TEST_DATABASE_URL" not in child
    assert "WORKFLOW_TEST_ADMIN_URL" not in child and "PYTEST_ADDOPTS" not in child
    assert not any(key.startswith(("ASSESS_", "QUESTRAA_")) for key in child)


def test_gate_rejects_a_skipped_required_class_even_when_the_file_has_other_tests(tmp_path):
    path = tmp_path / "evidence.json"
    evidence = ExecutionEvidence(path, "run")
    evidence.collected = ["required.py::test_other"]
    evidence.reports[evidence.collected[0]] = [dict(phase=p, outcome="passed", xfail=False)
                                             for p in ("setup", "call", "teardown")]
    evidence.collection_skips = ["required.py::TestSecurity"]
    evidence.pytest_sessionfinish(None, 0)
    result = evidence_summary(path, "run", required=(), mandatory_files={"required.py"})
    assert not result["missing_mandatory_files"]
    assert result["required_collection_skips"] == ["required.py::TestSecurity"]


@pytest.mark.parametrize("raw", [
    "postgresql://user:private@db.zauazasjyylluogrxkjw.supabase.co/questraa_phase1_test",
    "postgresql://user:private@127.0.0.1/postgres",
    "postgresql://user:private@127.0.0.1/assessment_test",
    LOCAL + "?hostaddr=203.0.113.1",
    LOCAL + "?service=production",
    "sqlite:///questraa_phase1_test",
    "not-a-url",
])
def test_runner_rejects_unsafe_targets_before_connecting(raw):
    with pytest.raises(UnsafeTarget) as caught:
        target_url({"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": raw})
    assert "private" not in str(caught.value)


def test_runner_requires_assertion_and_matching_urls():
    with pytest.raises(UnsafeTarget):
        target_url({"WORKFLOW_TEST_ADMIN_URL": LOCAL})
    with pytest.raises(UnsafeTarget):
        target_url({"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": LOCAL,
                    "TEST_DATABASE_URL": LOCAL.replace("5432", "5433")})


def test_runner_removes_production_settings_from_test_process():
    environment = {"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": LOCAL,
        "DATABASE_URL": "production-secret", "DATABASE_AUDIT_URL": "production-secret",
        "SUPABASE_SERVICE_ROLE_KEY": "production-secret", "SUPABASE_URL": "production-secret",
        "ASSESS_API_URL": "production-secret", "ASSESS_CREDENTIAL_PATH": "production-secret",
        "ADMIN_AUTH_SECRET": "production-secret"}
    url = target_url(environment)
    child = child_environment(environment, url)
    assert "production-secret" not in json.dumps(child)
    assert child["DATABASE_URL"] == child["TEST_DATABASE_URL"] == child["WORKFLOW_TEST_ADMIN_URL"] == LOCAL
    assert child["STORAGE_BACKEND"] == "local"


def test_runner_rejects_libpq_routing_override():
    with pytest.raises(UnsafeTarget):
        target_url({"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": LOCAL,
                    "PGHOSTADDR": "203.0.113.1"})


@pytest.mark.parametrize("scalars", [
    [DATABASE, True],  # Supabase cluster, even through a loopback tunnel.
    [DATABASE, False, 170011, True, False, 1],  # Existing unmarked user tables.
    [DATABASE, False, 170011, True, True, "wrong-marker"],
    [DATABASE, False, 160010],  # Wrong PostgreSQL major version.
])
def test_database_guard_rejects_before_any_ddl(monkeypatch, scalars):
    from unittest.mock import MagicMock

    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    connection.scalar.side_effect = scalars
    monkeypatch.setattr("backend.tools.verify_database_phase1.sa.create_engine", lambda *a, **k: engine)
    url = target_url({"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": LOCAL})
    with pytest.raises(UnsafeTarget):
        prepare_database(url)
    connection.execute.assert_not_called()
    engine.dispose.assert_called_once()


def test_runner_never_counts_a_skipped_required_case_as_passed(tmp_path):
    path = tmp_path / "evidence.json"
    evidence = ExecutionEvidence(path, "this-run")
    evidence.collected = [REQUIRED[0]]
    evidence.reports[REQUIRED[0]] = [{"phase": "setup", "outcome": "skipped", "xfail": False}]
    evidence.pytest_sessionfinish(None, 0)
    report = evidence_summary(path, "this-run")
    assert report["passed"] == 0
    assert report["skipped"] == [REQUIRED[0]]
    assert REQUIRED[0] in report["required_not_passed"]


def test_runner_fails_closed_without_test_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("PHASE1_DISPOSABLE_SERVER", raising=False)
    assert main(["--output", str(tmp_path)]) == 2
    report = json.loads(Path(tmp_path, "summary.json").read_text())
    assert report["status"] == "BLOCKED" and report["production_access"] is False


def test_device_gate_cannot_fall_back_to_optional_suites(tmp_path, monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setenv("PHASE1_DISPOSABLE_SERVER", MARKER)
    monkeypatch.setenv("WORKFLOW_TEST_ADMIN_URL", LOCAL)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.delenv("DEVICE_REPO_PATH", raising=False)
    prepare = Mock()
    monkeypatch.setattr("backend.tools.verify_database_phase1.prepare_database", prepare)
    assert main(["--require-device", "--output", str(tmp_path)]) == 2
    prepare.assert_not_called()
    assert json.loads(Path(tmp_path, "summary.json").read_text())["status"] == "BLOCKED"


def test_device_suite_runner_rejects_missing_source_before_launching_tests(tmp_path, monkeypatch):
    from unittest.mock import Mock

    from backend.tools.verify_device_phase6 import main as device_main

    launch = Mock(side_effect=AssertionError("Must not start a process"))
    monkeypatch.setattr("backend.tools.verify_device_phase6.subprocess.run", launch)
    output = tmp_path / "evidence"
    assert device_main(["--device", str(tmp_path / "missing"), "--output", str(output)]) == 2
    launch.assert_not_called()
    report = json.loads((output / "summary.json").read_text())
    assert report["status"] == "BLOCKED" and report["physical_hardware"] == "NOT RUN"


def test_runner_removes_inherited_pytest_selection_options():
    environment = {"PHASE1_DISPOSABLE_SERVER": MARKER, "WORKFLOW_TEST_ADMIN_URL": LOCAL,
                   "PYTEST_ADDOPTS": "--ignore=backend/tests -k no_security", "PYTEST_PLUGINS": "foreign"}
    child = child_environment(environment, target_url(environment))
    assert "PYTEST_ADDOPTS" not in child and "PYTEST_PLUGINS" not in child


@pytest.mark.parametrize("outcomes", [
    [("setup", "passed"), ("teardown", "passed")],  # Never called.
    [("setup", "passed"), ("call", "passed"), ("teardown", "failed")],
    [("setup", "passed"), ("call", "passed"), ("call", "passed"), ("teardown", "passed")],
])
def test_gate_requires_one_successful_complete_execution(tmp_path, outcomes):
    path = tmp_path / "evidence.json"
    evidence = ExecutionEvidence(path, "run")
    evidence.collected = [REQUIRED[0]]
    evidence.reports[REQUIRED[0]] = [dict(phase=p, outcome=o, xfail=False) for p, o in outcomes]
    evidence.pytest_sessionfinish(None, 0)
    assert REQUIRED[0] in evidence_summary(path, "run")["required_not_passed"]


def test_gate_rejects_stale_evidence(tmp_path):
    path = tmp_path / "evidence.json"
    evidence = ExecutionEvidence(path, "old-run")
    evidence.pytest_sessionfinish(None, 0)
    with pytest.raises(ValueError, match="Stale"):
        evidence_summary(path, "current-run")


def test_gate_does_not_accept_the_same_short_name_from_another_module(tmp_path):
    path = tmp_path / "evidence.json"
    evidence = ExecutionEvidence(path, "run")
    impostor = "other.py::" + REQUIRED[0].split("::", 1)[1]
    evidence.collected = [impostor]
    evidence.reports[impostor] = [dict(phase=p, outcome="passed", xfail=False)
                                for p in ("setup", "call", "teardown")]
    evidence.pytest_sessionfinish(None, 0)
    result = evidence_summary(path, "run")
    assert REQUIRED[0] in result["required_not_passed"]
    assert "backend/tests/test_workflow_permissions.py" in result["missing_mandatory_files"]


@pytest.mark.parametrize("scenario", ["pass", "skip", "deselect", "xfail", "xpass", "collect_only"])
def test_real_pytest_records_omitted_or_skipped_mandatory_cases(tmp_path, scenario):
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    config = tmp_path / "pytest.ini"
    config.write_text("[pytest]\n")
    sample = tmp_path / "test_gate_sample.py"
    decoration = {"skip": "@pytest.mark.skip(reason='blocked')\n",
                  "xfail": "@pytest.mark.xfail\n", "xpass": "@pytest.mark.xfail\n"}.get(scenario, "")
    assertion = "False" if scenario == "xfail" else "True"
    sample.write_text("import pytest\ndef test_first(): assert True\n" + decoration
                      + f"def test_second(): assert {assertion}\n")
    report = tmp_path / "evidence.json"
    arguments = [sys.executable, "-m", "pytest", "-c", str(config), str(sample),
                 "-p", "backend.tools.verify_database_phase1", "--phase1-evidence", str(report),
                 "--phase1-token", "sample-run", "-q"]
    if scenario == "deselect":
        arguments.extend(["-k", "first"])
    if scenario == "collect_only":
        arguments.append("--collect-only")
    environment = dict(os.environ, PYTHONPATH=str(root), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    environment.pop("PYTEST_ADDOPTS", None)
    environment.pop("PYTEST_PLUGINS", None)
    completed = subprocess.run(arguments, cwd=tmp_path, env=environment,
                               capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = evidence_summary(report, "sample-run", required=("test_gate_sample.py::test_first",),
                              mandatory_files={"test_gate_sample.py"})
    if scenario == "pass":
        assert result["passed"] == 2 and not result["required_not_passed"]
    elif scenario == "deselect":
        assert result["deselected_required"] == ["test_gate_sample.py::test_second"]
    elif scenario == "collect_only":
        assert result["passed"] == 0 and len(result["required_not_passed"]) == 2
    else:
        assert result["required_not_passed"] == ["test_gate_sample.py::test_second"]
