"""Project completed, profile-owned attempts into answer evidence for analytics."""

import json
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, tuple_

from backend.app.db.models import (
    Attempt,
    ContentVersion,
    LibrarySelection,
    PracticeSession,
    QuestionMetadata,
    QuestionPack,
    QuestionSet,
)
from backend.app.services.concepts import CALCULATION_VERSION, mapped_questions
from backend.app.services.jee_learning import annotations, enrich_snapshot
from backend.app.services.jee_scope import EXCLUDED_QUESTION_IDS
from backend.app.services.library import latest_packs
from backend.app.services.pairing import _aware
from backend.app.services.practice import fingerprint, owned_attempt_query, question_metadata
from shared.reliability import (
    DEFAULT_POLICY,
    Breakdown,
    normalized,
    quadrant_for,
    ratio,
    summarize,
    topic_breakdowns,
    topic_identity,
    unique_evidence,
)

RECENT_WINDOWS = (5, 10, 20)


def outcome(selected, correct):
    if selected is None:
        return "skipped"
    if correct is True:
        return "correct"
    return "wrong" if correct is False else "ungraded"


def recent_evidence(session, account, profile_id, window):
    attempts = session.scalars(owned_attempt_query(account)
        .where(Attempt.study_profile_id == profile_id)
        .order_by(Attempt.completed_at.desc(), Attempt.device_attempt_id.desc()).limit(window)).all()
    return project_evidence(session, account, attempts)


def project_evidence(session, account, attempts):
    if not attempts:
        return [], []

    draft_snapshots = dict(session.execute(
        select(PracticeSession.completed_attempt_id, PracticeSession.content_snapshot)
        .where(PracticeSession.completed_attempt_id.in_([attempt.id for attempt in attempts]),
               PracticeSession.student_account_id == account.id)
    ).all())
    versions = {(attempt.question_set_id, attempt.question_set_version)
                for attempt in attempts if attempt.id not in draft_snapshots}
    version_snapshots, version_refs, indexed = {}, {}, {}
    identities = {(attempt.question_set_id, attempt.question_set_version) for attempt in attempts}
    for version_id, set_id, version, sha256, count, subject, chapter, title in session.execute(
        select(ContentVersion.id, ContentVersion.set_id, ContentVersion.version,
               QuestionPack.sha256, QuestionPack.question_count, QuestionPack.subject,
               QuestionPack.chapter, QuestionPack.title)
        .join(QuestionPack, QuestionPack.id == ContentVersion.pack_id)
        .join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id)
        .where(tuple_(ContentVersion.set_id, ContentVersion.version).in_(identities),
               ContentVersion.state == "PUBLISHED", ContentVersion.set_id == QuestionPack.set_id,
               ContentVersion.version == QuestionPack.version,
               QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id))
    ):
        version_refs[set_id, version] = (version_id, sha256, count, subject, chapter, title)
    projections = defaultdict(dict)
    if version_refs:
        for item in session.scalars(select(QuestionMetadata).where(
            QuestionMetadata.content_version_id.in_([ref[0] for ref in version_refs.values()]),
            QuestionMetadata.calculation_version == CALCULATION_VERSION,
        )):
            projections[item.content_version_id][item.question_id] = item
        for key, (version_id, digest, count, subject, chapter, title) in version_refs.items():
            items = projections[version_id]
            if len(items) == count and all(item.source_sha256 == digest for item in items.values()):
                indexed[key] = {"set": {"subject": subject, "chapter": chapter, "title": title},
                                "questions": [{"id": item.question_id, "topic": item.topic,
                                               "difficulty": item.difficulty,
                                               "indexed_type": item.question_type} for item in items.values()]}
        versions -= indexed.keys()
    mappings = mapped_questions(session, [ref[0] for ref in version_refs.values()])
    if versions:
        for set_id, version, data in session.execute(
            select(ContentVersion.set_id, ContentVersion.version, ContentVersion.data)
            .join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id)
            .where(tuple_(ContentVersion.set_id, ContentVersion.version).in_(versions),
                   ContentVersion.pack_id.is_not(None),
                   QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id))
        ):
            version_snapshots[(set_id, version)] = json.loads(data)

    rows, history = [], []
    for attempt in attempts:
        version_id = (attempt.question_set_id, attempt.question_set_version)
        snapshot = draft_snapshots.get(attempt.id) or indexed.get(version_id) or version_snapshots.get(version_id) or {}
        meta = snapshot.get("set", {})
        questions = {question["id"]: question for question in snapshot.get("questions", [])}
        identity = {
            "attempt_id": str(attempt.device_attempt_id),
            "completed_at": _aware(attempt.completed_at).astimezone(UTC).isoformat(),
            "source": attempt.source,
            "set_id": version_id[0],
            "version": version_id[1],
            "subject": meta.get("subject"),
            "chapter": meta.get("chapter"),
            "content_version_id": version_refs[version_id][0] if version_id in version_refs else None,
            "context": "institute" if attempt.institute_assignment_id else "personal",
        }
        marking = {"correct": attempt.marking_correct, "wrong": attempt.marking_wrong,
                   "skip": attempt.marking_skip}
        history.append({**identity, "title": meta.get("title") or "Assessment", "marking": marking})
        for answer in attempt.responses:
            # Score browser responses on submission and use the same persisted
            # verdict for Pi as History. No re-grading against newer versions.
            question = questions.get(answer.question_id)
            metadata = question_metadata(question)
            if question and "indexed_type" in question:
                metadata["question_type"] = question["indexed_type"]
            rows.append({
                **identity, **metadata,
                "question_id": answer.question_id,
                "response_id": answer.device_response_id,
                "outcome": outcome(answer.selected_key, answer.is_correct),
                "confidence": answer.confidence,
                "response_time_ms": answer.response_time_ms or None,
                "marked_review": answer.marked_review,
                "selected_key": answer.selected_key,
                "concepts": mappings.get((identity["content_version_id"], answer.question_id), []),
            })
    return rows, history


