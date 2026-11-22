"""Concept projections over the existing owned Attempt evidence, never a mastery model."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select

from backend.app.db.models import ConceptPrerequisite, KnowledgeConcept
from backend.app.services.knowledge import recent_evidence
from backend.app.services.practice import fingerprint
from shared.reliability import DEFAULT_POLICY, Breakdown, normalized, quadrant_for, unique_evidence

MINIMUM_COMPARISON = 6
CHANGE_THRESHOLD = 0.15


def comparison(rows, now):
    graded = sorted((row for row in unique_evidence(rows) if row["outcome"] in {"correct", "wrong"}),
                    key=lambda row: (row["completed_at"], row["attempt_id"], row["question_id"]))
    result = {"status": "Limited Evidence", "previous_graded": 0, "recent_graded": 0,
              "previous_accuracy": None, "recent_accuracy": None,
              "rule": "Two non-overlapping attempt groups; at least six graded answers and two attempts each, matching recorded difficulty/type distributions."}
    if not graded:
        return result
    last = datetime.fromisoformat(graded[-1]["completed_at"])
    if now - last > timedelta(days=30):
        return {**result, "status": "No Recent Practice"}
    attempts = list(dict.fromkeys(row["attempt_id"] for row in graded))
    midpoint = len(attempts) // 2
    previous_ids = set(attempts[:midpoint])
    previous = [row for row in graded if row["attempt_id"] in previous_ids]
    recent = [row for row in graded if row["attempt_id"] not in previous_ids]
    result.update(previous_graded=len(previous), recent_graded=len(recent))
    if min(len(previous), len(recent)) < MINIMUM_COMPARISON or min(midpoint, len(attempts) - midpoint) < 2:
        return result
    def strata(group):
        return Counter((row.get("difficulty"), row.get("question_type")) for row in group)
    if (any(row.get("difficulty") is None or row.get("question_type") is None for row in graded)
            or strata(previous) != strata(recent)):
        return result
    # Repeated recognition of the same question does not establish improvement.
    def ids(group):
        return {(row["set_id"], row["question_id"]) for row in group}
    if ids(previous) & ids(recent) or min(len(ids(previous)), len(ids(recent))) < MINIMUM_COMPARISON:
        return result
    earlier = sum(row["outcome"] == "correct" for row in previous) / len(previous)
    later = sum(row["outcome"] == "correct" for row in recent) / len(recent)
    status = "Improving" if later - earlier >= CHANGE_THRESHOLD else "Needs Attention" if earlier - later >= CHANGE_THRESHOLD else "Similar Results"
    return {**result, "status": status, "previous_accuracy": earlier, "recent_accuracy": later}


def concept_projection(session, account, profile_id, window, offset, limit, now, *,
                       namespace=None, subject=None, chapter=None, concept_id=None):
    rows, attempts = recent_evidence(session, account, profile_id, window)
    rows = list(unique_evidence(rows))
    overall = Breakdown()
    groups, identities = defaultdict(list), {}
    for row in rows:
        overall.add(row)
        for concept in row["concepts"]:
            key = str(concept["id"])
            groups[key].append(row)
            identities[key] = concept
    facets = sorted({(concept["namespace"], concept["subject"], concept["chapter"])
                     for concept in identities.values()})
    # A filter never changes the whole-profile denominator or mapping coverage.
    visible = []
    for key, concept in identities.items():
        if ((namespace is not None and namespace != concept["namespace"])
                or (subject is not None and normalized(subject) != normalized(concept["subject"]))
                or (chapter is not None and normalized(chapter) != normalized(concept["chapter"]))
                or (concept_id is not None and str(concept_id) != key)):
            continue
        observations = groups[key]
        counts = Breakdown()
        for observation in observations:
            counts.add(observation)
        stats = counts.view(DEFAULT_POLICY)
        evidence = sorted(observations, key=lambda row: quadrant_for(row) != "confident_wrong")[:8]
        visible.append({
            **concept, **stats, "comparison": comparison(observations, now),
            "attempt_count": len({row["attempt_id"] for row in observations}),
            "last_practiced_at": max(row["completed_at"] for row in observations),
            "evidence": [{name: row.get(name) for name in (
                "attempt_id", "question_id", "response_id", "completed_at", "source", "outcome",
                "confidence", "selected_key", "set_id", "version", "content_version_id", "context",
            )} for row in evidence],
            "related_topics": sorted({fingerprint([normalized(row.get(name) or "") for name in
                                                   ("subject", "chapter", "topic")]) for row in observations}),
            "prerequisites": [],
        })
    visible.sort(key=lambda item: (item["gap"] != "repeated", item["accuracy"] is None,
                                   item["accuracy"] or 0, item["namespace"], item["name"], str(item["id"])))
    current = visible[offset:offset + limit]
    if current:
        current_ids = [item["id"] for item in current]
        prerequisites = defaultdict(list)
        for relationship, prerequisite in session.execute(
            select(ConceptPrerequisite, KnowledgeConcept).join(
                KnowledgeConcept, KnowledgeConcept.id == ConceptPrerequisite.prerequisite_id,
            ).where(ConceptPrerequisite.concept_id.in_(current_ids),
                    ConceptPrerequisite.active.is_(True), KnowledgeConcept.status == "active")
        ):
            prerequisites[str(relationship.concept_id)].append({
                "id": prerequisite.id, "name": prerequisite.name,
                "provenance": relationship.provenance,
            })
        for item in current:
            # Only repeated student errors, not a single miss, justify this suggestion.
            if item["gap"] == "repeated":
                item["prerequisites"] = prerequisites[str(item["id"])]
    mapped = sum(bool(row["concepts"]) for row in rows)
    return {"schema_version": 1, "calculation_version": 1, "study_profile_id": str(profile_id),
            "window": window, "attempt_count": len(attempts), "overall": overall.view(DEFAULT_POLICY),
            "mapped_responses": mapped, "unmapped_responses": len(rows) - mapped,
            "mapping_coverage": mapped / len(rows) if rows else None,
            "facets": [{"namespace": ns, "subject": sub, "chapter": chap} for ns, sub, chap in facets],
            "items": current, "concept_count": len(visible),
            "next_offset": offset + limit if len(visible) > offset + limit else None}
