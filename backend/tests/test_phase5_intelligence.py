"""Phase 5 uses disposable SQLite and synthetic evidence, never application credentials."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from backend.app.api.routes.practice import knowledge
from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import (
    AdminUser,
    Attempt,
    AttemptResponse,
    Base,
    ContentVersion,
    LibrarySelection,
    QuestionConceptMapping,
    QuestionMetadata,
    QuestionSet,
    StudentAccount,
    StudentLibraryPublication,
    StudyProfile,
)
from backend.app.services import concepts
from backend.app.services.concept_analytics import comparison, concept_projection
from backend.app.services.exam_strategy import break_even, simulate
from backend.app.services.knowledge import recent_evidence, trend_points
from backend.app.services.recovery import (
    Concept,
    RecoveryPolicy,
    Signals,
    apply_attempt,
    find_candidates,
    recovery_analytics_view,
)
from backend.app.services.storage import LocalStorageBackend
from backend.tests.test_knowledge_intelligence import row
from shared.reliability import summarize

NOW = datetime(2026, 11, 22, 12, tzinfo=UTC)


@pytest.fixture
def c(tmp_path):
    engine = create_engine("sqlite://")
    @event.listens_for(engine, "connect")
    def foreign_keys(dbapi, _):
        dbapi.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        a, stranger = [StudentAccount(id=uuid4(), email=f"{name}@test.example", display_name=name,
                                    created_at=NOW, updated_at=NOW) for name in ("owner", "stranger")]
        session.add_all([a, stranger])
        session.flush()
        p, other = [StudyProfile(id=uuid4(), account_id=a.id, name=name, exam_context="Test curriculum",
                                created_at=NOW, updated_at=NOW) for name in ("active", "other")]
        admin = AdminUser(email="admin@test.example", password_hash="unused", role="admin", active=True)
        session.add_all([p, other, admin])
        session.flush()
        data = json.loads(Path("content/sample_biology.json").read_bytes())
        pack = save_pack(session, LocalStorageBackend(tmp_path), data, NOW)
        session.add(StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=NOW))
        session.flush()
        version = session.scalar(select(ContentVersion).where(ContentVersion.pack_id == pack.id))
        yield SimpleNamespace(session=session, engine=engine, a=a, p=p, other=other,
                              stranger=stranger, admin=admin, pack=pack, data=data, version=version)
    engine.dispose()


def canonical(c, name="cells", namespace="pilot-test", parent_id=None):
    identity = uuid4()
    concepts.save_concept(c.session, identity, dict(namespace=namespace, slug=name, subject="Biology",
        chapter="Cells", name=name.title(), description=None, parent_id=parent_id, status="active",
        provenance="Synthetic test curator decision", expected_revision=0), c.admin, NOW)
    return identity


def mapping(c, identity, question=None, revision=0, status="approved"):
    return concepts.save_mapping(c.session, c.version.id, question or c.data["questions"][0]["id"],
        identity, revision, status, "Test curator reviewed exact question bytes", c.admin, NOW)


def attempt(c, index=0, *, profile=None, source="device", question=0, outcome="wrong", confidence="sure"):
    profile = profile or c.p
    when = NOW - timedelta(days=8 - index)
    value = Attempt(device_attempt_id=uuid4(), profile_id=str(profile.id), study_profile_id=profile.id,
        source=source, ownership_state="owned", payload_version=1, question_set_id=c.pack.set_id,
        question_set_version=c.pack.version, marking_correct=4, marking_wrong=-1, marking_skip=0,
        started_at=when, completed_at=when, duration_ms=0, score=0, payload_hash="a" * 64, created_at=when)
    value.responses = [AttemptResponse(device_response_id=uuid4().hex,
        question_id=c.data["questions"][question]["id"], selected_key=None if outcome == "skipped" else "B",
        confidence=None if outcome == "skipped" else confidence,
        is_correct={"correct": True, "wrong": False}.get(outcome), response_time_ms=0, marked_review=False)]
    c.session.add(value)
    c.session.flush()
    return value


def projection(c, **filters):
    return concept_projection(c.session, c.a, c.p.id, 20, 0, 12, NOW, **filters)


def test_canonical_identity_alias_ambiguity_and_curriculum_isolation(c):
    one, two, other = canonical(c), canonical(c, "membranes"), canonical(c, namespace="other-curriculum")
    for identity in (one, two, other):
        concepts.add_alias(c.session, identity, " CELL structure ", "Reviewed test alias", c.admin)
    assert concepts.resolve_alias(c.session, "pilot-test", "Biology", "Cells", "cell STRUCTURE")["status"] == "ambiguous"
    resolved = concepts.resolve_alias(c.session, "other-curriculum", "Biology", "Cells", "cell structure")
    assert resolved["status"] == "resolved" and resolved["concepts"][0]["id"] == other
    assert concepts.resolve_alias(c.session, "JEE", "Biology", "Cells", "cell structure")["status"] == "unmapped"
    assert c.version.data == bytes(c.version.data)


def test_hierarchy_and_prerequisite_cycles_self_and_cross_curriculum(c):
    one, two, three = [canonical(c, name) for name in ("one", "two", "three")]
    def save(a, b):
        return concepts.save_prerequisite(c.session, a, b, 0, True, "Reviewed test dependency", c.admin, NOW)
    save(one, two)
    save(two, three)
    for a, b in ((three, one), (one, one), (one, canonical(c, namespace="other"))):
        with pytest.raises(HTTPException) as error:
            save(a, b)
        assert error.value.status_code == 422
    with pytest.raises(HTTPException) as conflict:
        save(one, two)
    assert conflict.value.status_code == 409
    data = concepts.concept_view(concepts.require_concept(c.session, one))
    data.pop("id")
    data["expected_revision"] = data.pop("revision")
    data["parent_id"] = one
    with pytest.raises(HTTPException):
        concepts.save_concept(c.session, one, data, c.admin, NOW)


def test_question_exact_version_multiple_mappings_and_revisions(c):
    original = c.version.data
    one, two = canonical(c), canonical(c, "second")
    mapping(c, one)
    mapping(c, two)
    key = c.version.id, c.data["questions"][0]["id"]
    assert len(concepts.mapped_questions(c.session, [c.version.id])[key]) == 2
    mapping(c, one, revision=1, status="rejected")
    assert [item["id"] for item in concepts.mapped_questions(c.session, [c.version.id])[key]] == [two]
    assert c.session.scalar(select(func.count()).select_from(QuestionConceptMapping)) == 3
    with pytest.raises(HTTPException) as conflict:
        mapping(c, one)
    assert conflict.value.status_code == 409
    with pytest.raises(HTTPException) as bad:
        mapping(c, one, question="not-in-this-version")
    assert bad.value.status_code == 422
    assert c.version.data == original
    assert concepts.mapped_questions(c.session, [c.version.id + 1]) == {}


def test_pending_mappings_do_not_contribute_and_unmapped_legacy_is_usable(c):
    identity = canonical(c)
    mapping(c, identity, status="pending")
    attempt(c)
    output = projection(c)
    assert output["mapped_responses"] == 0 and output["overall"]["graded"] == 1
    assert not output["items"]
    assert recent_evidence(c.session, c.a, c.p.id, 20)[0][0]["topic"] == "Cell Theory"


def test_index_rebuild_reconciles_metadata_preserves_mapping_and_bytes(c):
    identity = canonical(c)
    mapping(c, identity)
    original = c.version.data
    index = c.session.get(QuestionMetadata, (c.version.id, c.data["questions"][0]["id"]))
    index.source_sha256 = "f" * 64
    c.session.flush()
    assert concepts.mapped_questions(c.session, [c.version.id]) == {}
    rebuilt = concepts.rebuild_version(c.session, c.version.id, NOW)
    assert rebuilt["questions"] == len(c.data["questions"])
    assert concepts.mapped_questions(c.session, [c.version.id])
    assert c.version.data == original
    assert c.session.scalar(select(func.count()).select_from(QuestionConceptMapping)) == 1


def test_legacy_topic_catalog_uses_valid_index_without_deserializing_packs(c):
    from backend.app.services.knowledge import selected_topics
    c.session.add(LibrarySelection(id=uuid4(), student_account_id=c.a.id, study_profile_id=c.p.id,
        set_id=c.pack.set_id, status="active", created_at=NOW, updated_at=NOW))
    c.session.flush()
    before = list(selected_topics(c.session, c.a, c.p.id))
    concepts.rebuild_version(c.session, c.version.id, NOW)
    statements = []
    def record(_conn, _cursor, sql, *_args):
        statements.append(sql)
    event.listen(c.engine, "before_cursor_execute", record)
    try:
        after = list(selected_topics(c.session, c.a, c.p.id))
    finally:
        event.remove(c.engine, "before_cursor_execute", record)
    assert sorted(after, key=lambda item: item["topic"]) == sorted(before, key=lambda item: item["topic"])
    assert not any("content_versions.data" in sql.lower() for sql in statements)


@pytest.mark.parametrize("volume", [0, 5, 100, 500])
def test_indexed_pi_projection_avoids_content_blob_reads(c, volume):
    identity = canonical(c)
    mapping(c, identity)
    for i in range(volume):
        attempt(c, i)
    c.session.commit()
    # Ownership dependencies have already resolved these identities in an API request.
    _ = c.a.id, c.p.id
    statements = []
    def record(_conn, _cursor, sql, *_args):
        statements.append(sql)
    event.listen(c.engine, "before_cursor_execute", record)
    started = perf_counter()
    try:
        result = projection(c)
    finally:
        event.remove(c.engine, "before_cursor_execute", record)
    assert result["overall"]["graded"] == min(volume, 20)
    assert result["mapped_responses"] == min(volume, 20)
    assert not any("content_versions.data" in sql.lower() for sql in statements)
    assert len(statements) <= 8
    print(json.dumps({"synthetic_attempts": volume, "responses_read": result["overall"]["graded"],
                      "sql_statements": len(statements), "elapsed_ms": round((perf_counter() - started) * 1000, 2)}))


def test_profile_owned_evidence_context_and_no_sync_double_count(c):
    identity = canonical(c)
    mapping(c, identity)
    mine = attempt(c)
    attempt(c, 1, profile=c.other, source="web")
    assert projection(c)["overall"]["graded"] == 1
    rows, history = recent_evidence(c.session, c.a, c.p.id, 20)
    assert rows[0]["response_id"] == mine.responses[0].device_response_id
    assert rows[0]["content_version_id"] == c.version.id
    assert rows[0]["selected_key"] == "B" and rows[0]["context"] == "personal"
    assert history[0]["attempt_id"] == str(mine.device_attempt_id)
    assert summarize(rows + rows)["overall"]["graded"] == 1
    with pytest.raises(HTTPException) as error:
        knowledge(c.p.id, c.session, c.stranger, window=20, offset=0, limit=12, view="concepts")
    assert error.value.status_code == 404
    mine.ownership_state, mine.study_profile_id = "legacy_unclaimed", None
    c.session.flush()
    assert projection(c)["overall"]["graded"] == 0


def test_prerequisite_suggestion_requires_repeated_distinct_errors(c):
    basic, advanced = canonical(c), canonical(c, "advanced")
    concepts.save_prerequisite(c.session, basic, advanced, 0, True, "Reviewed test prerequisite", c.admin, NOW)
    for question in c.data["questions"][:3]:
        mapping(c, advanced, question=question["id"])
    attempt(c, question=0)
    assert projection(c)["items"][0]["prerequisites"] == []
    attempt(c, 1, question=1)
    attempt(c, 2, question=2)
    item = projection(c)["items"][0]
    assert item["gap"] == "repeated" and item["prerequisites"][0]["id"] == basic
    assert len(item["evidence"]) == 3


def test_filters_and_concept_trend_do_not_double_count_multi_concept_questions(c):
    one, two = canonical(c), canonical(c, namespace="second")
    mapping(c, one)
    mapping(c, two)
    attempt(c)
    assert projection(c)["mapped_responses"] == 1
    assert len(projection(c)["items"]) == 2
    assert len(projection(c, namespace="pilot-test")["items"]) == 1
    assert not projection(c, subject="Mathematics")["items"]
    rows, _ = recent_evidence(c.session, c.a, c.p.id, 20)
    assert sum(p["graded"] for p in trend_points([rows], "all", concept_id=one)["points"]) == 1
    assert not trend_points([rows], "all", concept_id=uuid4())["points"]


@pytest.mark.parametrize("outcome,confidence", [("skipped", None), ("ungraded", None), ("correct", None), ("correct", "unrated")])
def test_missing_unrated_skipped_ungraded_have_separate_denominators(c, outcome, confidence):
    attempt(c, outcome=outcome, confidence=confidence)
    overall = projection(c)["overall"]
    assert overall["graded"] == int(outcome == "correct")
    assert overall["skipped"] == int(outcome == "skipped")
    assert overall["ungraded"] == int(outcome == "ungraded")
    assert overall["missing_confidence"] == int(outcome == "correct" and confidence is None)
    assert overall["explicit_unrated"] == int(outcome == "correct" and confidence == "unrated")


def test_comparison_requires_comparable_distinct_samples_and_no_stale_claims():
    observations = [row(i // 3 + 1, i, "sure", "wrong" if i < 6 else "correct") for i in range(12)]
    now = datetime.fromisoformat(observations[-1]["completed_at"])
    assert comparison(observations, now)["status"] == "Improving"
    assert comparison(observations[:3], now)["status"] == "Limited Evidence"
    assert comparison(observations, now + timedelta(days=31))["status"] == "No Recent Practice"
    observations[-1]["difficulty"] = 3
    assert comparison(observations, now)["status"] == "Limited Evidence"


def test_recovery_candidates_require_active_authorized_selection_and_freshness(c):
    key = "test"
    concept = Concept("Biology", c.pack.chapter, "Cell Theory", 1, uuid4(), NOW, NOW,
                      "missed_topic", Signals())
    find_candidates(c.session, {key: concept}, set(), c.a, c.p)
    assert concept.candidate is None
    from backend.app.services.recovery import concept_key, question_keys
    key = concept_key(c.data["set"], c.data["questions"][0])
    c.session.add(LibrarySelection(id=uuid4(), student_account_id=c.a.id, study_profile_id=c.p.id,
        set_id=c.pack.set_id, status="active", created_at=NOW, updated_at=NOW))
    c.session.flush()
    find_candidates(c.session, {key: concept}, set(), c.a, c.p)
    assert concept.candidate == (c.pack.id, c.data["questions"][0]["id"])
    concept.candidate, concept.candidate_count = None, 0
    find_candidates(c.session, {key: concept}, set(question_keys(c.data["set"], c.data["questions"][0])), c.a, c.p)
    assert concept.candidate is None


def test_skipped_retention_check_does_not_record_failed_recall(c):
    from backend.app.services.recovery import concept_key
    key = concept_key(c.data["set"], c.data["questions"][0])
    concept = Concept("Biology", c.pack.chapter, "Cell Theory", 1, uuid4(), NOW, NOW,
                      "missed_topic", Signals())
    concept.verified_attempt_id = uuid4()
    concept.retention.begin(concept.verified_attempt_id, NOW - timedelta(days=3))
    value = attempt(c, outcome="skipped", source="web")
    value.started_at = value.completed_at = NOW
    snapshot = {**c.data, "recovery_stage": concept.stage(key), "recovery_concept": key}
    apply_attempt({key: concept}, defaultdict_signals(), value, snapshot,
                  {c.data["questions"][0]["id"]}, NOW, RecoveryPolicy())
    assert concept.retention.day == 3 and concept.retention.history == []


def defaultdict_signals():
    from collections import defaultdict
    return defaultdict(Signals)


@pytest.mark.parametrize("marks,rule,threshold", [
    ({"correct": 4, "wrong": -1, "skip": 0}, "threshold", .2),
    ({"correct": 0, "wrong": 4, "skip": 1}, "below_threshold", .75),
    ({"correct": 2, "wrong": 2, "skip": 3}, "always_skip", None),
    ({"correct": 2, "wrong": 2, "skip": 2}, "tie", None),
    ({"correct": -2, "wrong": -1, "skip": 0}, "always_skip", None),
])
def test_configurable_marks_cover_signed_and_skip_rewards(marks, rule, threshold):
    output = break_even(marks)
    assert output["rule"] == rule and output["threshold"] == threshold


def test_strategy_excludes_unknown_answers_and_target_leakage_and_marks_time_limits():
    marks = {"correct": 4, "wrong": -1, "skip": 1}
    observations = [row(1, i, "sure", "correct") for i in range(6)]
    observations += [row(2, 0, "sure", "wrong", time=None), row(2, 1, None, "skipped")]
    attempts = [{"attempt_id": str(i), "completed_at": row(i, 0, "sure", "correct")["completed_at"],
                 "marking": marks} for i in (2, 1)]
    result = simulate(observations + observations, attempts[0], attempts, budget_ms=1000)
    assert result["modelled_questions"] == 1 and result["recorded_questions"] == 2
    assert result["calibration"]["sure"]["observations"] == 6
    assert result["evidence_coverage"] == .5
    assert next(item for item in result["comparisons"] if item["strategy"] == "revisit")["attempted"] == 0
    assert result["excluded"]["skipped"] == 1 and result["assumptions"]


def test_archived_profile_preserves_evidence_and_disables_new_checks(c):
    attempt(c)
    c.p.status = "archived"
    c.session.flush()
    assert projection(c)["overall"]["graded"] == 1
    checks = recovery_analytics_view(c.session, c.a, c.p, NOW)
    assert checks["recovery"] and not any(item["can_start"] for item in checks["recovery"])


def test_curation_api_is_admin_only_and_incremental_index_is_bounded(c):
    from backend.app.api.routes import concepts as api
    from backend.app.services.auth import administrator

    assert administrator(c.admin) == c.admin
    with pytest.raises(HTTPException) as error:
        administrator(SimpleNamespace(role="teacher"))
    assert error.value.status_code == 403
    assert all(any(dependency.dependency is administrator for dependency in route.dependencies)
               or any(dep.call is administrator for dep in route.dependant.dependencies)
               for route in api.router.routes)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda: NOW)))
    indexed = api.rebuild(api.IndexInput(after_id=0, limit=1), request, c.session, c.admin)
    assert len(indexed["items"]) == 1 and indexed["next_after_id"] is None
    assert api.rebuild(api.IndexInput(after_id=c.version.id), request, c.session, c.admin)["items"] == []
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        api.IndexInput(limit=11)
    with pytest.raises(ValidationError):
        api.IndexInput(version_ids=list(range(11)))


def test_curators_cannot_inspect_or_map_private_uploaded_question_versions(c):
    c.session.get(QuestionSet, c.pack.set_id).owner_account_id = c.a.id
    c.session.flush()
    with pytest.raises(HTTPException) as error:
        concepts.rebuild_version(c.session, c.version.id, NOW)
    assert error.value.status_code == 404
    # Valid assessed private questions still contribute to the owner's existing analytics.
    attempt(c)
    assert projection(c)["overall"]["graded"] == 1
    assert projection(c)["mapped_responses"] == 0