def knowledge_view(session, account, profile_id, window, offset, limit):
    rows, attempts = recent_evidence(session, account, profile_id, window)
    result = summarize(rows)
    topics = result["topics"]
    result["topics"] = topics[offset:offset + limit]
    return {**result, "study_profile_id": str(profile_id), "window": window,
            "attempt_count": len(attempts),
            "missing_metadata": sum(not row.get("topic") or not row.get("subject")
                                    or not row.get("chapter") for row in rows),
            "next_offset": offset + limit if len(topics) > offset + limit else None}


def selected_topics(session, account, profile_id, *, storage=None):
    selections = select(LibrarySelection.set_id).where(
        LibrarySelection.student_account_id == account.id,
        LibrarySelection.study_profile_id == profile_id,
        LibrarySelection.status == "active",
    )
    query = (
        latest_packs(account.id).with_only_columns(ContentVersion.id, QuestionPack.subject,
            QuestionPack.chapter, QuestionPack.sha256, QuestionPack.question_count)
        .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
        .where(QuestionPack.set_id.in_(selections)).order_by(QuestionPack.set_id)
    )
    mapping = annotations(storage) if storage is not None else {}
    catalog = query.subquery()
    indexed = set()
    for version_id, subject, chapter, topic, question_id, count, expected in session.execute(
        select(catalog.c.id, catalog.c.subject, catalog.c.chapter, QuestionMetadata.topic, QuestionMetadata.question_id,
               func.count().over(partition_by=catalog.c.id), catalog.c.question_count)
        .join(QuestionMetadata, QuestionMetadata.content_version_id == catalog.c.id)
        .where(QuestionMetadata.source_sha256 == catalog.c.sha256,
               QuestionMetadata.calculation_version == CALCULATION_VERSION).distinct()
    ):
        if count == expected:
            indexed.add(version_id)
            if question_id in EXCLUDED_QUESTION_IDS:
                continue
            if subject.casefold().startswith("jee main ") and question_id in mapping:
                topic = mapping[question_id].get("subtopic") or topic
            if topic:
                yield {"subject": subject, "chapter": chapter, "topic": topic}
    # Compatibility for unindexed legacy content. Reconciliation removes this
    # fallback without changing immutable bytes or inventing taxonomy labels.
    if session.scalar(select(catalog.c.id).where(catalog.c.id.not_in(indexed)).limit(1)) is None:
        return
    fallback = select(ContentVersion.data).where(
        ContentVersion.id.in_(select(catalog.c.id)), ContentVersion.id.not_in(indexed),
    ).execution_options(yield_per=32)
    for data in session.scalars(fallback):
        snapshot = enrich_snapshot(json.loads(data), mapping)
        metadata = snapshot["set"]
        for question in snapshot["questions"]:
            if question.get("topic") and question["id"] not in EXCLUDED_QUESTION_IDS:
                yield {"subject": metadata["subject"], "chapter": metadata["chapter"], "topic": question["topic"]}


