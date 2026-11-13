"""Year gating, concept grouping and publication preflight for JEE Main packs."""

import json

import pytest

pytest.importorskip("PIL")

from backend.tools.prepare_jee_pi import pack_groups, prepare
from backend.tools.publish_jee_pi_cloud import inspect

CHAPTER = {"id": "a" * 24, "title": "Atomic Structure", "subject": "Chemistry"}


def source_question(index, year, topic=None):
    row = {
        "id": f"{index:024x}", "year": year, "paper": f"{year} Shift 1",
        "kind": "choice", "prompt": "Which option is correct?",
        "options": [{"key": key, "text": f"Option {key}"} for key in "ABCD"],
        "answer": "A", "solution": "The answer is A.",
    }
    if topic:
        row["topic"] = topic
    return row


def test_topic_groups_split_large_chapters_by_reviewed_concepts():
    rows = [source_question(i, 2024, "Atomic models" if i < 12 else "Quantum numbers")
            for i in range(24)]
    groups = pack_groups(CHAPTER, rows, {}, max_pack_size=15)
    assert len(groups) == 2
    assert sorted(len(items) for _, items in groups) == [12, 12]
    assert groups[0][0] == "Atomic models"
    assert groups[1][0] == "Quantum numbers"


def test_large_chapters_reject_unknown_topic_classification():
    rows = [source_question(i, 2024) for i in range(21)]
    with pytest.raises(ValueError, match="missing reviewed concept labels"):
        pack_groups(CHAPTER, rows, {}, max_pack_size=15)


def test_year_filter_and_publication_preflight(tmp_path):
    bank, cache, output = (tmp_path / name for name in ("bank", "figures", "output"))
    bank.mkdir()
    cache.mkdir()
    (bank / "jee-main-index.json").write_text(
        json.dumps({"chapters": [CHAPTER], "total": 2}), encoding="utf-8"
    )
    (bank / f"jee-main-{CHAPTER['id']}.json").write_text(
        json.dumps([source_question(1, 2017), source_question(2, 2024)]),
        encoding="utf-8",
    )
    assert prepare(bank, cache, output) == (1, 0)
    summary = inspect(output)
    assert summary == {"packs": 1, "questions": 1, "figures": 0}
    meta = json.loads((output / "jee-main-pi-publication.json").read_text())
    assert meta["min_year"] == 2018
    assert meta["packs"][0]["years"] == [2024]
    prepared = json.loads((output / f"jee-main-pi-{CHAPTER['id']}.json").read_text())
    assert len(prepared["questions"]) == 1
    assert prepared["questions"][0]["id"] == f"{2:024x}"


def test_preflight_rejects_pre_2018_manifest(tmp_path):
    root = tmp_path / "prepared"
    root.mkdir()
    (root / "jee-main-pi-publication.json").write_text(
        json.dumps({"min_year": 2017, "packs": []}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="2018"):
        inspect(root)


def test_preparation_requires_empty_destination(tmp_path):
    bank, cache, output = (tmp_path / name for name in ("bank", "figures", "output"))
    bank.mkdir()
    cache.mkdir()
    output.mkdir()
    (bank / "jee-main-index.json").write_text(
        json.dumps({"chapters": [CHAPTER], "total": 1}), encoding="utf-8"
    )
    (bank / f"jee-main-{CHAPTER['id']}.json").write_text(
        json.dumps([source_question(1, 2025)]), encoding="utf-8"
    )
    (output / "jee-main-pi-old.json").write_text("{}")
    with pytest.raises(ValueError, match="empty directory"):
        prepare(bank, cache, output)
