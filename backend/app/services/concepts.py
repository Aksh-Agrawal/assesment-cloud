"""Reviewed taxonomy and exact-version projections. Never infer a concept from a title."""

import hashlib
import json
from collections import defaultdict
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import aliased

from backend.app.db.models import (
    ConceptAlias,
    ConceptPrerequisite,
    ContentVersion,
    KnowledgeConcept,
    QuestionConceptMapping,
    QuestionMetadata,
    QuestionPack,
    QuestionSet,
)
from backend.app.services.practice import question_metadata
from shared.reliability import normalized

CALCULATION_VERSION = 1


def require_concept(session, identity):
    concept = session.get(KnowledgeConcept, identity)
    if concept is None:
        raise HTTPException(404, "Concept not found")
    return concept


def concept_view(concept):
    return {key: getattr(concept, key) for key in (
        "id", "namespace", "slug", "subject", "chapter", "name", "description",
        "parent_id", "status", "provenance", "revision",
    )}


def lock_taxonomy(session):
    # Serialize reviewed graph changes even when the graph is initially empty.
    # Transaction scoped; the existing backend role may acquire advisory locks.
    if session.bind.dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(518052026)))


def save_concept(session, identity, data, reviewer, now):
    lock_taxonomy(session)
    row = session.get(KnowledgeConcept, identity)
    expected = data.pop("expected_revision")
    if expected != (row.revision if row else 0):
        raise HTTPException(409, "The concept changed. Reload before saving.")
    parent_id = data.get("parent_id")
    visited = {identity}
    while parent_id:
        if parent_id in visited:
            raise HTTPException(422, "A concept hierarchy cannot contain a cycle")
        visited.add(parent_id)
        parent = require_concept(session, parent_id)
        if parent.namespace != data["namespace"]:
            raise HTTPException(422, "Parent concepts must use the same curriculum")
        parent_id = parent.parent_id
    if row and (row.namespace != data["namespace"] or row.slug != data["slug"]):
        raise HTTPException(422, "Canonical namespace and slug are stable; deprecate instead")
    duplicate = session.scalar(select(KnowledgeConcept.id).where(
        KnowledgeConcept.namespace == data["namespace"], KnowledgeConcept.slug == data["slug"],
        KnowledgeConcept.id != identity,
    ))
    if duplicate:
        raise HTTPException(409, "This curriculum slug already exists")
    if row is None:
        row = KnowledgeConcept(id=identity)
        session.add(row)
    for key, value in data.items():
        setattr(row, key, value)
    row.revision, row.reviewed_by, row.updated_at = expected + 1, reviewer.id, now
    session.flush()
    return concept_view(row)


def resolve_alias(session, namespace, subject, chapter, label):
    # Multiple academically reviewed candidates are deliberately ambiguous.
    rows = session.scalars(select(KnowledgeConcept).join(ConceptAlias).where(
        KnowledgeConcept.namespace == namespace,
        KnowledgeConcept.subject == subject, KnowledgeConcept.chapter == chapter,
        KnowledgeConcept.status == "active", ConceptAlias.label_key == normalized(label),
    ).order_by(KnowledgeConcept.id)).all()
    return {"status": "resolved" if len(rows) == 1 else "ambiguous" if rows else "unmapped",
            "concepts": [concept_view(row) for row in rows]}


def add_alias(session, concept_id, label, provenance, reviewer):
    require_concept(session, concept_id)
    key = normalized(label)
    row = session.scalar(select(ConceptAlias).where(
        ConceptAlias.concept_id == concept_id, ConceptAlias.label_key == key))
    if row is None:
        row = ConceptAlias(id=uuid4(), concept_id=concept_id, label=label, label_key=key,
                           provenance=provenance, revision=1, reviewed_by=reviewer.id)
        session.add(row)
    session.flush()
    return {"id": row.id, "concept_id": concept_id, "label": row.label, "revision": row.revision}


def save_prerequisite(session, prerequisite_id, concept_id, expected_revision, active,
                      provenance, reviewer, now):
    lock_taxonomy(session)
    prerequisite, concept = [require_concept(session, key) for key in (prerequisite_id, concept_id)]
    if prerequisite_id == concept_id or prerequisite.namespace != concept.namespace:
        raise HTTPException(422, "Prerequisites must be different concepts in the same curriculum")
    row = session.get(ConceptPrerequisite, (prerequisite_id, concept_id))
    if expected_revision != (row.revision if row else 0):
        raise HTTPException(409, "The relationship changed. Reload before saving.")
    if active:
        if prerequisite.status != "active" or concept.status != "active":
            raise HTTPException(422, "Deprecated concepts cannot receive active prerequisites")
        adjacency = defaultdict(list)
        for source, target in session.execute(select(
            ConceptPrerequisite.prerequisite_id, ConceptPrerequisite.concept_id,
        ).where(ConceptPrerequisite.active.is_(True))):
            adjacency[source].append(target)
        pending, visited = [concept_id], set()
        while pending:
            current = pending.pop()
            if current == prerequisite_id:
                raise HTTPException(422, "This prerequisite would create a cycle")
            if current not in visited:
                visited.add(current)
                pending.extend(adjacency[current])
    if row is None:
        row = ConceptPrerequisite(prerequisite_id=prerequisite_id, concept_id=concept_id)
        session.add(row)
    row.active, row.provenance = active, provenance
    row.revision, row.reviewed_by, row.updated_at = expected_revision + 1, reviewer.id, now
    session.flush()
    return {"prerequisite_id": prerequisite_id, "concept_id": concept_id,
            "active": row.active, "revision": row.revision, "provenance": row.provenance}


