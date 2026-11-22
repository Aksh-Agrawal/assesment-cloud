from base64 import b64decode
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
from backend.tests.conftest import TOKEN
from backend.tests.test_library import link, publish
from backend.tests.test_student_identity import BASE, ORIGIN, PASSWORD, create, register
from backend.tests.test_student_identity import client as student_client
from shared.hashing import sha256_bytes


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


def test_configured_practice_pins_matching_questions_and_scores_only_those(client):
    pack = loads(Path("content/sample_biology.json").read_text())
    pack["schema_version"] = 2
    numerical = pack["questions"][::3][:3]
    for question in numerical:
        question.update(topic="Cell structure", difficulty=4, options=[], correct_key="2.5")
    pack["questions"][1].update(topic="Cell structure", difficulty=4)
    pack["questions"][2].update(topic="Cell structure", difficulty=3, options=[], correct_key="2.5")
    publish(client, pack=pack)
    register(client)
    profile = create(client)
    base = BASE + "/profiles/" + profile["id"]
    set_id = pack["set"]["id"]
    setup_url = base + "/practice/setup"
    assert client.get(setup_url, params={"set_id": set_id}).status_code == 404
    assert client.post(base + "/library", headers=ORIGIN, json={"set_id": set_id}).status_code == 201

    setup = client.get(setup_url, params={"set_id": set_id}).json()
    assert setup["question_count"] == 20
    assert {"topic": "Cell structure", "difficulty": "challenge", "question_type": "numerical",
            "count": 3} in setup["facets"]
    assert "correct_key" not in str(setup)
    config = {"pack_version": 1, "question_count": 2, "difficulty": "challenge",
              "topic": "Cell structure", "question_type": "numerical", "shuffle": True}
    body = {"attempt_id": str(uuid4()), "set_id": set_id, "configuration": config}
    start_url = base + "/practice/start"
    for override, status in [({"question_count": 4}, 422), ({"topic": "No match"}, 422),
                             ({"pack_version": 2}, 409)]:
        invalid = {**body, "configuration": {**config, **override}}
        assert client.post(start_url, headers=ORIGIN, json=invalid).status_code == status
    response = client.post(start_url, headers=ORIGIN, json=body)
    assert response.status_code == 201, response.text
    draft = response.json()
    assert len(draft["question_order"]) == len(set(draft["question_order"])) == 2
    assert set(draft["question_order"]) <= {q["id"] for q in numerical}
    assert client.post(start_url, headers=ORIGIN, json=body).json() == draft
    conflict = {**body, "configuration": {**config, "shuffle": False}}
    assert client.post(start_url, headers=ORIGIN, json=conflict).status_code == 409
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).json() == draft
    assert client.get(base + "/practice").json()[0]["question_count"] == 2

    progress = deepcopy(draft["progress"])
    progress["phase"] = "submit_confirm"
    progress["responses"][0].update(selected_key="2.50", confidence="sure")
    saved, _ = save(client, draft, progress)
    submitted = client.post(BASE + "/practice/" + draft["attempt_id"] + "/submit", headers=ORIGIN,
                            json={"revision": saved["revision"]})
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["result"]["maximum_score"] == 8
    assert result["result"]["correct"] == 1 and result["result"]["skipped"] == 1
    assert [item["question_id"] for item in result["review"]] == draft["question_order"]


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
    for item in history["items"]:
        assert item["result"]["answered"] == item["result"]["correct"] + item["result"]["wrong"]
        assert item["result"]["response_time_ms"] == 0
        assert item["result"]["average_response_time_ms"] is None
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
        command.stamp(config, "20261029_02")
    with pytest.raises(RuntimeError, match="Practice data exists"):
        command.downgrade(config, "20261029_01")
    # SQLite may already have applied unrelated downgrade DDL when the guard fires.
    with client.app.state.session_factory() as session:
        revision = session.scalar(select(PracticeSession.revision).where(
            PracticeSession.id == UUID(draft["attempt_id"]),
        ))
    assert revision == saved["revision"]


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


