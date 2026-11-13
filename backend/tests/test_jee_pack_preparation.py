"""Year gating, concept grouping and publication preflight for JEE Main packs."""

import json
from hashlib import sha256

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


def test_chapter_practice_balances_without_concept_labels(tmp_path):
    bank = tmp_path / "bank"
    bank.mkdir()
    (bank / "jee-main-index.json").write_text(json.dumps({"chapters": [CHAPTER]}))
    numeric = source_question(204, 2024)
    numeric.update(kind="numeric", options=[], answer="2.50")
    rows = [source_question(i, 2024) for i in range(204)] + [numeric, source_question(205, 2017)]
    (bank / f"jee-main-{CHAPTER['id']}.json").write_text(json.dumps(rows))
    output = tmp_path / "output"
    assert prepare(bank, tmp_path / "cache", output, chapter_practice=True,
                   max_pack_size=25) == (205, 0)
    assert inspect(output) == {"packs": 9, "questions": 205, "figures": 0}
    manifest = json.loads((output / "jee-main-pi-publication.json").read_bytes())
    assert sorted(entry["question_count"] for entry in manifest["packs"]) == [22] * 2 + [23] * 7
    assert all("-practice-" in entry["set_id"] for entry in manifest["packs"])
    last = json.loads((output / f"{manifest['packs'][-1]['set_id']}.json").read_bytes())
    assert last["questions"][-1]["correct_key"] == "2.50"


def test_quarantines_invalid_duplicate_and_missing_figure_rows(tmp_path):
    bank = tmp_path / "bank"
    bank.mkdir()
    (bank / "jee-main-index.json").write_text(json.dumps({"chapters": [CHAPTER]}))
    figure = source_question(1, 2024)
    figure["prompt"] += '<img src="https://cdn.quizrr.in/missing.png">'
    unknown = source_question(2, None)
    duplicate = source_question(3, 2024)
    rows = [figure, unknown, duplicate, duplicate, source_question(4, 2024)]
    (bank / f"jee-main-{CHAPTER['id']}.json").write_text(json.dumps(rows))
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="4 rows quarantined"):
        prepare(bank, tmp_path / "cache", output, chapter_practice=True)
    inventory = json.loads((output / "jee-archive-inventory.json").read_bytes())
    assert inventory["chapters"][0]["packable"] == 1
    assert inventory["chapters"][0]["eligible"] == 4
    assert inventory["chapters"][0]["unknown_year"] == 1
    assert len(inventory["missing_figure_hashes"]) == 1
    assert {entry["reason"] for entry in inventory["quarantined"]} == {
        "unknown_year", "duplicate_question_id", "missing_figure",
    }
    manifest = json.loads((output / "jee-main-pi-publication.json").read_bytes())
    assert manifest["publication_ready"] is False
    assert inspect(output) == {"packs": 1, "questions": 1, "figures": 0}


def test_approved_figure_exclusion_is_tied_to_inventory_and_absent_from_packs(tmp_path):
    bank = tmp_path / "bank"
    bank.mkdir()
    (bank / "jee-main-index.json").write_text(json.dumps({"chapters": [CHAPTER]}))
    missing = source_question(1, 2024)
    missing["solution"] += '<img src="https://cdn.quizrr.in/missing.png">'
    included = source_question(2, 2024)
    (bank / f"jee-main-{CHAPTER['id']}.json").write_text(json.dumps([missing, included]))
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="1 rows quarantined"):
        prepare(bank, tmp_path / "cache", output, chapter_practice=True)

    inventory_path = output / "jee-archive-inventory.json"
    inventory_bytes = inventory_path.read_bytes()
    manifest_path = output / "jee-main-pi-publication.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["quarantine_approval"] = {
        "question_ids": [missing["id"]],
        "inventory_sha256": sha256(inventory_bytes).hexdigest(),
    }
    manifest_path.write_text(json.dumps(manifest))
    assert inspect(output) == {"packs": 1, "questions": 1, "figures": 0}

    inventory_path.write_bytes(inventory_bytes + b"\n")
    with pytest.raises(ValueError, match="does not match the archive inventory"):
        inspect(output)
    inventory = json.loads(inventory_bytes)
    inventory["quarantined"][0]["question_id"] = included["id"]
    inventory_path.write_text(json.dumps(inventory))
    manifest["quarantine_approval"].update(
        question_ids=[included["id"]],
        inventory_sha256=sha256(inventory_path.read_bytes()).hexdigest(),
    )
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="present in a release pack"):
        inspect(output)
