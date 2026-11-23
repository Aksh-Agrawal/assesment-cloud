import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from backend.app.api.routes import jee_main
from backend.app.api.routes.jee_main import INDEX_KEY
from backend.tests.test_student_identity import BASE, ORIGIN, create, register

CHAPTER = "1" * 24
PATH = BASE + "/jee-main/chapters/" + CHAPTER
CHOICE = "2" * 24
NUMERIC = "3" * 24
OLD = "4" * 24


def test_jee_main_filters_and_checks_without_exposing_answers(client):
    storage = client.app.state.storage
    storage.put(INDEX_KEY, json.dumps({"chapters": [
        {"id": CHAPTER, "subject": "Chemistry", "title": "General Organic Chemistry", "years": [2017, 2025, 2026], "count": 3},
    ], "total": 3}).encode())
    storage.put(f"jee-main-{CHAPTER}.json", json.dumps([
        {
            "id": CHOICE, "year": 2026, "paper": "2026 Shift 1", "kind": "choice",
            "prompt": "Choose a value", "options": [{"key": key, "text": str(i)} for i, key in enumerate("ABCD", 1)],
            "answer": "B", "solution": "Explanation",
        },
        {
            "id": NUMERIC, "year": 2025, "paper": "2025 Shift 1", "kind": "numeric",
            "prompt": "Enter a value", "options": [], "answer": "2.50", "solution": "",
        },
        {
            "id": OLD, "year": 2017, "paper": "2017 Shift 1", "kind": "choice",
            "prompt": "Legacy question", "options": [{"key": "A", "text": "1"}],
            "answer": "A", "solution": "Legacy solution",
        },
    ]).encode())
    assert client.get(BASE + "/jee-main").status_code == 401
    assert client.get(PATH + "/question").status_code == 401
    register(client)
    profile = create(client, "JEE")
    catalog = client.get(BASE + "/jee-main").json()
    assert catalog["min_year"] == 2018
    assert catalog["chapters"][0]["years"] == [2025, 2026]
    assert catalog["chapters"][0]["count"] == 2
    assert catalog["total"] == 2
    page = client.get(PATH + "/question", params={"year": 2025}).json()
    assert page["total"] == 1 and page["question"]["id"] == NUMERIC
    assert "answer" not in page["question"] and "solution" not in page["question"]
    assert client.get(PATH + "/question", params={"index": 2}).status_code == 404
    assert client.get(PATH + "/question", params={"year": 2017}).status_code == 422

    def check(question_id, answer):
        return client.post(PATH + "/check", json={"question_id": question_id, "answer": answer, "profile_id": profile["id"],
                         "attempt_id": str(uuid4()), "confidence": "not_sure"}, headers=ORIGIN)

    result = check(CHOICE, "A").json()
    assert {key: result[key] for key in ("correct", "answer", "solution")} == {"correct": False, "answer": "B", "solution": "Explanation"}
    assert check(NUMERIC, "2.500").json()["correct"] is True
    assert check(NUMERIC, "2.51").json()["correct"] is False
    assert check(NUMERIC, "NaN").status_code == 422
    assert check(OLD, "A").status_code == 404


