import json

from backend.app.api.routes.jee_main import INDEX_KEY
from backend.tests.test_student_identity import BASE, ORIGIN, register

CHAPTER = "1" * 24
PATH = BASE + "/jee-main/chapters/" + CHAPTER
CHOICE = "2" * 24
NUMERIC = "3" * 24
OLD = "4" * 24


def test_jee_main_filters_and_checks_without_exposing_answers(client):
    storage = client.app.state.storage
    storage.put(INDEX_KEY, json.dumps({"chapters": [
        {"id": CHAPTER, "years": [2017, 2025, 2026], "count": 3},
    ], "total": 3}).encode())
    storage.put(f"jee-main-{CHAPTER}.json", json.dumps([
        {
            "id": CHOICE, "year": 2026, "paper": "2026 Shift 1", "kind": "choice",
            "prompt": "Choose a value", "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}],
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
    catalog = client.get(BASE + "/jee-main").json()
    assert catalog["min_year"] == 2018
    assert catalog["chapters"][0]["years"] == [2025, 2026]
    assert catalog["total"] is None  # Historical index lacks year-specific counts
    page = client.get(PATH + "/question", params={"year": 2025}).json()
    assert page["total"] == 1 and page["question"]["id"] == NUMERIC
    assert "answer" not in page["question"] and "solution" not in page["question"]
    assert client.get(PATH + "/question", params={"index": 2}).status_code == 404
    assert client.get(PATH + "/question", params={"year": 2017}).status_code == 422

    def check(question_id, answer):
        return client.post(PATH + "/check", json={"question_id": question_id, "answer": answer}, headers=ORIGIN)

    assert check(CHOICE, "A").json() == {"correct": False, "answer": "B", "solution": "Explanation"}
    assert check(NUMERIC, "2.500").json()["correct"] is True
    assert check(NUMERIC, "2.51").json()["correct"] is False
    assert check(NUMERIC, "NaN").status_code == 422
    assert check(OLD, "A").status_code == 404
