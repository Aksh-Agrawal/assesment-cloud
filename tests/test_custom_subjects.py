import json
from pathlib import Path

import pytest

from shared.validator import PackValidationError, validate_pack_bytes


@pytest.mark.parametrize("subject", ["Mathematics", "Physics", "Geography", "Computer Science"])
def test_upload_validation_accepts_custom_subjects(subject):
    data = json.loads(Path("content/sample_biology.json").read_bytes())
    data["set"]["subject"] = subject
    assert validate_pack_bytes(json.dumps(data).encode()).question_set.subject == subject


@pytest.mark.parametrize("subject", ["", "   ", "\t\n", "x" * 65])
def test_upload_validation_rejects_blank_or_overlong_subject(subject):
    data = json.loads(Path("content/sample_biology.json").read_bytes())
    data["set"]["subject"] = subject
    with pytest.raises(PackValidationError):
        validate_pack_bytes(json.dumps(data).encode())