def test_jee_catalog_includes_published_pack_details_and_saved_state(monkeypatch):
    set_id = "jee-main-pi-" + CHAPTER
    pack = SimpleNamespace(
        set_id=set_id, version=1, title="JEE Main - Laws of Motion",
        subject="JEE Main Physics", chapter="Laws of Motion", question_count=12,
        size_bytes=2048, sha256="a" * 64, published_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )

    class Query:
        def where(self, *_args):
            return self

    class Session:
        saved_ids = set()

        def __init__(self):
            self.calls = 0

        def scalars(self, _query):
            self.calls += 1
            return iter([pack] if self.calls % 2 else self.saved_ids)

    class Storage:
        question_reads = 0

        @staticmethod
        def get(key):
            if key == INDEX_KEY:
                return json.dumps({"chapters": [{
                    "id": CHAPTER, "subject": "Physics", "title": "Laws of Motion",
                    "years": [2017, 2018, 2024], "count": 3,
                }], "total": None}).encode()
            if key == jee_main.VERIFIED_COUNTS_KEY:
                raise FileNotFoundError(key)
            if key == f"jee-main-{CHAPTER}.json":
                Storage.question_reads += 1
                return json.dumps([
                    {"year": 2017}, {"year": 2018}, {"year": 2024},
                ]).encode()
            raise AssertionError(f"Unexpected archive read: {key}")

    monkeypatch.setattr(jee_main, "latest_packs", lambda _account_id: Query())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(storage=Storage())))
    session = Session()
    account = SimpleNamespace(id="student-1")

    catalog = jee_main.catalog(request, session, account)
    [item] = catalog["chapters"][0]["library_packs"]
    assert catalog["chapters"][0]["years"] == [2018, 2024]
    assert catalog["chapters"][0]["count"] == 2
    assert catalog["total"] == 2
    assert item["set_id"] == set_id
    assert item["title"] == "JEE Main - Laws of Motion"
    assert item["version"] == 1 and item["question_count"] == 12
    assert item["saved"] is False

    session.saved_ids.add(set_id)
    catalog = jee_main.catalog(request, session, account)
    [saved_item] = catalog["chapters"][0]["library_packs"]
    assert saved_item["saved"] is True
    assert Storage.question_reads == 1


def test_jee_catalog_distinguishes_empty_chapters_from_unknown_counts(monkeypatch):
    unknown_chapter = "b" * 24

    class Query:
        def where(self, *_args):
            return self

    class Session:
        def scalars(self, _query):
            return iter(())

    class Storage:
        def get(self, key):
            if key == INDEX_KEY:
                return json.dumps({"chapters": [
                    {"id": CHAPTER, "subject": "Physics", "title": "Empty",
                     "years": [2018]},
                    {"id": unknown_chapter, "subject": "Chemistry", "title": "Unknown",
                     "years": [2018]},
                ]}).encode()
            if key == f"jee-main-{CHAPTER}.json":
                return b"[]"
            if key in (f"jee-main-{unknown_chapter}.json", jee_main.VERIFIED_COUNTS_KEY):
                raise FileNotFoundError(key)
            raise AssertionError(f"Unexpected archive read: {key}")

    monkeypatch.setattr(jee_main, "latest_packs", lambda _account_id: Query())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(storage=Storage())))
    account = SimpleNamespace(id="student-1")

    catalog = jee_main.catalog(request, Session(), account)

    assert [chapter["count"] for chapter in catalog["chapters"]] == [0, None]
    assert catalog["total"] is None


def test_catalog_uses_verified_year_counts_from_matching_index(monkeypatch):
    chapters = [{"id": CHAPTER, "subject": "Physics", "title": "Motion",
                 "years": [2017, 2018], "count": 12}]
    fingerprint = hashlib.sha256(json.dumps(
        chapters, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()

    class Storage:
        def get(self, key):
            if key == INDEX_KEY:
                return json.dumps({"chapters": chapters}).encode()
            if key == jee_main.VERIFIED_COUNTS_KEY:
                return json.dumps({
                    "source_chapters_sha256": fingerprint,
                    "chapters": {CHAPTER: {"2017": 8, "2018": 4}},
                }).encode()
            raise AssertionError(f"Unexpected archive read: {key}")

    monkeypatch.setattr(jee_main, "latest_packs", lambda _account: SimpleNamespace(
        where=lambda *_args: None,
    ))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(storage=Storage())))
    session = SimpleNamespace(scalars=lambda *_args: iter(()))
    catalog = jee_main.catalog(request, session, SimpleNamespace(id="student-1"))
    assert catalog["total"] == 4
    assert catalog["chapters"][0]["count"] == 4