def published_version(session, version_id, *, account_id=None):
    query = select(ContentVersion, QuestionPack).join(
        QuestionPack, QuestionPack.id == ContentVersion.pack_id,
    ).join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id).where(
        ContentVersion.id == version_id, ContentVersion.state == "PUBLISHED",
        ContentVersion.set_id == QuestionPack.set_id, ContentVersion.version == QuestionPack.version,
    )
    # Administrative curators cannot inspect students' private content.
    query = query.where(QuestionSet.owner_account_id.is_(None) if account_id is None else
                        (QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account_id)))
    found = session.execute(query).one_or_none()
    if found is None:
        raise HTTPException(404, "Published content version not found")
    return found


def rebuild_version(session, version_id, now, *, account_id=None):
    lock_taxonomy(session)
    version, pack = published_version(session, version_id, account_id=account_id)
    # Source bytes are authoritative. A projection must never bless corrupt bytes.
    if hashlib.sha256(version.data).hexdigest() != pack.sha256:
        raise HTTPException(409, "Published content integrity check failed")
    snapshot = json.loads(version.data)
    metadata = snapshot["set"]
    questions = snapshot["questions"]
    if (metadata["id"] != version.set_id or metadata["version"] != version.version
            or len(questions) != pack.question_count
            or len({q["id"] for q in questions}) != len(questions)):
        raise HTTPException(409, "Published content identity check failed")
    existing = {row.question_id: row for row in session.scalars(select(QuestionMetadata).where(
        QuestionMetadata.content_version_id == version_id))}
    if existing.keys() - {q["id"] for q in questions}:
        raise HTTPException(409, "Unexpected projection references require reconciliation")
    for question in questions:
        item = existing.get(question["id"])
        if item is None:
            item = QuestionMetadata(content_version_id=version_id, question_id=question["id"])
            session.add(item)
        for key, value in question_metadata(question).items():
            setattr(item, key, value)
        item.source_sha256, item.calculation_version = pack.sha256, CALCULATION_VERSION
        item.refreshed_at = now
    session.flush()
    return {"content_version_id": version_id, "questions": len(questions),
            "source_sha256": pack.sha256, "calculation_version": CALCULATION_VERSION,
            "refreshed_at": now}


def save_mapping(session, version_id, question_id, concept_id, expected_revision,
                 status, provenance, reviewer, now):
    # Always validate against immutable bytes, even if an index row already exists.
    version, _ = published_version(session, version_id)
    concept = require_concept(session, concept_id)
    if status == "approved" and concept.status != "active":
        raise HTTPException(422, "A deprecated concept cannot receive an approved mapping")
    if question_id not in {q["id"] for q in json.loads(version.data)["questions"]}:
        raise HTTPException(422, "Question does not exist in this exact content version")
    lock_taxonomy(session)
    previous = session.scalar(select(func.max(QuestionConceptMapping.revision)).where(
        QuestionConceptMapping.content_version_id == version_id,
        QuestionConceptMapping.question_id == question_id,
        QuestionConceptMapping.concept_id == concept_id,
    )) or 0
    if expected_revision != previous:
        raise HTTPException(409, "The mapping changed. Reload before reviewing.")
    rebuild_version(session, version_id, now)
    row = QuestionConceptMapping(
        content_version_id=version_id, question_id=question_id, concept_id=concept_id,
        revision=previous + 1, status=status, provenance=provenance,
        reviewed_by=reviewer.id, reviewed_at=now,
    )
    session.add(row)
    session.flush()
    return {"content_version_id": version_id, "question_id": question_id,
            "concept_id": concept_id, "revision": row.revision, "status": status}


def current_mappings():
    newer = aliased(QuestionConceptMapping)
    return select(QuestionConceptMapping).where(
        QuestionConceptMapping.status == "approved",
        ~select(newer.revision).where(
            newer.content_version_id == QuestionConceptMapping.content_version_id,
            newer.question_id == QuestionConceptMapping.question_id,
            newer.concept_id == QuestionConceptMapping.concept_id,
            newer.revision > QuestionConceptMapping.revision,
        ).exists(),
    )


def mapped_questions(session, version_ids):
    if not version_ids:
        return {}
    found = defaultdict(list)
    query = current_mappings().join(
        KnowledgeConcept, KnowledgeConcept.id == QuestionConceptMapping.concept_id,
    ).join(QuestionMetadata, and_(
        QuestionMetadata.content_version_id == QuestionConceptMapping.content_version_id,
        QuestionMetadata.question_id == QuestionConceptMapping.question_id,
    )).join(ContentVersion, ContentVersion.id == QuestionMetadata.content_version_id).join(
        QuestionPack, QuestionPack.id == ContentVersion.pack_id,
    ).where(
        QuestionConceptMapping.content_version_id.in_(version_ids), KnowledgeConcept.status == "active",
        ContentVersion.state == "PUBLISHED", ContentVersion.set_id == QuestionPack.set_id,
        ContentVersion.version == QuestionPack.version,
        QuestionMetadata.source_sha256 == QuestionPack.sha256,
        QuestionMetadata.calculation_version == CALCULATION_VERSION,
    ).add_columns(KnowledgeConcept)
    for mapping, concept in session.execute(query):
        found[mapping.content_version_id, mapping.question_id].append({
            **concept_view(concept), "mapping_revision": mapping.revision,
            "mapping_provenance": mapping.provenance,
        })
    return dict(found)
