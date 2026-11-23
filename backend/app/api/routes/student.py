"""Account-scoped student API; device and staff credentials grant no access."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from backend.app.api.dependencies import database_session
from backend.app.db.models import (
    Attempt,
    InstituteMembership,
    LibrarySelection,
    PracticeSession,
    ProfileDeviceLink,
    ProfileLinkSession,
    RecoveryDismissal,
    StudentAccount,
    StudentSession,
    StudyProfile,
)
from backend.app.services.auth import token_hash
from backend.app.services.library import published_profile_streams
from backend.app.services.password_recovery import complete_reset, request_reset
from backend.app.services.recovery import recovery_analytics_view, recovery_concepts
from backend.app.services.student_auth import COOKIE, current_student, start_session

router = APIRouter(prefix="/api/v1/student", tags=["student"])
DB = Annotated[Session, Depends(database_session)]
Student = Annotated[StudentAccount, Depends(current_student)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    @field_validator("display_name", "name", "exam_context", mode="before", check_fields=False)
    @classmethod
    def trim_metadata(cls, value):
        return value.strip() if isinstance(value, str) else value


class Login(Input):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def email_identity(cls, value):
        value = value.strip().lower()
        if value.count("@") != 1 or any(c.isspace() for c in value) or not all(value.split("@")):
            raise ValueError("Enter a valid email address")
        return value


class Register(Login):
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)


class ForgotPassword(Input):
    email: str = Field(min_length=3, max_length=255)
    email_identity = field_validator("email")(Login.email_identity.__func__)


class ResetPassword(Input):
    token: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")
    password: str = Field(min_length=12, max_length=256)
    confirmation: str = Field(min_length=12, max_length=256)


@router.get("/auth/recovery")
def recovery_availability(request: Request):
    return {"available": request.app.state.password_reset_delivery is not None}


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(body: ForgotPassword, request: Request, session: DB, background: BackgroundTasks):
    return request_reset(request, session, body.email, enqueue=background.add_task)


@router.post("/auth/reset-password")
def reset_password(body: ResetPassword, request: Request, response: Response, session: DB):
    if body.password != body.confirmation:
        raise HTTPException(422, "Passwords do not match")
    result = complete_reset(request, session, body.token, body.password)
    response.delete_cookie(COOKIE, path="/")
    return result


class NewProfile(Input):
    name: str = Field(min_length=1, max_length=200)
    exam_context: str = Field(min_length=1, max_length=100)


class UpdateProfile(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    exam_context: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("name", "exam_context")
    @classmethod
    def non_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


def account_view(account):
    return {
        key: getattr(account, key)
        for key in ("id", "email", "display_name", "status", "created_at", "updated_at")
    }


def profile_view(profile):
    return {
        key: getattr(profile, key)
        for key in (
            "id",
            "account_id",
            "name",
            "exam_context",
            "status",
            "created_at",
            "updated_at",
        )
    }


def owned(session, account, profile_id):
    profile = session.scalar(
        select(StudyProfile).where(
            StudyProfile.id == profile_id, StudyProfile.account_id == account.id
        )
    )
    if profile is None:
        raise HTTPException(404, "Profile not found")
    return profile


def sign_in(request, response, session, account):
    token = start_session(request, session, account)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.app.state.settings.environment == "production",
        samesite="lax",
        max_age=43200,
        path="/",
    )
    return account_view(account)


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response, session: DB):
    if session.scalar(select(StudentAccount.id).where(StudentAccount.email == body.email)):
        raise HTTPException(409, "Email already registered")
    now = request.app.state.clock()
    account = StudentAccount(
        id=uuid4(),
        email=body.email,
        display_name=body.display_name,
        status="active",
        created_at=now,
        updated_at=now,
    )
    session.add(account)
    session.flush()
    request.app.state.student_auth.enroll(session, account, body.password)
    return sign_in(request, response, session, account)


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, session: DB):
    account = request.app.state.student_auth.authenticate(
        session, body.email, body.password, request.app.state.dummy_password_hash
    )
    if account is None:
        raise HTTPException(401, "Invalid email or password")
    return sign_in(request, response, session, account)


@router.post("/auth/logout")
def logout(request: Request, response: Response, session: DB, account: Student):
    session.execute(
        delete(StudentSession).where(
            StudentSession.token_hash == token_hash(request, "student:" + request.cookies[COOKIE])
        )
    )
    session.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"status": "signed_out"}


@router.get("/me")
def me(account: Student):
    return account_view(account)


@router.get("/profiles")
def profiles(session: DB, account: Student):
    return [
        profile_view(p)
        for p in session.scalars(
            select(StudyProfile)
            .where(StudyProfile.account_id == account.id)
            .order_by(StudyProfile.created_at, StudyProfile.id)
        )
    ]


@router.get("/profile-streams")
def profile_streams(request: Request, session: DB, _account: Student):
    return {"streams": published_profile_streams(session, request.app.state.storage)}


def require_published_stream(request, session, stream):
    if stream not in published_profile_streams(session, request.app.state.storage):
        raise HTTPException(422, "Choose a study stream that is currently available.")


@router.post("/profiles", status_code=201)
def create_profile(
    body: NewProfile, request: Request, session: DB, account: Student, published_stream: bool = False,
):
    if published_stream:
        require_published_stream(request, session, body.exam_context)
    # Serialize profile creation per owner (including concurrent web/device requests).
    session.execute(update(StudentAccount).where(StudentAccount.id == account.id)
                    .values(updated_at=request.app.state.clock()))
    count = session.scalar(select(func.count()).select_from(StudyProfile)
                           .where(StudyProfile.account_id == account.id,
                                  StudyProfile.status == "active"))
    if count >= 3:
        raise HTTPException(409, "Profile limit reached: 3 / 3 active Study Profiles.")
    now = request.app.state.clock()
    profile = StudyProfile(
        id=uuid4(),
        account_id=account.id,
        name=body.name,
        exam_context=body.exam_context,
        status="active",
        created_at=now,
        updated_at=now,
    )
    session.add(profile)
    session.commit()
    return profile_view(profile)


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: UUID, session: DB, account: Student):
    return profile_view(owned(session, account, profile_id))


@router.patch("/profiles/{profile_id}")
def update_profile(
    profile_id: UUID, body: UpdateProfile, request: Request, session: DB, account: Student,
    published_stream: bool = False,
):
    profile = owned(session, account, profile_id)
    if profile.status == "archived":
        raise HTTPException(409, "Archived profiles cannot be edited")
    if published_stream and body.exam_context is not None and body.exam_context != profile.exam_context:
        require_published_stream(request, session, body.exam_context)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    profile.updated_at = request.app.state.clock()
    session.commit()
    return profile_view(profile)


@router.post("/profiles/{profile_id}/archive")
def archive(profile_id: UUID, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    if profile.status != "archived":
        profile.status = "archived"
        profile.updated_at = request.app.state.clock()
        session.commit()
    return profile_view(profile)


@router.post("/profiles/{profile_id}/restore")
def restore(profile_id: UUID, request: Request, session: DB, account: Student):
    # Share the same account-row lock as creation, including device requests.
    session.execute(update(StudentAccount).where(StudentAccount.id == account.id)
                    .values(updated_at=request.app.state.clock()))
    profile = owned(session, account, profile_id)
    if profile.status == "archived":
        count = session.scalar(select(func.count()).select_from(StudyProfile).where(
            StudyProfile.account_id == account.id, StudyProfile.status == "active"))
        if count >= 3:
            raise HTTPException(409, "Profile limit reached: archive an active Study Profile first.")
        profile.status = "active"
        profile.updated_at = request.app.state.clock()
        session.commit()
    return profile_view(profile)


@router.get("/profiles/{profile_id}/analytics")
def analytics(profile_id: UUID, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    return recovery_analytics_view(session, account, profile, request.app.state.clock(), storage=request.app.state.storage)


class DismissRecovery(Input):
    recommendation_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    dismissed: bool = True


@router.post("/profiles/{profile_id}/analytics/recovery/{concept_id}/dismiss")
def dismiss_recovery(profile_id: UUID, concept_id: str, body: DismissRecovery,
                     request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    session.execute(update(StudyProfile).where(StudyProfile.id == profile.id)
                    .values(updated_at=StudyProfile.updated_at))
    session.refresh(profile)
    now = request.app.state.clock()
    concept = recovery_concepts(session, account, profile, now, storage=request.app.state.storage).get(concept_id)
    if (profile.status != "active" or concept is None
            or concept.view(concept_id, now, True)["recommendation"]["id"] != body.recommendation_id
            or concept.verified_attempt_id or concept.draft_id):
        raise HTTPException(409, "This recommendation is no longer available.")
    existing = session.get(RecoveryDismissal, (profile.id, body.recommendation_id))
    if body.dismissed and existing is None:
        session.add(RecoveryDismissal(
            study_profile_id=profile.id, recommendation_id=body.recommendation_id, dismissed_at=now,
        ))
    elif not body.dismissed and existing is not None:
        session.delete(existing)
    session.commit()
    return {"dismissed": body.dismissed}


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: UUID, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    attempts_count = session.scalar(
        select(func.count()).select_from(Attempt).where(Attempt.study_profile_id == profile.id)
    ) or 0
    sessions_count = session.scalar(
        select(func.count()).select_from(PracticeSession).where(PracticeSession.study_profile_id == profile.id)
    ) or 0
    if attempts_count > 0 or sessions_count > 0:
        raise HTTPException(
            409,
            "This profile has assessment history. Archive it instead of permanently deleting it.",
        )
    session.execute(delete(LibrarySelection).where(LibrarySelection.study_profile_id == profile.id))
    session.execute(delete(ProfileDeviceLink).where(ProfileDeviceLink.study_profile_id == profile.id))
    session.execute(delete(ProfileLinkSession).where(ProfileLinkSession.study_profile_id == profile.id))
    session.execute(delete(InstituteMembership).where(InstituteMembership.study_profile_id == profile.id))
    session.delete(profile)
    session.commit()
    return {"status": "deleted", "id": str(profile.id)}
