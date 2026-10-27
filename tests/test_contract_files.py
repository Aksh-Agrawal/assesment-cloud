"""Optional drift alarm against the independent device-owned formats."""

import os
from pathlib import Path

import pytest


@pytest.mark.device
def test_device_schema_copies_are_identical():
    location = os.environ.get("DEVICE_REPO_PATH")
    if not location:
        pytest.skip("DEVICE_REPO_PATH not configured")
    for filename in ("pack.schema.json", "update_manifest.schema.json"):
        assert (
            Path("schemas", filename).read_bytes()
            == Path(location, "schemas", filename).read_bytes()
        )
