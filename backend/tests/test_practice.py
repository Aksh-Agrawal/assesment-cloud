from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from json import loads
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    LibrarySelection,
    PracticeSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    ProfileLinkSession,
    StudentLibraryPublication,
)
from backend.tests.test_library import publish
from backend.tests.test_student_identity import BASE, ORIGIN, PASSWORD, create, register
from backend.tests.test_student_identity import client as student_client


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    yield from student_client.__wrapped__(request, tmp_path)


@pytest.fixture(autouse=True)
def cleanup(client):
    yield
    with client.app.state.session_factory() as session:
        for model in (PracticeSession, AttemptResponse, Attempt, ProfileContentDelivery,
                      LibrarySelection, StudentLibraryPublication, ProfileDeviceLink, ProfileLinkSession):
            session.execute(delete(model))
        session.commit()


def prepare(client):
    publish(client)
    account = register(client)
    profile = create(client)
    assert client.post(BASE + "/profiles/" + profile["id"] + "/library", headers=ORIGIN,
                       json={"set_id": "biology-cell-practice-01"}).status_code == 201
    return account, profile


def start(client, profile, attempt_id=None):
    response = client.post(BASE + "/profiles/" + profile["id"] + "/practice/start", headers=ORIGIN,
        json={"attempt_id": attempt_id or str(uuid4()), "set_id": "biology-cell-practice-01"})
    assert response.status_code == 201, response.text
    return response.json()


def save(client, draft, progress=None, mutation_id=None):
    body = {"revision": draft["revision"], "mutation_id": mutation_id or str(uuid4()),
            "progress": progress or draft["progress"]}
    response = client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN, json=body)
    assert response.status_code == 200, response.text
    return response.json(), body


def confirm(client, draft):
    progress = deepcopy(draft["progress"])
    progress["phase"] = "submit_confirm"
    return save(client, draft, progress)[0]


def test_start_eligibility_pin_and_autosave_resume(client):
    _, profile = prepare(client)
    other = create(client, "JEE")
    assert client.post(BASE + "/profiles/" + other["id"] + "/practice/start", headers=ORIGIN,
        json={"attempt_id": str(uuid4()), "set_id": "biology-cell-practice-01"}).status_code == 404
    draft = start(client, profile)
    assert draft["source"] == "web" and draft["version"] == 1
    assert "correct_key" not in str(draft) and "explanation" not in str(draft)
    assert start(client, profile, draft["attempt_id"])["attempt_id"] == draft["attempt_id"]
    progress = deepcopy(draft["progress"])
    progress["responses"][0].update(selected_key="A", confidence="sure", marked_review=True, response_time_ms=1234)
    progress["current_index"] = 1
    saved, body = save(client, draft, progress)
    # Lost save response -> retry exactly the same operation.
    retried = client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN, json=body)
    assert retried.status_code == 200 and retried.json()["revision"] == saved["revision"]
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).json()["progress"] == progress
    assert saved["question_order"] == draft["question_order"]
    assert client.get(BASE + "/profiles/" + profile["id"] + "/history").json()["items"] == []
    assert client.get(BASE + "/profiles/" + profile["id"] + "/practice").json()[0]["attempt_id"] == draft["attempt_id"]
    publish(client, 2)
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).json()["version"] == 1
    assert start(client, profile)["version"] == 2
    stale = {**body, "mutation_id": str(uuid4())}
    assert client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN, json=stale).status_code == 409


