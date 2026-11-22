"""Publication invariants for the exact Phase 6 verification environments."""

import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
DEVICE_REVISION = "f3459e75a7d55d4ab6b0f8016b119add44660de3"


def pins(filename):
    result = {}
    for line in (ROOT / "backend" / filename).read_text().splitlines():
        if not line.strip() or line.startswith(("#", "-r ")):
            continue
        requirement = Requirement(line)
        constraints = list(requirement.specifier)
        assert len(constraints) == 1 and constraints[0].operator == "==", line
        result[canonicalize_name(requirement.name)] = constraints[0].version
    return result


def test_device_ci_lock_preserves_runtime_pins_except_the_declared_crypto_intersection():
    runtime = pins("requirements.lock")
    device = pins("requirements-device-ci.lock")
    assert device.keys() == runtime.keys()
    assert {name for name in runtime if runtime[name] != device[name]} == {"cryptography"}
    assert device["cryptography"] == "46.0.7"
    tools = pins("requirements-ci-tools.lock")
    assert tools["pyside6-essentials"] == tools["shiboken6"]
    assert {"pytest", "ruff", "segno", "packaging", "pluggy", "iniconfig", "pygments"} <= tools.keys()


def test_hosted_workflows_use_one_exact_reported_device_revision_and_no_test_exclusions():
    for name in ("ci.yml", "device-cloud-integration.yml"):
        workflow = (ROOT / ".github/workflows" / name).read_text()
        assert re.findall(r"^\s+ref:\s*(\S+)", workflow, re.M) == [DEVICE_REVISION]
        assert re.findall(r"^\s+PHASE6_DEVICE_REVISION:\s*(\S+)", workflow, re.M) == [DEVICE_REVISION]
        assert "continue-on-error:" not in workflow
        assert "--ignore" not in workflow and "-k " not in workflow
    cloud = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "postgres:17" in cloud and "--require-device" in cloud
    assert "requirements-ci-tools.lock" in cloud
    device = (ROOT / ".github/workflows/device-cloud-integration.yml").read_text()
    assert "requirements-device-ci.lock" in device and "--no-deps" in device
