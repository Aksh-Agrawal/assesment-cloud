import json
from pathlib import Path
from uuid import uuid4

import pytest

from backend.app.services.jee_scope import chapter_branch
from backend.tests.test_student_identity import BASE, create, register
from backend.tools.annotate_jee_chemistry import annotate
from backend.tools.prepare_jee_pi import prepare_question


@pytest.mark.parametrize("subject,title,expected", [
    ("Chemistry", "General Organic Chemistry", "Organic Chemistry"),
    ("Chemistry", "Coordination Compounds", "Inorganic Chemistry"),
    ("Chemistry", "Chemical Bonding and Molecular Structure", "Inorganic Chemistry"),
    ("Chemistry", "Thermodynamics (C)", None),
    ("Chemistry", "Practical Chemistry", None),
    ("Physics", "General Organic Chemistry", None),
])
def test_scope(subject, title, expected):
    assert chapter_branch({"subject": subject, "title": title}) == expected


def test_annotation_preserves_source_and_difficulty_through_pack(tmp_path):
    bank, raw, output = (tmp_path / name for name in ("bank", "raw", "out"))
    bank.mkdir()
    raw.mkdir()
    chapter_id = "a" * 24
    question_id = "b" * 24
    chapter = {"id": chapter_id, "subject": "Chemistry", "title": "General Organic Chemistry"}
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps([chapter]))
    (bank / "jee-main-index.json").write_text(json.dumps({"chapters": [chapter], "total": 1}))
    (raw / f"{chapter_id}.json").write_text(json.dumps([{"_id": question_id, "level": 3}]))
    question = {"id": question_id, "year": 2026, "paper": "2026 Shift 1", "kind": "choice",
                "prompt": "Which compound is chiral?", "solution": "Check the stereocentre.",
                "options": [{"key": "A", "text": "Example"}], "answer": "A"}
    original = json.dumps([question])
    (bank / f"jee-main-{chapter_id}.json").write_text(original)
    result = annotate(catalog, raw, bank, output)
    assert result["questions"] == 1 and result["hard"] == 1
    metadata = json.loads((output / "jee-main-annotations.json").read_text())["questions"][question_id]
    assert metadata["subtopic"] == "Stereoisomerism"
    assert metadata["needs_review"] and metadata["status"] == "provisional"
    assert (bank / f"jee-main-{chapter_id}.json").read_text() == original
    [enriched] = json.loads((output / f"jee-main-{chapter_id}.json").read_text())
    prepared, missing = prepare_question(enriched, chapter, {}, Path(), output)
    assert not missing and prepared["difficulty"] == 5
    with pytest.raises(ValueError, match="new destination"):
        annotate(catalog, raw, bank, output)


def test_api_blocks_out_of_scope_and_exposes_only_safe_annotations(client):
    storage = client.app.state.storage
    organic, physics = "a" * 24, "b" * 24
    qid = "c" * 24
    storage.put("jee-main-index.json", json.dumps({"chapters": [
        {"id": organic, "subject": "Chemistry", "title": "General Organic Chemistry", "years": [2026], "count": 1},
        {"id": physics, "subject": "Physics", "title": "Laws of Motion", "years": [2026], "count": 1},
    ]}).encode())
    storage.put(f"jee-main-{organic}.json", json.dumps([{
        "id": qid, "year": 2026, "paper": "2026", "kind": "choice", "prompt": "Chiral?",
        "options": [{"key": "A", "text": "Example"}], "answer": "A", "solution": "Secret solution",
    }]).encode())
    storage.put("jee-main-annotations.json", json.dumps({"questions": {qid: {
        "difficulty": 5, "subtopic": "Stereoisomerism", "status": "provisional",
    }}}).encode())
    register(client)
    catalog = client.get(BASE + "/jee-main").json()
    assert catalog["available_total"] == 1
    assert [c["available"] for c in catalog["chapters"]] == [True, False]
    path = BASE + "/jee-main/chapters/"
    assert client.get(path + physics + "/question").status_code == 403
    question = client.get(path + organic + "/question").json()["question"]
    assert question["difficulty"] == 5 and question["subtopic"] == "Stereoisomerism"
    assert question["annotation_status"] == "provisional"
    assert "answer" not in question and "solution" not in question


def test_removed_questions_stay_out_of_counts_answers_and_new_packs(client, tmp_path):
    from backend.app.services.jee_scope import EXCLUDED_BY_CHAPTER
    from backend.tests.test_jee_pack_preparation import source_question
    from backend.tools.prepare_jee_pi import prepare

    chapter_id = next(iter(EXCLUDED_BY_CHAPTER))
    excluded_id = EXCLUDED_BY_CHAPTER[chapter_id][0]
    kept = source_question(1, 2026)
    removed = {**source_question(2, 2026), "id": excluded_id}
    chapter = {"id": chapter_id, "subject": "Chemistry", "title": "General Organic Chemistry",
               "years": [2026], "count": 2, "year_counts": {"2026": 2}}
    index = json.dumps({"chapters": [chapter], "total": 2}).encode()
    rows = json.dumps([removed, kept]).encode()
    storage = client.app.state.storage
    storage.put("jee-main-index.json", index)
    storage.put(f"jee-main-{chapter_id}.json", rows)
    register(client)
    profile = create(client, "JEE")
    catalog = client.get(BASE + "/jee-main").json()
    assert catalog["available_total"] == 1
    assert catalog["chapters"][0]["count"] == 1
    path = BASE + f"/jee-main/chapters/{chapter_id}"
    page = client.get(path + "/question").json()
    assert page["total"] == 1 and page["question"]["id"] == kept["id"]
    assert client.get(path + "/question?index=1").status_code == 404
    from backend.tests.test_student_identity import ORIGIN
    assert client.post(path + "/check", headers=ORIGIN,
                       json={"question_id": excluded_id, "answer": "A", "profile_id": profile["id"],
                             "attempt_id": str(uuid4()), "confidence": "sure"}).status_code == 404
    bank, cache, output = (tmp_path / name for name in ("bank", "cache", "out"))
    bank.mkdir()
    cache.mkdir()
    (bank / "jee-main-index.json").write_bytes(index)
    (bank / f"jee-main-{chapter_id}.json").write_bytes(rows)
    assert prepare(bank, cache, output) == (1, 0)
    pack = output / f"jee-main-pi-{chapter_id}.json"
    assert [q["id"] for q in json.loads(pack.read_text())["questions"]] == [kept["id"]]