def test_server_scoring_result_review_retry_and_conflict(client):
    _, profile = prepare(client)
    draft = start(client, profile)
    with client.app.state.session_factory() as session:
        pinned = session.get(PracticeSession, UUID(draft["attempt_id"])).content_snapshot
    state = deepcopy(draft["progress"])
    q = pinned["questions"]
    state["responses"][0].update(selected_key=q[0]["correct_key"], confidence="sure", response_time_ms=100)
    wrong = next(key for key in "ABCD" if key != q[1]["correct_key"])
    state["responses"][1].update(selected_key=wrong, confidence="guessing", marked_review=True, response_time_ms=200)
    state["phase"] = "submit_confirm"
    saved, _ = save(client, draft, state)
    url = BASE + "/practice/" + draft["attempt_id"] + "/submit"
    response = client.post(url, headers=ORIGIN, json={"revision": saved["revision"]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["result"]["score"] == 3
    assert result["result"]["maximum_score"] == 80
    assert result["result"]["correct"] == 1 and result["result"]["wrong"] == 1
    assert result["result"]["skipped"] == 18
    assert result["result"]["accuracy"] == .5 and result["result"]["duration_ms"] == 300
    assert result["review"][0]["correct_key"] == q[0]["correct_key"]
    assert result["review"][1]["marked_review"] is True
    assert client.post(url, headers=ORIGIN, json={"revision": saved["revision"]}).json() == result
    assert client.post(url, headers=ORIGIN, json={"revision": saved["revision"] + 1}).status_code == 409
    assert client.post(url, headers=ORIGIN, json={"revision": saved["revision"], "score": 999}).status_code == 422
    assert client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN,
        json={"revision": saved["revision"], "mutation_id": str(uuid4()), "progress": state}).status_code == 409
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(Attempt.id))) == 1
        assert session.scalar(select(func.count(AttemptResponse.id))) == 20


def test_cross_account_uuid_tampering_both_directions(client):
    _, a = prepare(client)
    da = start(client, a)
    ca = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    register(client, "b@example.test")
    b = create(client)
    client.post(BASE + "/profiles/" + b["id"] + "/library", headers=ORIGIN,
                json={"set_id": "biology-cell-practice-01"})
    db = start(client, b)
    cb = client.cookies.get("assessment_student_session")
    for cookie, own, foreign, foreign_profile in [(ca, da, db, b), (cb, db, da, a)]:
        client.cookies.clear()
        client.cookies.set("assessment_student_session", cookie)
        assert client.get(BASE + "/practice/" + own["attempt_id"]).status_code == 200
        for method, suffix, body in [
            ("GET", "", None),
            ("PATCH", "", {"revision": 0, "mutation_id": str(uuid4()), "progress": foreign["progress"]}),
            ("POST", "/submit", {"revision": 0}),
        ]:
            assert client.request(method, BASE + "/practice/" + foreign["attempt_id"] + suffix,
                                   headers=ORIGIN, json=body).status_code == 404
        assert client.get(BASE + "/profiles/" + foreign_profile["id"] + "/history").status_code == 404
        assert client.get(BASE + "/profiles/" + foreign_profile["id"] + "/practice").status_code == 404
        done = confirm(client, own)
        assert client.post(BASE + "/practice/" + own["attempt_id"] + "/submit", headers=ORIGIN,
                           json={"revision": done["revision"]}).status_code == 200
    client.cookies.clear()
    client.cookies.set("assessment_student_session", ca)
    assert client.get(BASE + "/history/" + db["attempt_id"]).status_code == 404


def test_distinct_attempts_concurrent_submit_and_retention(client):
    _, profile = prepare(client)
    first, second = start(client, profile), start(client, profile)
    for draft in (first, second):
        saved = confirm(client, draft)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(
                BASE + "/practice/" + draft["attempt_id"] + "/submit", headers=ORIGIN,
                json={"revision": saved["revision"]}), range(2)))
        assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    history = client.get(BASE + "/profiles/" + profile["id"] + "/history").json()
    assert len(history["items"]) == 2 and first["attempt_id"] != second["attempt_id"]
    assert {i["source"] for i in history["items"]} == {"web"}
    selection = client.get(BASE + "/profiles/" + profile["id"] + "/library").json()[0]
    client.delete(BASE + "/profiles/" + profile["id"] + "/library/" + selection["id"], headers=ORIGIN)
    assert client.get(BASE + "/history/" + first["attempt_id"]).status_code == 200
    assert "device_id" not in str(history) and "profile_id" not in str(history).replace("study_profile_id", "")


