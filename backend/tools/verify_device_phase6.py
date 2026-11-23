"""Execute the independent device tests and reject omitted/skipped executions.

Use the device's Python environment. This does not install or publish a release,
contact a configured service, or certify physical hardware.
"""

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from uuid import uuid4

from backend.tools.verify_database_phase1 import (
    REPOSITORY_ROOT,
    child_environment,
    evidence_summary,
)


def device_environment(environment, device, output):
    """Keep device data offline and make its real cloud fault test importable."""
    from sqlalchemy.engine import make_url

    child = child_environment(environment, make_url("sqlite:///" + (output / "unused.db").as_posix()))
    child = {key: value for key, value in child.items()
             if not key.startswith(("ASSESS_", "QUESTRAA_"))}
    for key in ("WORKFLOW_TEST_ADMIN_URL", "TEST_DATABASE_URL"):
        child.pop(key, None)
    child.update(PYTHONPATH=str(REPOSITORY_ROOT), DEVICE_REPO_PATH=str(device),
                 QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                 CONTENT_STORAGE_PATH=str(output / "objects"))
    return child


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("artifacts/phase6/device"))
    args = parser.parse_args(argv)
    device, output = args.device.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    summary = {"status": "BLOCKED", "physical_hardware": "NOT RUN"}
    code = 2
    try:
        if not (device / "app/data/repo.py").is_file():
            raise ValueError("The explicit device source checkout is required")
        revision = subprocess.run(["git", "-C", str(device), "rev-parse", "HEAD"], check=True,
                                  capture_output=True, text=True, timeout=10).stdout.strip()
        if os.environ.get("PHASE6_DEVICE_REVISION", revision) != revision:
            raise ValueError("Device checkout does not match PHASE6_DEVICE_REVISION")
        summary["device_revision"] = revision
        mandatory = {p.relative_to(device).as_posix() for p in (device / "tests").rglob("test_*.py")}
        if not mandatory:
            raise ValueError("No device tests found")
        token = uuid4().hex
        evidence = output / f"execution-{token}.json"
        # Run the pinned source with its normal defaults in a disposable checkout.
        # This keeps default-config tests valid without touching a user's device data.
        archive = subprocess.run(["git", "-C", str(device), "archive", "HEAD"],
                                 check=True, capture_output=True, timeout=30).stdout
        with tempfile.TemporaryDirectory(prefix="device-source-", dir=output) as temporary:
            sandbox = Path(temporary)
            with tarfile.open(fileobj=io.BytesIO(archive)) as source:
                source.extractall(sandbox, filter="data")
            environment = device_environment(os.environ, sandbox, output)
            with (output / "pytest.log").open("w", encoding="utf-8") as log:
                completed = subprocess.run([
                    sys.executable, "-c",
                    "import sys; sys.path.insert(0, sys.argv.pop(1)); "
                    "import pytest; from backend.tools import verify_database_phase1 as evidence; "
                    "raise SystemExit(pytest.main(sys.argv[1:], plugins=[evidence]))",
                    str(REPOSITORY_ROOT), "tests", "-o", "addopts=", "-q",
                    "--phase1-evidence", str(evidence),
                    "--phase1-token", token, f"--junitxml={output / 'pytest.xml'}",
                ], cwd=sandbox, env=environment, stdout=log, stderr=subprocess.STDOUT, timeout=1200)
        summary.update(evidence_summary(evidence, token, required=(), mandatory_files=mandatory))
        success = completed.returncode == summary["pytest_exitstatus"] == 0 and not any(
            summary[key] for key in ("required_not_passed", "required_collection_skips",
                                    "deselected_required", "missing_mandatory_files", "duplicate_nodes",
                                    "unexpected_reports", "collection_errors"))
        summary["status"] = "PASSED" if success else "FAILED"
        code = 0 if success else 1
    except subprocess.TimeoutExpired:
        summary["blocker"] = "Device test process timed out; acceptance incomplete"
    except Exception as error:
        summary["blocker"] = type(error).__name__
    (output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