def knowledge_map(session, account, profile_id, window, offset, limit, *,
                  subject=None, chapter=None, sort="weakest", quadrant=None, topic_id=None, storage=None):
    rows, attempts = recent_evidence(session, account, profile_id, window)
    rows = list(unique_evidence(rows))
    if topic_id:
        mistakes, others = [], []
        ids = {}
        total = 0
        for row in rows:
            key = topic_identity(row)
            if key not in ids:
                ids[key] = fingerprint(list(key))
            if ids[key] != topic_id:
                continue
            kind = quadrant_for(row)
            if quadrant and kind != quadrant:
                continue
            total += 1
            evidence = mistakes if kind == "confident_wrong" else others
            if len(evidence) >= DEFAULT_POLICY.evidence_limit:
                continue
            evidence.append({
                "attempt_id": row["attempt_id"], "question_id": row["question_id"],
                "completed_at": row["completed_at"], "source": row["source"],
                "confidence": row["confidence"], "outcome": row["outcome"], "quadrant": kind,
            })
        return {"evidence": (mistakes + others)[:DEFAULT_POLICY.evidence_limit], "total": total}

    overall = Breakdown()
    for row in rows:
        overall.add(row)
    topics = topic_breakdowns(rows, selected_topics(session, account, profile_id, storage=storage))
    facets = {}
    visible = []
    for (subject_key, chapter_key, topic_key), values in topics.items():
        if subject_key:
            label, chapters = facets.setdefault(subject_key, (values["subject"], {}))
            if chapter_key:
                chapters.setdefault(chapter_key, values["chapter"])
        if ((subject is not None and subject != subject_key)
                or (chapter is not None and chapter != chapter_key)
                or (quadrant and not values["quadrants"][quadrant])):
            continue
        visible.append({**values, "id": fingerprint([subject_key, chapter_key, topic_key]),
                        "subject_key": subject_key, "chapter_key": chapter_key})

    # Stable alphabetical ties, with missing evidence last for every ordering.
    visible.sort(key=lambda row: tuple(normalized(row[key] or "") for key in ("subject", "chapter", "topic")))
    if sort == "recent":
        visible.sort(key=lambda row: row["last_practiced_at"] or "", reverse=True)
    elif sort == "misconceptions":
        visible.sort(key=lambda row: (row["accuracy"] is None, -row["quadrants"]["confident_wrong"]))
    else:
        visible.sort(key=lambda row: (row["accuracy"] is None, row["accuracy"] or 0))
    return {
        "schema_version": 1, "study_profile_id": str(profile_id), "window": window,
        "overall": overall.view(DEFAULT_POLICY), "minimum_graded": DEFAULT_POLICY.minimum_graded,
        "attempt_count": len(attempts), "topic_count": len(visible),
        "topics": visible[offset:offset + limit],
        "subjects": [{"key": key, "label": label, "chapters": [
            {"key": chapter_key, "label": chapter_label}
            for chapter_key, chapter_label in sorted(chapters.items())
        ]} for key, (label, chapters) in sorted(facets.items())],
        "next_offset": offset + limit if len(visible) > offset + limit else None,
    }


def trend_points(batches, period, *, subject=None, chapter=None, topic_id=None, concept_id=None):
    """Aggregate real observed responses. Database batches contain distinct attempts."""
    buckets = defaultdict(Counter)
    for rows in batches:
        for row in unique_evidence(rows):
            if concept_id and str(concept_id) not in {str(item["id"]) for item in row.get("concepts", [])}:
                continue
            if row["outcome"] not in {"correct", "wrong"}:
                continue
            if subject is not None or chapter is not None or topic_id:
                key = topic_identity(row)
                if ((subject is not None and key[0] != subject)
                        or (chapter is not None and key[1] != chapter)
                        or (topic_id and fingerprint(list(key)) != topic_id)):
                    continue
            day = datetime.fromisoformat(row["completed_at"]).astimezone(UTC).date()
            bucket = buckets[day.replace(day=1) if period == "all" else day]
            bucket["graded"] += 1
            bucket["correct"] += row["outcome"] == "correct"
            bucket["sure"] += row["confidence"] == "sure"
            bucket["confident_wrong"] += quadrant_for(row) == "confident_wrong"

    unit = "month" if period == "all" else "day"
    if len(buckets) > 120:
        # Coarsen long histories without discarding or inventing observations.
        width = (max(buckets).year - min(buckets).year) // 119 + 1
        grouped = defaultdict(Counter)
        for day, counts in buckets.items():
            grouped[date((day.year - 1) // width * width + 1, 1, 1)].update(counts)
        buckets = grouped
        unit = "year" if width == 1 else "multi_year"
    else:
        width = 1
    return {
        "unit": unit, "years_per_point": width, "timezone": "UTC",
        "points": [{
            "date": day.isoformat(), "graded": count["graded"], "sure": count["sure"],
            "accuracy": ratio(count["correct"], count["graded"]),
            "high_confidence_error_rate": ratio(count["confident_wrong"], count["sure"]),
        } for day, count in sorted(buckets.items())],
    }


def knowledge_trend(session, account, profile_id, period, now, **filters):
    query = owned_attempt_query(account).where(Attempt.study_profile_id == profile_id)
    if period != "all":
        today = _aware(now).astimezone(UTC).date()
        first = today - timedelta(days=int(period) - 1)
        query = query.where(
            Attempt.completed_at >= datetime.combine(first, time.min, UTC),
            Attempt.completed_at < datetime.combine(today + timedelta(days=1), time.min, UTC),
        )
    batches = session.scalars(query.order_by(Attempt.id).execution_options(yield_per=32)).partitions()
    if any(value is not None for value in filters.values()):
        rows = (project_evidence(session, account, batch)[0] for batch in batches)
    else:
        rows = map(trend_responses, batches)
    return trend_points(rows, period, **filters)


def trend_responses(attempts):
    # Whole-profile trends need no pinned content, only stored answer outcomes.
    for attempt in attempts:
        completed = _aware(attempt.completed_at).astimezone(UTC).isoformat()
        attempt_id = str(attempt.device_attempt_id)
        for answer in attempt.responses:
            yield {"completed_at": completed, "attempt_id": attempt_id, "question_id": answer.question_id,
                   "outcome": outcome(answer.selected_key, answer.is_correct), "confidence": answer.confidence}