def test_invalid_progress_cannot_change_question_universe_or_scores(client):
    _, profile = prepare(client)
    draft = start(client, profile)
    assert client.post(BASE + "/practice/" + draft["attempt_id"] + "/submit", headers=ORIGIN,
                       json={"revision": 0}).status_code == 409
    body = {"revision": 0, "mutation_id": str(uuid4()), "progress": deepcopy(draft["progress"])}
    body["progress"]["responses"][0]["question_id"] = "foreign-question"
    assert client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN, json=body).status_code == 422
    body["progress"] = deepcopy(draft["progress"])
    body["progress"]["responses"][0]["score"] = 10000
    assert client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN, json=body).status_code == 422


def test_practice_data_prevents_downgrade_and_save_conflict_is_safe(client):
    from alembic import command
    from alembic.config import Config
    _, profile = prepare(client)
    draft = start(client, profile)
    mutation = str(uuid4())
    saved, body = save(client, draft, mutation_id=mutation)
    conflicting = deepcopy(body)
    conflicting["progress"]["responses"][0]["marked_review"] = True
    assert client.patch(BASE + "/practice/" + draft["attempt_id"], headers=ORIGIN,
                        json=conflicting).status_code == 409
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = client.app.state.settings.database_url
    if client.app.state.engine.dialect.name == "sqlite":
        command.stamp(config, "head")
    with pytest.raises(RuntimeError, match="Practice data exists"):
        command.downgrade(config, "20261029_01")
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).json()["revision"] == saved["revision"]


def test_device_upload_cannot_take_a_reserved_browser_uuid(client, payload, auth_headers):
    from backend.tests.conftest import upload_headers
    _, profile = prepare(client)
    draft = start(client, profile)
    payload["attempt_id"] = draft["attempt_id"]
    response = client.put("/api/v1/attempts/" + draft["attempt_id"], json=payload,
        headers=upload_headers(auth_headers, draft["attempt_id"]))
    assert response.status_code == 409
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).json()["revision"] == 0
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(Attempt.id))) == 0


