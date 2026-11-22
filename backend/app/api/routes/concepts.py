"""Administrator-reviewed taxonomy; students use the existing knowledge route."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.dependencies import database_session
from backend.app.db.models import (
    AdminUser,
    ConceptPrerequisite,
    ContentVersion,
    KnowledgeConcept,
    QuestionConceptMapping,
    QuestionSet,
)
from backend.app.services import concepts
from backend.app.services.auth import administrator

router = APIRouter(prefix="/api/v1/admin/knowledge", tags=["knowledge-curation"])
DB = Annotated[Session, Depends(database_session)]
Admin = Annotated[AdminUser, Depends(administrator)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConceptInput(Input):
    namespace: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=160)
    subject: str = Field(min_length=1, max_length=100)
    chapter: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    parent_id: UUID | None = None
    status: Literal["active", "deprecated"] = "active"
    provenance: str = Field(min_length=3, max_length=1000)
    expected_revision: int = Field(ge=0)


class AliasInput(Input):
    label: str = Field(min_length=1, max_length=200)
    provenance: str = Field(min_length=3, max_length=1000)


class MappingInput(Input):
    question_id: str = Field(min_length=1, max_length=255)
    concept_id: UUID
    expected_revision: int = Field(ge=0)
    status: Literal["approved", "pending", "rejected"]
    provenance: str = Field(min_length=3, max_length=1000)


class PrerequisiteInput(Input):
    prerequisite_id: UUID
    concept_id: UUID
    expected_revision: int = Field(ge=0)
    active: bool = True
    provenance: str = Field(min_length=3, max_length=1000)


class IndexInput(Input):
    version_ids: list[int] = Field(default_factory=list, max_length=10)
    after_id: int = Field(default=0, ge=0)
    limit: int = Field(default=5, ge=1, le=10)


def page(rows, fields, offset, limit):
    return {"items": [{key: getattr(row, key) for key in fields} for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/concepts")
def catalog(session: DB, admin: Admin, namespace: str | None = Query(default=None, max_length=100),
            offset: int = Query(default=0, ge=0), limit: int = Query(default=24, ge=1, le=100)):
    query = select(KnowledgeConcept)
    if namespace is not None:
        query = query.where(KnowledgeConcept.namespace == namespace)
    rows = session.scalars(query.order_by(KnowledgeConcept.namespace, KnowledgeConcept.slug)
                           .offset(offset).limit(limit + 1)).all()
    return {"items": [concepts.concept_view(row) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


@router.put("/concepts/{concept_id}")
def put_concept(concept_id: UUID, body: ConceptInput, request: Request, session: DB, admin: Admin):
    result = concepts.save_concept(session, concept_id, body.model_dump(), admin, request.app.state.clock())
    session.commit()
    return result


@router.post("/concepts/{concept_id}/aliases")
def alias(concept_id: UUID, body: AliasInput, session: DB, admin: Admin):
    result = concepts.add_alias(session, concept_id, body.label, body.provenance, admin)
    session.commit()
    return result


@router.get("/resolve")
def resolve(session: DB, admin: Admin, namespace: str = Query(max_length=100),
            subject: str = Query(max_length=100), chapter: str = Query(max_length=200),
            label: str = Query(max_length=200)):
    return concepts.resolve_alias(session, namespace, subject, chapter, label)


@router.post("/index")
def rebuild(body: IndexInput, request: Request, session: DB, admin: Admin):
    ids = sorted(set(body.version_ids))
    more = False
    if not ids:
        found = session.scalars(select(ContentVersion.id).join(
            QuestionSet, QuestionSet.set_id == ContentVersion.set_id,
        ).where(ContentVersion.id > body.after_id, ContentVersion.state == "PUBLISHED",
                ContentVersion.pack_id.is_not(None), QuestionSet.owner_account_id.is_(None))
            .order_by(ContentVersion.id).limit(body.limit + 1)).all()
        more, ids = len(found) > body.limit, found[:body.limit]
    result = [concepts.rebuild_version(session, identity, request.app.state.clock())
              for identity in ids]
    session.commit()
    return {"items": result, "next_after_id": ids[-1] if more else None}


@router.get("/versions/{version_id}/mappings")
def mappings(version_id: int, session: DB, admin: Admin,
             offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
    concepts.published_version(session, version_id)
    rows = session.scalars(select(QuestionConceptMapping).where(
        QuestionConceptMapping.content_version_id == version_id,
    ).order_by(QuestionConceptMapping.question_id, QuestionConceptMapping.concept_id,
               QuestionConceptMapping.revision.desc()).offset(offset).limit(limit + 1)).all()
    return page(rows, ("question_id", "concept_id", "revision", "status", "provenance", "reviewed_at"), offset, limit)


@router.post("/versions/{version_id}/mappings")
def map_question(version_id: int, body: MappingInput, request: Request, session: DB, admin: Admin):
    result = concepts.save_mapping(session, version_id, reviewer=admin,
                                   now=request.app.state.clock(), **body.model_dump())
    session.commit()
    return result


@router.get("/prerequisites")
def prerequisites(session: DB, admin: Admin, concept_id: UUID,
                  offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
    concepts.require_concept(session, concept_id)
    rows = session.scalars(select(ConceptPrerequisite).where(
        ConceptPrerequisite.concept_id == concept_id,
    ).order_by(ConceptPrerequisite.prerequisite_id).offset(offset).limit(limit + 1)).all()
    return page(rows, ("prerequisite_id", "concept_id", "active", "revision", "provenance"), offset, limit)


@router.put("/prerequisites")
def put_prerequisite(body: PrerequisiteInput, request: Request, session: DB, admin: Admin):
    result = concepts.save_prerequisite(session, reviewer=admin, now=request.app.state.clock(),
                                       **body.model_dump())
    session.commit()
    return result