def test_verified_recovery_is_mixed_into_the_next_eligible_practice(client):
    profile = prepare(client)[1]
    baseline = start(client, profile)
    profile_path = f"{BASE}/profiles/{profile['id']}"
    analytics = f"{profile_path}/analytics"
    assert client.get(analytics).json()["recovery"] == []

    def finish(draft, question_id, answer, confidence):
        progress = deepcopy(draft["progress"])
        response = next(row for row in progress["responses"] if row["question_id"] == question_id)
        response.update(selected_key=answer, confidence=confidence)
        progress["phase"] = "submit_confirm"
        saved, _ = save(client, draft, progress)
        url = f"{BASE}/practice/{draft['attempt_id']}/submit"
        body = {"revision": saved["revision"]}
        result = client.post(url, json=body, headers=ORIGIN)
        assert result.status_code == 200, result.text
        assert client.post(url, json=body, headers=ORIGIN).json() == result.json()
        return result.json()["result"]

    first_id = baseline["question_order"][0]
    assert "verified_recovery" not in finish(baseline, first_id, "B", "not_sure")
    [concept] = client.get(analytics).json()["recovery"]
    assert concept["topic"] == "Cell Theory"
    assert concept["verified_attempt_id"] is None
    endpoint = f"{analytics}/recovery/{concept['id']}/start"
    assert client.post(endpoint, json={"attempt_id": str(uuid4())}, headers=ORIGIN).status_code == 409

    pack = loads(Path("content/sample_biology.json").read_bytes())
    pack["set"]["id"] = "recovery-variant-fixture"
    original = pack["questions"][0]
    duplicate = dict(original, id="recovery-copy-question")
    ordinary = dict(pack["questions"][1], topic="Organelles",
                    question_text="Which organelle releases energy for the cell?")
    variants = [
        dict(original, id="recovery-fresh-question", position=3,
             question_text="Which principle describes the origin of a new cell?"),
        dict(original, id="recovery-second-question", position=4,
             question_text="Which cell theory principle does cell division illustrate?"),
    ]
    pack["questions"] = [duplicate, ordinary, *variants]
    publish(client, pack=pack)
    set_id = pack["set"]["id"]
    assert client.post(f"{profile_path}/library", json={"set_id": set_id},
                       headers=ORIGIN).status_code == 201

    def follow_up(**configuration):
        body = {"attempt_id": str(uuid4()), "set_id": set_id,
                "configuration": {"pack_version": 1, "question_count": 2, **configuration}}
        url = f"{profile_path}/practice/start"
        response = client.post(url, json=body, headers=ORIGIN)
        assert response.status_code == 201, response.text
        assert client.post(url, json=body, headers=ORIGIN).json() == response.json()
        assert "automatic_recovery" not in response.text and "correct_key" not in response.text
        return response.json()

    filtered = follow_up(topic="Organelles", question_count=1)
    assert filtered["question_order"] == [ordinary["id"]]
    assert "verified_recovery" not in finish(filtered, ordinary["id"], ordinary["correct_key"], "not_sure")
    assert len(client.get(analytics).json()["recovery"]) == 1

    fresh_ids = {q["id"] for q in variants}
    draft = follow_up()
    assert len(draft["question_order"]) == 2
    [first_check] = fresh_ids.intersection(draft["question_order"])
    assert "verified_recovery" not in finish(draft, first_check, "A", "guessing")
    [pending] = client.get(analytics).json()["recovery"]
    assert pending["last_check_attempt_id"] == draft["attempt_id"]
    assert pending["verified_attempt_id"] is None

    next_draft = follow_up()
    assert len(next_draft["question_order"]) == 2
    [next_check] = fresh_ids.intersection(next_draft["question_order"])
    assert next_check != first_check
    assert finish(next_draft, next_check, "A", "not_sure")["verified_recovery"] == ["Cell Theory"]
    result = client.get(f"{BASE}/history/{next_draft['attempt_id']}").json()["result"]
    assert result["verified_recovery"] == ["Cell Theory"]
    [recovered] = client.get(analytics).json()["recovery"]
    assert recovered["status"] == "recovered"
    assert recovered["verified_attempt_id"] == next_draft["attempt_id"]
    assert [(item["confidence"], item["is_correct"]) for item in recovered["confidence_history"]] == [
        ("not_sure", False), ("guessing", True), ("not_sure", True),
    ]

    register(client, "other@example.com")
    assert client.get(analytics).status_code == 404


def test_practice_figure_uses_the_owned_snapshot_and_checks_integrity(client):
    png = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jE9sAAAAASUVORK5CYII="
    )
    digest = sha256_bytes(png)
    storage_key = f"figure-{digest}.png"
    pack = loads(Path("content/sample_biology.json").read_bytes())
    pack["questions"][0]["media_ref"] = f"media/{digest}.png"
    publish(client, pack=pack)
    client.app.state.storage.put(storage_key, png)
    register(client)
    profile = create(client)
    path = f"{BASE}/profiles/{profile['id']}/library"
    assert client.post(path, json={"set_id": pack["set"]["id"]}, headers=ORIGIN).status_code == 201
    draft = start(client, profile)
    figure_path = draft["questions"][0]["figure_url"].replace("/api/student", BASE, 1)
    assert draft["questions"][1]["figure_url"] is None
    figure = client.get(figure_path)
    assert (figure.status_code, figure.headers["content-type"], figure.content) == (200, "image/png", png)
    client.app.state.storage.put(storage_key, png + b"changed")
    assert client.get(figure_path).status_code == 404
    client.app.state.storage.put(storage_key, png)
    register(client, "other@example.com")
    assert client.get(figure_path).status_code == 404