def test_verified_recovery_requires_a_delayed_fresh_check(client):
    profile = prepare(client)[1]
    baseline = start(client, profile)
    analytics = f"{BASE}/profiles/{profile['id']}/analytics"
    assert client.get(analytics).json()["recovery"] == []

    def finish(draft, *answers):
        progress = deepcopy(draft["progress"])
        for response, (selected_key, confidence) in zip(progress["responses"], answers):
            response.update(selected_key=selected_key, confidence=confidence)
        progress["phase"] = "submit_confirm"
        saved, _ = save(client, draft, progress)
        result = client.post(
            f"{BASE}/practice/{draft['attempt_id']}/submit",
            json={"revision": saved["revision"]}, headers=ORIGIN,
        )
        assert result.status_code == 200, result.text

    def history():
        [concept] = client.get(analytics).json()["recovery"]
        return [(answer["confidence"], answer["is_correct"])
                for answer in concept["confidence_history"]]

    finish(baseline, ("B", "sure"))
    [concept] = client.get(analytics).json()["recovery"]
    assert (concept["topic"], concept["status"]) == ("Cell Theory", "waiting")
    assert history() == [("sure", False)]
    endpoint = f"{analytics}/recovery/{concept['id']}/start"
    assert client.post(endpoint, json={"attempt_id": str(uuid4())}, headers=ORIGIN).status_code == 409

    pack = loads(Path("content/sample_biology.json").read_bytes())
    pack["set"]["id"] = "recovery-variant-fixture"
    original = pack["questions"][0]
    duplicate = dict(original, id="recovery-copy-question")
    variant = dict(original, id="recovery-fresh-question", position=2,
                   question_text="Which principle describes the origin of a new cell?")
    next_variant = dict(original, id="recovery-second-question", position=3,
                        question_text="Which cell theory principle does cell division illustrate?")
    pack["questions"] = [duplicate, variant, next_variant]
    publish(client, pack=pack)
    now = client.app.state.clock()
    client.app.state.clock = lambda: now + timedelta(days=7, minutes=1)
    assert client.post(BASE + "/auth/login", json={"email": "a@example.com", "password": PASSWORD},
                       headers=ORIGIN).status_code == 200

    finish(start(client, profile), ("A", "sure"))
    assert history() == [("sure", False)]
    assert client.get(analytics).json()["recovery"][0]["status"] == "ready"

    body = {"attempt_id": str(uuid4())}
    first_check = client.post(endpoint, json=body, headers=ORIGIN)
    assert first_check.status_code == 201, first_check.text
    draft = first_check.json()
    assert draft["question_order"] == [variant["id"]]
    assert "correct_key" not in draft["questions"][0]
    assert client.get(analytics).json()["recovery"][0]["status"] == "in_progress"
    assert history() == [("sure", False)]
    assert client.post(endpoint, json=body, headers=ORIGIN).json()["attempt_id"] == draft["attempt_id"]
    concurrent_retry = client.post(endpoint, json={"attempt_id": str(uuid4())}, headers=ORIGIN)
    assert concurrent_retry.json()["attempt_id"] == draft["attempt_id"]
    finish(draft, ("A", "guessing"))
    [concept] = client.get(analytics).json()["recovery"]
    assert concept["status"] == "ready"
    assert concept["last_check_attempt_id"] == draft["attempt_id"]
    assert concept["verified_attempt_id"] is None

    next_check = client.post(endpoint, json={"attempt_id": str(uuid4())}, headers=ORIGIN)
    assert next_check.status_code == 201, next_check.text
    next_draft = next_check.json()
    assert next_draft["question_order"] == [next_variant["id"]]
    finish(next_draft, ("A", "not_sure"))
    assert history() == [("sure", False), ("guessing", True), ("not_sure", True)]
    [concept] = client.get(analytics).json()["recovery"]
    assert concept["status"] == "recovered"
    assert concept["verified_attempt_id"] == next_draft["attempt_id"]
    assert not concept["can_start"]

    with client.app.state.session_factory() as session:
        stored = session.get(PracticeSession, UUID(next_draft["attempt_id"]))
        assert stored.content_snapshot["recovery_concept"] == concept["id"]

    # Fresh answers in ordinary practice extend the timeline even after recovery.
    pack["set"]["id"] = "recovery-follow-up-fixture"
    pack["questions"] = [
        dict(original, id="follow-up-first", question_text="What does cell division demonstrate?"),
        dict(original, id="follow-up-second", position=2,
             question_text="How does a new cell arise according to cell theory?"),
    ]
    publish(client, pack=pack)
    profile_path = f"{BASE}/profiles/{profile['id']}"
    set_id = pack["set"]["id"]
    assert client.post(f"{profile_path}/library", json={"set_id": set_id},
                       headers=ORIGIN).status_code == 201
    follow_up = client.post(f"{profile_path}/practice/start",
                            json={"attempt_id": str(uuid4()), "set_id": set_id}, headers=ORIGIN)
    assert follow_up.status_code == 201, follow_up.text
    finish(follow_up.json(), ("A", "sure"), ("B", "sure"))
    assert client.get(analytics).json()["recovery"][0]["status"] == "waiting"
    assert history() == [
        ("sure", False), ("guessing", True), ("not_sure", True), ("sure", True), ("sure", False),
    ]

    register(client, "other@example.com")
    assert client.get(analytics).status_code == 404
    assert client.post(endpoint, json=body, headers=ORIGIN).status_code == 404
