"""Four actual shipped demos exercise discovery, delivery, isolation and versioning."""

import json
from pathlib import Path

from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import QuestionSet, StudentLibraryPublication
from backend.tests.test_library import link, select_pack
from backend.tests.test_student_identity import BASE, ORIGIN, create, register
from backend.tools.seed_demo_library import seed


def test_neet_preview_uses_demo_fixtures_without_publishing_them(client):
    preview = BASE + "/library/streams/neet"
    assert client.get(preview).status_code == 401
    register(client)

    response = client.get(preview)
    assert response.status_code == 200
    content = json.loads(Path("content/sample_set_1.json").read_bytes())
    assert response.json() == {"questions": [question["question_text"] for question in content["questions"]]}
    assert client.get(BASE + "/library").json()["items"] == []
    assert "NEET" not in client.get(BASE + "/profile-streams").json()["streams"]


def test_four_demo_roles_and_non_destructive_remove(client, auth_headers):
    register(client)
    a, b = create(client, "NEET"), create(client, "JEE")
    with client.app.state.session_factory() as session:
        seed(session, client.app.state.storage)
        seed(session, client.app.state.storage)
    packs = client.get(BASE + "/library").json()["items"]
    assert len(packs) == 4 and all(p["question_count"] == 5 for p in packs)
    for number in (1, 2, 3, 4):
        select_pack(client, a, f"demo-sample-{number}")
    assert client.get(BASE + "/profiles/" + b["id"] + "/library").json() == []
    mapping = link(client, a, "sample-profile")
    base = BASE + "/profiles/" + a["id"] + "/library"
    selections = client.get(base).json()
    endpoint = "/api/v1/profile-content/" + mapping["link_id"]
    for number in (2, 4):
        selection = next(s for s in selections if s["set_id"] == f"demo-sample-{number}")
        assert client.post(base + "/" + selection["id"] + "/deliveries", headers=ORIGIN,
                           json={"link_id": mapping["link_id"]}).status_code == 201
        ack = {"local_profile_id": "sample-profile", "set_id": selection["set_id"], "version": 1}
        for stage in ("device_seen", "downloading", "downloaded", "installed"):
            assert client.post(endpoint + "/status", headers=auth_headers,
                               json={**ack, "status": stage}).status_code == 200
    content = json.loads(Path("content/sample_set_4.json").read_text(encoding="utf-8"))
    content["set"]["version"] = 2
    with client.app.state.session_factory() as session:
        pack = save_pack(session, client.app.state.storage, content, client.app.state.clock(),
                         existing=session.get(QuestionSet, "demo-sample-4"))
        session.add(StudentLibraryPublication(pack_id=pack.id, enabled=True,
                                             updated_at=client.app.state.clock()))
        session.commit()
    updated = next(s for s in client.get(base).json() if s["set_id"] == "demo-sample-4")
    assert updated["pack"]["version"] == 2
    assert updated["deliveries"][0]["update_available"]
    assert updated["deliveries"][0]["status"] == "queued"
    with client.app.state.session_factory() as session:
        seed(session, client.app.state.storage, remove=True)
    assert client.get(BASE + "/library").json()["items"] == []
    # Removal preserves all original profile selections and immutable content versions.
    assert len(client.get(base).json()) == 4