def test_knowledge_recommendation_and_delayed_retry(client):
    _, profile = prepare(client)
    other = create(client, "Other learner")
    analytics = f"{BASE}/profiles/{profile['id']}/analytics"
    initial = client.app.state.clock()
    client.app.state.clock = lambda: initial
    map_url = analytics + "/knowledge"
    map_params = {"window": 5, "view": "map"}
    unassessed = client.get(map_url, params=map_params).json()
    assert unassessed["overall"]["rated"] == 0
    assert unassessed["subjects"][0]["label"] == "Biology"
    assert unassessed["topics"] and all(
        topic["accuracy"] is None and topic["attempt_count"] == 0 for topic in unassessed["topics"]
    )

    def advance(days):
        client.app.state.clock = lambda: initial + timedelta(days=days)
        login = client.post(BASE + "/auth/login", headers=ORIGIN,
                            json={"email": "a@example.com", "password": PASSWORD})
        assert login.status_code == 200, login.text

    def finish(draft, answer, confidence):
        progress = deepcopy(draft["progress"])
        progress["phase"] = "submit_confirm"
        progress["responses"][0].update(selected_key=answer, confidence=confidence)
        saved, _ = save(client, draft, progress)
        result = client.post(BASE + "/practice/" + draft["attempt_id"] + "/submit",
                             headers=ORIGIN, json={"revision": saved["revision"]})
        assert result.status_code == 200, result.text
        retry = client.post(BASE + "/practice/" + draft["attempt_id"] + "/submit",
                            headers=ORIGIN, json={"revision": saved["revision"]})
        assert retry.status_code == 200
        assert retry.json()["attempt_id"] == result.json()["attempt_id"]
        return result.json()

    first = finish(start(client, profile), "B", "sure")
    assert first["review"][0]["topic"] == "Cell Theory"
    assert first["review"][0]["response_id"]
    knowledge = client.get(analytics + "/knowledge", params={"window": 5}).json()
    assert knowledge["overall"]["quadrants"]["confident_wrong"] == 1
    assert knowledge["topics"][0]["evidence"][0]["attempt_id"] == first["attempt_id"]
    assert client.get(analytics + "/knowledge", params={"window": 7}).status_code == 422
    other_map = f"{BASE}/profiles/{other['id']}/analytics/knowledge"
    assert client.get(other_map).json()["overall"]["rated"] == 0
    assert client.get(other_map, params=map_params).json()["topics"] == []
    assert client.get(other_map + "/trend").json()["points"] == []
    filtered = client.get(map_url, params={
        **map_params, "quadrant": "confident_wrong", "subject": "biology", "sort": "misconceptions",
    }).json()
    [mistake] = filtered["topics"]
    assert filtered["attempt_count"] == 1 and mistake["attempt_count"] == 1
    assert mistake["topic"] == "Cell Theory" and mistake["accuracy"] == 0
    assert mistake["rated"] == 1 and mistake["graded"] == 1
    assert "evidence" not in mistake
    detail = client.get(map_url, params={
        **map_params, "topic_id": mistake["id"], "quadrant": "confident_wrong",
    }).json()
    [answer] = detail["evidence"]
    assert detail["total"] == 1 and answer["attempt_id"] == first["attempt_id"]
    assert client.get(BASE + "/history/" + answer["attempt_id"]).status_code == 200
    assert client.get(map_url, params={**map_params, "chapter": "unrelated"}).json()["topics"] == []
    [point] = client.get(map_url + "/trend", params={"period": "7", "topic_id": mistake["id"]}).json()["points"]
    assert (point["graded"], point["sure"], point["accuracy"], point["high_confidence_error_rate"]) == (1, 1, 0, 1)
    strategy = client.post(analytics + "/exam-strategy", headers=ORIGIN,
                           json={"window": 5}).json()
    assert strategy["break_even"]["threshold"] == 0.2
    assert strategy["modelled_questions"] == 0

    [concept] = client.get(analytics).json()["recovery"]
    assert mistake["id"] == concept["id"]
    route = f"{analytics}/recovery/{concept['id']}"
    recommendation = concept["recommendation"]
    assert recommendation["reason"] == "possible_understanding_gap"
    body = {"recommendation_id": recommendation["id"]}
    for _ in range(2):
        assert client.post(route + "/dismiss", headers=ORIGIN, json=body).json()["dismissed"]
    assert client.get(analytics).json()["recovery"][0]["status"] == "dismissed"
    assert not client.post(route + "/dismiss", headers=ORIGIN,
                           json={**body, "dismissed": False}).json()["dismissed"]

    advance(7)
    assert client.get(analytics).json()["recovery"][0]["status"] == "no_questions"
    pack = loads(Path("content/sample_biology.json").read_bytes())
    source = pack["questions"][0]
    pack["set"]["id"] = "retention-fresh-fixture"
    pack["questions"] = [dict(source, id=f"retention-q-{index}", position=index,
                              question_text=f"New cell theory reasoning prompt {index}.")
                         for index in range(1, 5)]
    publish(client, pack=pack)

    def check(stage=None):
        body = {"attempt_id": str(uuid4())}
        if stage:
            body["stage"] = stage
        response = client.post(route + "/start", headers=ORIGIN, json=body)
        assert response.status_code == 201, response.text
        assert "correct_key" not in response.text
        assert client.post(route + "/start", headers=ORIGIN, json=body).json() == response.json()
        return response.json()

    profile_path = f"{BASE}/profiles/{profile['id']}"
    assert client.post(profile_path + "/library", headers=ORIGIN,
                       json={"set_id": pack["set"]["id"]}).status_code == 201

    def automatic_check():
        response = client.post(profile_path + "/practice/start", headers=ORIGIN, json={
            "attempt_id": str(uuid4()), "set_id": pack["set"]["id"],
            "configuration": {"pack_version": 1, "question_count": 1},
        })
        assert response.status_code == 201, response.text
        return response.json()

    mapping = link(client, profile)
    [focused] = client.get(analytics).json()["recovery"]
    assert focused["can_start"] and focused["can_send_to_pi"]
    delivery = client.post(route + "/send-to-pi", headers=ORIGIN, params={"stage": focused["stage"]})
    assert delivery.status_code == 201, delivery.text
    assert client.post(route + "/send-to-pi", headers=ORIGIN,
                       params={"stage": focused["stage"]}).json() == delivery.json()
    device_path = f"/api/v1/profile-content/{mapping['link_id']}"
    set_id = delivery.json()["set_id"]
    auth = {"Authorization": "Bearer " + TOKEN}
    content = client.get(f"{device_path}/packs/{set_id}/1", headers=auth,
                         params={"local_profile_id": "p1"})
    assert content.status_code == 200, content.text
    [offline_question] = content.json()["questions"]
    installed = client.post(device_path + "/status", headers=auth, json={
        "local_profile_id": "p1", "set_id": set_id, "version": 1, "status": "installed",
    })
    assert installed.status_code == 200, installed.text

    recovery = check(focused["stage"])
    assert recovery["question_order"] == [offline_question["id"]]
    [in_progress] = client.get(analytics).json()["recovery"]
    assert in_progress["draft_id"] == recovery["attempt_id"]
    assert in_progress["pi_status"] == "installed"
    assert finish(recovery, "A", "sure")["result"]["verified_recovery"] == ["Cell Theory"]
    assert client.post(route + "/start", headers=ORIGIN, json={
        "attempt_id": str(uuid4()), "stage": focused["stage"],
    }).status_code == 409
    [scheduled] = client.get(analytics).json()["retention"]
    assert (scheduled["status"], scheduled["day"]) == ("upcoming", 3)
    advance(10)
    day_three = check(scheduled["stage"])
    assert day_three["question_order"] != recovery["question_order"]
    finish(day_three, "A", "not_sure")
    [scheduled] = client.get(analytics).json()["retention"]
    assert [item["day"] for item in scheduled["history"]] == [3]
    assert scheduled["day"] == 7
    assert not scheduled["can_start"]

    advance(14)
    day_seven = check(scheduled["stage"])
    finish(day_seven, "B", "not_sure")
    state = client.get(analytics).json()
    assert state["retention"][0]["status"] == "reinforcement"
    assert state["recovery"][0]["status"] == "waiting"
    assert state["retention"][0]["retry_at"] == state["recovery"][0]["due_at"]
    assert [event["passed"] for event in state["retention"][0]["history"]] == [True, False]
    register(client, "knowledge-other@example.com")
    assert client.get(map_url, params=map_params).status_code == 404
    assert client.get(map_url + "/trend").status_code == 404

    advance(17)
    retry = automatic_check()
    assert retry["question_order"] not in [recovery["question_order"],
                                           day_three["question_order"], day_seven["question_order"]]
    finish(retry, "A", "sure")
    [rescheduled] = client.get(analytics).json()["retention"]
    assert rescheduled["day"] == 3
    assert len(rescheduled["history"]) == 2
