"""Relational attempt storage with portable SQLAlchemy types."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class KnowledgeConcept(Base):
    """Curated curriculum identity, independent of immutable question bytes."""
    __tablename__ = "knowledge_concepts"
    __table_args__ = (
        UniqueConstraint("namespace", "slug", name="uq_concept_namespace_slug"),
        CheckConstraint("status IN ('active','deprecated')", name="ck_concept_status"),
        CheckConstraint("revision > 0", name="ck_concept_revision"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_concept_parent"),
        Index("ix_concept_hierarchy", "namespace", "subject", "chapter"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(160))
    subject: Mapped[str] = mapped_column(String(100))
    chapter: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(4000))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("knowledge_concepts.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    provenance: Mapped[str] = mapped_column(String(1000))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    reviewed_by: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConceptAlias(Base):
    __tablename__ = "concept_aliases"
    __table_args__ = (
        UniqueConstraint("concept_id", "label_key", name="uq_concept_alias"),
        CheckConstraint("revision > 0", name="ck_alias_revision"),
        Index("ix_concept_alias_label", "label_key"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    concept_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_concepts.id", ondelete="RESTRICT"), index=True)
    label: Mapped[str] = mapped_column(String(200))
    label_key: Mapped[str] = mapped_column(String(200))
    provenance: Mapped[str] = mapped_column(String(1000))
    revision: Mapped[int] = mapped_column(Integer)
    reviewed_by: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))


class QuestionMetadata(Base):
    """Rebuildable projection; no answer, text, or storage capability."""
    __tablename__ = "question_metadata"
    content_version_id: Mapped[int] = mapped_column(ForeignKey("content_versions.id", ondelete="RESTRICT"), primary_key=True)
    question_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    topic: Mapped[str | None] = mapped_column(String(256))
    difficulty: Mapped[int | None] = mapped_column(Integer)
    question_type: Mapped[str | None] = mapped_column(String(32))
    source_sha256: Mapped[str] = mapped_column(String(64))
    calculation_version: Mapped[int] = mapped_column(Integer)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class QuestionConceptMapping(Base):
    """Append-only review revisions; the latest revision wins, including rejection."""
    __tablename__ = "question_concept_mappings"
    __table_args__ = (
        ForeignKeyConstraint(["content_version_id", "question_id"],
                             ["question_metadata.content_version_id", "question_metadata.question_id"], ondelete="RESTRICT"),
        CheckConstraint("revision > 0", name="ck_question_concept_revision"),
        CheckConstraint("status IN ('approved','pending','rejected')", name="ck_question_concept_status"),
        Index("ix_question_concept_lookup", "concept_id", "status", "content_version_id", "question_id"),
    )
    content_version_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    concept_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_concepts.id", ondelete="RESTRICT"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    provenance: Mapped[str] = mapped_column(String(1000))
    reviewed_by: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConceptPrerequisite(Base):
    __tablename__ = "concept_prerequisites"
    __table_args__ = (
        CheckConstraint("prerequisite_id <> concept_id", name="ck_prerequisite_self"),
        CheckConstraint("revision > 0", name="ck_prerequisite_revision"),
        Index("ix_prerequisite_target", "concept_id", "active"),
    )
    prerequisite_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_concepts.id", ondelete="RESTRICT"), primary_key=True)
    concept_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_concepts.id", ondelete="RESTRICT"), primary_key=True)
    relationship_type: Mapped[str] = mapped_column(String(32), default="prerequisite")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    provenance: Mapped[str] = mapped_column(String(1000))
    revision: Mapped[int] = mapped_column(Integer)
    reviewed_by: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    software_version: Mapped[str | None] = mapped_column(String(64))
    installed_pack_count: Mapped[int | None] = mapped_column(Integer)
    pending_attempt_count: Mapped[int | None] = mapped_column(Integer)
    free_storage_bytes: Mapped[int | None] = mapped_column(BigInteger)
    diagnostic_summary: Mapped[str | None] = mapped_column(String(32))
    auto_sync_enabled: Mapped[bool | None] = mapped_column(Boolean)


class PairingSession(Base):
    __tablename__ = "pairing_sessions"
    __table_args__ = (UniqueConstraint("code_hash", name="uq_pairing_sessions_code_hash"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    claim_secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    device: Mapped[Device] = relationship()


class DeviceCredential(Base):
    __tablename__ = "device_credentials"
    __table_args__ = (
        UniqueConstraint("credential_id", name="uq_device_credentials_credential_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    device: Mapped[Device] = relationship()


class QuestionPack(Base):
    __tablename__ = "question_packs"
    __table_args__ = (
        UniqueConstraint("set_id", "version", name="uq_question_packs_set_version"),
        Index("ix_question_packs_catalog", "subject", "set_id", "version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    set_id: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str] = mapped_column(String(64), nullable=False)
    chapter: Mapped[str] = mapped_column(String(200), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    question_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Attempt(Base):
    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint("device_attempt_id", name="uq_attempts_device_attempt_id"),
        CheckConstraint("source IN ('device', 'web')", name="ck_attempt_source"),
        CheckConstraint("(ownership_state = 'legacy_unclaimed' AND study_profile_id IS NULL) OR "
                        "(ownership_state = 'owned' AND study_profile_id IS NOT NULL)",
                        name="ck_attempt_ownership"),
        CheckConstraint("duration_ms >= 0", name="ck_attempt_duration"),
        CheckConstraint("completed_at >= started_at", name="ck_attempt_timeline"),
        Index("ix_attempts_profile_completed", "study_profile_id", "completed_at", "device_attempt_id"),
        Index("ix_attempts_profile_id", "profile_id"),
        Index("ix_attempts_question_set_id_version", "question_set_id", "question_set_version"),
        Index("ix_attempts_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    study_profile_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("study_profiles.id", ondelete="RESTRICT"), index=True
    )
    source: Mapped[str] = mapped_column(String(16), default="device", server_default="device")
    ownership_state: Mapped[str] = mapped_column(
        String(32), default="legacy_unclaimed", server_default="legacy_unclaimed"
    )
    authenticated_device_id: Mapped[int | None] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"), index=True
    )
    device_attempt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    payload_version: Mapped[int] = mapped_column(Integer, nullable=False)
    device_id: Mapped[str | None] = mapped_column(String(255))
    profile_id: Mapped[str] = mapped_column(String(255), nullable=False)
    server_user_id: Mapped[str | None] = mapped_column(String(255))
    question_set_id: Mapped[str] = mapped_column(String(255), nullable=False)
    question_set_version: Mapped[int] = mapped_column(Integer, nullable=False)
    marking_correct: Mapped[float] = mapped_column(Float, nullable=False)
    marking_wrong: Mapped[float] = mapped_column(Float, nullable=False)
    marking_skip: Mapped[float] = mapped_column(Float, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    institute_assignment_id: Mapped[UUID | None] = mapped_column(ForeignKey("institute_assignments.id", ondelete="RESTRICT", name="fk_attempts_institute_assignment"), index=True)
    result_snapshot: Mapped[dict | None] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    responses: Mapped[list["AttemptResponse"]] = relationship(
        back_populates="attempt", cascade="save-update, merge"
    )
    authenticated_device: Mapped[Device | None] = relationship()


class AttemptResponse(Base):
    __tablename__ = "attempt_responses"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_attempt_responses_attempt_question"),
        CheckConstraint("response_time_ms >= 0", name="ck_response_time"),
        CheckConstraint("confidence IS NULL OR confidence IN ('sure', 'not_sure', 'guessing', 'unrated')",
                        name="ck_response_confidence"),
        # Historical answered rows may lack confidence/verdicts. Never invent them.
        CheckConstraint("selected_key IS NOT NULL OR (confidence IS NULL AND is_correct IS NULL)",
                        name="ck_response_skipped"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempts.id", ondelete="RESTRICT"), nullable=False
    )
    device_response_id: Mapped[str] = mapped_column(String(255), nullable=False)
    question_id: Mapped[str] = mapped_column(String(255), nullable=False)
    selected_key: Mapped[str | None] = mapped_column(String(64))
    confidence: Mapped[str | None] = mapped_column(String(16))
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    response_time_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    marked_review: Mapped[bool] = mapped_column(Boolean, nullable=False)
    first_shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    attempt: Mapped[Attempt] = relationship(back_populates="responses")


class AdminUser(Base):
    __tablename__ = "admin_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("subject_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    name: Mapped[str] = mapped_column(String(200))


class QuestionSet(Base):
    __tablename__ = "question_sets"
    __table_args__ = (Index("ix_question_sets_owner_account", "owner_account_id"),)
    set_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    owner_account_id: Mapped[UUID | None] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT", name="fk_question_sets_owner"))
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class ContentVersion(Base):
    __tablename__ = "content_versions"
    __table_args__ = (UniqueConstraint("set_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("question_sets.set_id"))
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16), default="DRAFT")
    data: Mapped[bytes] = mapped_column(LargeBinary)
    pack_id: Mapped[int | None] = mapped_column(ForeignKey("question_packs.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("question_packs.id"), index=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SoftwareRelease(Base):
    __tablename__ = "software_releases"
    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    manifest: Mapped[dict] = mapped_column(JSON)
    signature: Mapped[str] = mapped_column(String(256))
    storage_key: Mapped[str] = mapped_column(String(255))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudentAccount(Base):
    __tablename__ = "student_accounts"
    __table_args__ = (CheckConstraint("status IN ('active', 'disabled')"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudentPasswordCredential(Base):
    """Replaceable local-password adapter; account identity is provider independent."""
    __tablename__ = "student_password_credentials"
    account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id"), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class StudentSession(Base):
    __tablename__ = "student_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudyProfile(Base):
    __tablename__ = "study_profiles"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')"),
        Index("uq_study_profile_owner", "id", "account_id", unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_accounts.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200))
    exam_context: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecoveryDismissal(Base):
    __tablename__ = "recovery_dismissals"

    study_profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("study_profiles.id", ondelete="CASCADE"), primary_key=True,
    )
    recommendation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dismissed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProfileLinkSession(Base):
    __tablename__ = "profile_link_sessions"
    __table_args__ = (
        Index("ix_profile_link_sessions_owner", "study_profile_id", "student_account_id"),
        Index("ix_profile_link_sessions_device", "device_id"),
        ForeignKeyConstraint(["study_profile_id", "student_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('pending', 'consumed', 'expired', 'cancelled')"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    student_account_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    study_profile_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"))
    local_profile_id: Mapped[str | None] = mapped_column(String(255))


class ProfileDeviceLink(Base):
    __tablename__ = "profile_device_links"
    __table_args__ = (
        Index("ix_profile_device_links_owner", "study_profile_id", "student_account_id"),
        ForeignKeyConstraint(["study_profile_id", "student_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('active', 'revoked')"),
        Index("uq_active_device_local_profile", "device_id", "local_profile_id", unique=True,
              postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'")),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    student_account_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    study_profile_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"))
    local_profile_id: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlinked_account_link_id: Mapped[UUID | None] = mapped_column(Uuid())


class StudentLibraryPublication(Base):
    """Explicit student discovery, separate from immutable pack bytes."""
    __tablename__ = "student_library_publications"
    pack_id: Mapped[int] = mapped_column(ForeignKey("question_packs.id", ondelete="RESTRICT"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SavedLibraryItem(Base):
    """Account collection membership, independent of profile practice and delivery."""
    __tablename__ = "saved_library_items"
    __table_args__ = (CheckConstraint("status IN ('saved', 'removed')"),
                      Index("ix_saved_library_items_set", "set_id"))
    account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"), primary_key=True)
    set_id: Mapped[str] = mapped_column(ForeignKey("question_sets.set_id", ondelete="RESTRICT"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LibrarySelection(Base):
    __tablename__ = "library_selections"
    __table_args__ = (
        Index("ix_library_selections_set", "set_id"),
        ForeignKeyConstraint(["study_profile_id", "student_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        UniqueConstraint("study_profile_id", "set_id", name="uq_profile_library_set"),
        CheckConstraint("status IN ('active', 'removed')"),
        CheckConstraint("version_policy = 'latest_available'"),
        Index("ix_library_selections_account", "student_account_id", "study_profile_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    student_account_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    study_profile_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    set_id: Mapped[str] = mapped_column(ForeignKey("question_sets.set_id", ondelete="RESTRICT"))
    version_policy: Mapped[str] = mapped_column(String(32), default="latest_available")
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProfileContentDelivery(Base):
    __tablename__ = "profile_content_deliveries"
    __table_args__ = (
        Index("ix_profile_delivery_ack_pack", "acknowledged_pack_id"),
        UniqueConstraint("selection_id", "link_id", name="uq_selection_delivery_link"),
        CheckConstraint("status IN ('queued', 'device_seen', 'downloading', 'downloaded', 'installed', 'failed', 'removed', 'removal_requested', 'removing')",
                        name="ck_profile_delivery_status"),
        CheckConstraint("operation IN ('install', 'remove')", name="ck_delivery_operation"),
        CheckConstraint("revision > 0", name="ck_delivery_revision"),
        Index("ix_profile_delivery_link", "link_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    selection_id: Mapped[UUID] = mapped_column(ForeignKey("library_selections.id", ondelete="RESTRICT"))
    link_id: Mapped[UUID] = mapped_column(ForeignKey("profile_device_links.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(32))
    operation: Mapped[str] = mapped_column(String(16), default="install", server_default="install")
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    error_code: Mapped[str | None] = mapped_column(String(64))
    device_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_pack_id: Mapped[int | None] = mapped_column(ForeignKey("question_packs.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PracticeSession(Base):
    """Durable web draft; completion uses the common Attempt/AttemptResponse domain."""
    __tablename__ = "practice_sessions"
    __table_args__ = (
        Index("ix_practice_sessions_pack", "pack_id"),
        ForeignKeyConstraint(["study_profile_id", "student_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('in_progress', 'completed')"),
        CheckConstraint("revision >= 0"),
        CheckConstraint("(status = 'in_progress' AND completed_attempt_id IS NULL) OR "
                        "(status = 'completed' AND completed_attempt_id IS NOT NULL)"),
        Index("ix_practice_owner_status", "student_account_id", "study_profile_id", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    student_account_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    study_profile_id: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    institute_assignment_id: Mapped[UUID | None] = mapped_column(ForeignKey("institute_assignments.id", ondelete="RESTRICT", name="fk_practice_sessions_institute_assignment"), index=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("question_packs.id", ondelete="RESTRICT"))
    content_snapshot: Mapped[dict] = mapped_column(JSON)
    question_order: Mapped[list] = mapped_column(JSON)
    progress: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    last_save_id: Mapped[UUID | None] = mapped_column(Uuid())
    last_save_hash: Mapped[str | None] = mapped_column(String(64))
    submitted_revision: Mapped[int | None] = mapped_column(Integer)
    completed_attempt_id: Mapped[int | None] = mapped_column(
        ForeignKey("attempts.id", ondelete="RESTRICT"), unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    @property
    def recovery_concept(self) -> str | None:
        return self.content_snapshot.get("recovery_concept")


class Institute(Base):
    __tablename__ = "institutes"
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InstituteStaffMembership(Base):
    __tablename__ = "institute_staff_memberships"
    __table_args__ = (UniqueConstraint("institute_id", "staff_user_id"),
                      CheckConstraint("role IN ('owner', 'admin', 'teacher')"),
                      CheckConstraint("status IN ('active', 'revoked')"))
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    institute_id: Mapped[UUID] = mapped_column(ForeignKey("institutes.id"), index=True)
    staff_user_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InstituteMembership(Base):
    __tablename__ = "institute_memberships"
    __table_args__ = (UniqueConstraint("institute_id", "study_profile_id"),
        ForeignKeyConstraint(["study_profile_id", "student_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('invited', 'active', 'left', 'revoked')"))
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    institute_id: Mapped[UUID] = mapped_column(ForeignKey("institutes.id"), index=True)
    student_account_id: Mapped[UUID] = mapped_column(Uuid(), index=True)
    study_profile_id: Mapped[UUID] = mapped_column(Uuid(), index=True)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstituteInvitation(Base):
    __tablename__ = "institute_invitations"
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    membership_id: Mapped[UUID] = mapped_column(ForeignKey("institute_memberships.id"), index=True)
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id"))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstituteGroup(Base):
    __tablename__ = "institute_groups"
    __table_args__ = (UniqueConstraint("institute_id", "name"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    institute_id: Mapped[UUID] = mapped_column(ForeignKey("institutes.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InstituteGroupMember(Base):
    __tablename__ = "institute_group_members"
    __table_args__ = (Index("ix_institute_group_members_membership", "membership_id"),)
    group_id: Mapped[UUID] = mapped_column(ForeignKey("institute_groups.id"), primary_key=True)
    membership_id: Mapped[UUID] = mapped_column(ForeignKey("institute_memberships.id"), primary_key=True)


class InstituteAssignment(Base):
    __tablename__ = "institute_assignments"
    __table_args__ = (
        CheckConstraint("assignment_type IN ('online_assessment','file_submission','written_response','resource_task')", name="ck_institute_assignment_type"),
        CheckConstraint("(assignment_type = 'online_assessment' AND pack_id IS NOT NULL) OR (assignment_type <> 'online_assessment' AND pack_id IS NULL)", name="ck_assignment_pack_type"),
        CheckConstraint("max_score IS NULL OR max_score > 0", name="ck_assignment_max_score"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    institute_id: Mapped[UUID] = mapped_column(ForeignKey("institutes.id"), index=True)
    created_by_staff_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id"))
    pack_id: Mapped[int | None] = mapped_column(ForeignKey("question_packs.id", ondelete="RESTRICT"))
    assignment_type: Mapped[str] = mapped_column(String(24), default="online_assessment", server_default="online_assessment")
    accept_late: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    max_score: Mapped[float | None] = mapped_column(Float)
    subject: Mapped[str] = mapped_column(String(64), default="", server_default="")
    title: Mapped[str] = mapped_column(String(200))
    instructions: Mapped[str] = mapped_column(String(4000))
    available_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssignmentRecipient(Base):
    __tablename__ = "institute_assignment_recipients"
    __table_args__ = (Index("ix_assignment_recipients_membership", "membership_id"),)
    assignment_id: Mapped[UUID] = mapped_column(ForeignKey("institute_assignments.id"), primary_key=True)
    membership_id: Mapped[UUID] = mapped_column(ForeignKey("institute_memberships.id"), primary_key=True)
    study_profile_id: Mapped[UUID] = mapped_column(ForeignKey("study_profiles.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MobileUploadSession(Base):
    __tablename__ = "mobile_upload_sessions"
    __table_args__ = (
        Index("ix_mobile_upload_account", "student_account_id"),
        Index("ix_mobile_upload_link", "link_id"),
        ForeignKeyConstraint(
            ["study_profile_id", "student_account_id"],
            ["study_profiles.id", "study_profiles.account_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('creating', 'waiting_for_phone', 'phone_connected', 'uploading', 'processing', 'needs_review', 'publishing', 'syncing_to_device', 'ready', 'expired', 'failed', 'cancelled', 'completed')",
            name="ck_mobile_upload_session_status",
        ),
        Index("ix_mobile_upload_device_status", "device_id", "status"),
        Index("ix_mobile_upload_profile", "study_profile_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    short_code_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    student_account_id: Mapped[UUID] = mapped_column(
        ForeignKey("student_accounts.id", ondelete="RESTRICT"), nullable=False)
    study_profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("study_profiles.id", ondelete="RESTRICT"), nullable=False)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"), nullable=False)
    link_id: Mapped[UUID] = mapped_column(ForeignKey("profile_device_links.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="waiting_for_phone", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    phone_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    result_set_id: Mapped[str | None] = mapped_column(String(100))
    source_filename: Mapped[str | None] = mapped_column(String(255))
    source_file_path: Mapped[str | None] = mapped_column(String(500))
    candidate_questions: Mapped[list | None] = mapped_column(JSON)
    metadata_suggestion: Mapped[dict | None] = mapped_column(JSON)


class ContentImportJob(Base):
    """Durable editable review; never a published QuestionSet until validated."""
    __tablename__ = "content_import_jobs"
    __table_args__ = (
        UniqueConstraint("owner_account_id", "idempotency_key"),
        ForeignKeyConstraint(["study_profile_id", "owner_account_id"],
                             ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('queued','processing','needs_review','failed','cancelled','published','resource')"),
        Index("ix_import_owner_profile", "owner_account_id", "study_profile_id", "created_at"),
        Index("ix_import_queue", "status", "lease_until"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    owner_account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    study_profile_id: Mapped[UUID] = mapped_column(Uuid())
    mobile_session_id: Mapped[UUID | None] = mapped_column(ForeignKey("mobile_upload_sessions.id", ondelete="RESTRICT"))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    input_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    parser_version: Mapped[str] = mapped_column(String(32), default="universal-1")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    draft: Mapped[dict] = mapped_column(JSON)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    result_set_id: Mapped[str | None] = mapped_column(ForeignKey("question_sets.set_id", ondelete="RESTRICT"))
    lease_token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    correction_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SourceAsset(Base):
    __tablename__ = "source_assets"
    __table_args__ = (
        Index("ix_source_job", "job_id"),
        UniqueConstraint("owner_account_id", "upload_key", name="uq_source_student_upload"),
        UniqueConstraint("owner_staff_id", "upload_key", name="uq_source_staff_upload"),
        CheckConstraint("(owner_account_id IS NOT NULL AND owner_staff_id IS NULL) OR (owner_account_id IS NULL AND owner_staff_id IS NOT NULL)", name="ck_source_owner"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("content_import_jobs.id", ondelete="RESTRICT"))
    owner_account_id: Mapped[UUID | None] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    owner_staff_id: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    upload_key: Mapped[str | None] = mapped_column(String(100))
    original_filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    format: Mapped[str] = mapped_column(String(16))
    byte_size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(20), default="document")
    retention_state: Mapped[str] = mapped_column(String(20), default="retained")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LearningResource(Base):
    """Private ungraded snapshot with retained originals, never a Pi assessment."""
    __tablename__ = "learning_resources"
    __table_args__ = (
        Index("ix_resource_owner_profile", "owner_account_id", "study_profile_id"),
        Index("ix_resource_owner_status_created", "owner_account_id", "status", "created_at"),
        CheckConstraint("status IN ('active','archived')", name="ck_resource_status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("content_import_jobs.id", ondelete="RESTRICT"), unique=True)
    owner_account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    study_profile_id: Mapped[UUID | None] = mapped_column(ForeignKey("study_profiles.id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(200))
    data: Mapped[dict] = mapped_column(JSON)
    description: Mapped[str] = mapped_column(String(4000), default="", server_default="")
    resource_type: Mapped[str] = mapped_column(String(32), default="document", server_default="document")
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResourceAsset(Base):
    __tablename__ = "resource_assets"
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("learning_resources.id", ondelete="RESTRICT"), primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("source_assets.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (Index("ix_resource_assets_asset", "asset_id"),)


class ResourceProfile(Base):
    __tablename__ = "resource_profiles"
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("learning_resources.id", ondelete="RESTRICT"), primary_key=True)
    profile_id: Mapped[UUID] = mapped_column(ForeignKey("study_profiles.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (Index("ix_resource_profiles_profile", "profile_id"),)


class ResourceCollection(Base):
    __tablename__ = "resource_collections"
    __table_args__ = (UniqueConstraint("owner_account_id", "name"),)
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    owner_account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResourceCollectionItem(Base):
    __tablename__ = "resource_collection_items"
    collection_id: Mapped[UUID] = mapped_column(ForeignKey("resource_collections.id", ondelete="RESTRICT"), primary_key=True)
    resource_id: Mapped[UUID] = mapped_column(ForeignKey("learning_resources.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (Index("ix_collection_items_resource", "resource_id"),)


class PersonalStudyTask(Base):
    __tablename__ = "personal_study_tasks"
    __table_args__ = (
        ForeignKeyConstraint(["study_profile_id", "owner_account_id"], ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('not_started','in_progress','completed','archived')", name="ck_personal_task_status"),
        CheckConstraint("priority IN ('low','normal','high')", name="ck_personal_task_priority"),
        Index("ix_task_owner_profile_status", "owner_account_id", "study_profile_id", "status", "due_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    owner_account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    study_profile_id: Mapped[UUID | None] = mapped_column(Uuid())
    resource_id: Mapped[UUID | None] = mapped_column(ForeignKey("learning_resources.id", ondelete="RESTRICT"))
    set_id: Mapped[str | None] = mapped_column(ForeignKey("question_sets.set_id", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(4000), default="")
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(String(16), default="not_started")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssignmentAttachment(Base):
    __tablename__ = "assignment_attachments"
    assignment_id: Mapped[UUID] = mapped_column(ForeignKey("institute_assignments.id", ondelete="RESTRICT"), primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("source_assets.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (Index("ix_assignment_attachment_asset", "asset_id"),)


class AssignmentSubmission(Base):
    __tablename__ = "assignment_submissions"
    __table_args__ = (
        UniqueConstraint("assignment_id", "study_profile_id"),
        ForeignKeyConstraint(["study_profile_id", "owner_account_id"], ["study_profiles.id", "study_profiles.account_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["assignment_id", "membership_id"], ["institute_assignment_recipients.assignment_id", "institute_assignment_recipients.membership_id"], ondelete="RESTRICT"),
        CheckConstraint("status IN ('draft','submitted','late','under_review','reviewed','returned','resubmitted')", name="ck_submission_status"),
        Index("ix_submission_assignment_status", "assignment_id", "status", "updated_at"),
        Index("ix_submission_owner_profile", "owner_account_id", "study_profile_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    assignment_id: Mapped[UUID] = mapped_column(Uuid())
    membership_id: Mapped[UUID] = mapped_column(Uuid())
    owner_account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    study_profile_id: Mapped[UUID] = mapped_column(Uuid())
    status: Mapped[str] = mapped_column(String(20), default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    latest_number: Mapped[int] = mapped_column(Integer, default=0)
    draft: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SubmissionRevision(Base):
    __tablename__ = "assignment_submission_revisions"
    __table_args__ = (
        UniqueConstraint("submission_id", "number"),
        UniqueConstraint("submission_id", "request_key"),
        CheckConstraint("number > 0", name="ck_submission_revision_number"),
        CheckConstraint("submission_status IN ('submitted','late','resubmitted')", name="ck_revision_submitted_state"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    submission_id: Mapped[UUID] = mapped_column(ForeignKey("assignment_submissions.id", ondelete="RESTRICT"))
    number: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(100))
    content_sha256: Mapped[str] = mapped_column(String(64))
    response_text: Mapped[str] = mapped_column(String(50000))
    resource_snapshots: Mapped[list] = mapped_column(JSON, default=list)
    late: Mapped[bool] = mapped_column(Boolean)
    submission_status: Mapped[str] = mapped_column(String(20), default="submitted", server_default="submitted")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SubmissionRevisionAsset(Base):
    __tablename__ = "assignment_submission_assets"
    revision_id: Mapped[UUID] = mapped_column(ForeignKey("assignment_submission_revisions.id", ondelete="RESTRICT"), primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("source_assets.id", ondelete="RESTRICT"), primary_key=True)
    __table_args__ = (Index("ix_submission_assets_asset", "asset_id"),)


class AssignmentFeedback(Base):
    __tablename__ = "assignment_feedback"
    __table_args__ = (
        UniqueConstraint("revision_id", "request_key"),
        CheckConstraint("action IN ('under_review','reviewed','returned')", name="ck_feedback_action"),
        CheckConstraint("score IS NULL OR score >= 0", name="ck_feedback_score"),
        Index("ix_feedback_revision_created", "revision_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    revision_id: Mapped[UUID] = mapped_column(ForeignKey("assignment_submission_revisions.id", ondelete="RESTRICT"))
    staff_user_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="RESTRICT"))
    request_key: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(String(10000))
    score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AccountDeviceLink(Base):
    """Product ownership, independent of transport credentials; retain revoked history."""
    __tablename__ = "account_device_links"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'revoked')"),
        Index("uq_active_account_device_owner", "device_id", unique=True,
              postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'")),
        Index("uq_active_account_primary_device", "account_id", unique=True,
              postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'")),
    )
    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("student_accounts.id", ondelete="RESTRICT"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disconnect_credential_id: Mapped[str | None] = mapped_column(String(64))
