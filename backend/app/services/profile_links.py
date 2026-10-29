"""Explicit device/profile authorization; technical device trust is insufficient."""

from fastapi import HTTPException
from sqlalchemy import select

from backend.app.db.models import ProfileDeviceLink, StudentAccount, StudyProfile


def link_error(code, status=409):
    messages = {
        "LINK_INVALID": "Invalid code",
        "LINK_EXPIRED": "Code expired",
        "LINK_CONSUMED": "Already used",
        "LINK_CANCELLED": "Code cancelled",
        "LINK_PROFILE_CONFLICT": "Profile already linked",
        "LINK_OWNERSHIP_MISMATCH": "Profile ownership does not match",
        "LINK_REVOKED": "Profile link revoked",
    }
    raise HTTPException(
        status, {"code": code, "message": messages.get(code, "Unable to link profile")}
    )


def require_device_profile_link(session, device, local_profile_id, study_profile_id, link_id):
    link = session.scalar(
        select(ProfileDeviceLink)
        .join(StudyProfile, StudyProfile.id == ProfileDeviceLink.study_profile_id)
        .join(StudentAccount, StudentAccount.id == StudyProfile.account_id)
        .where(
            StudentAccount.status == "active",
            ProfileDeviceLink.id == link_id,
            ProfileDeviceLink.device_id == device.database_id,
            ProfileDeviceLink.local_profile_id == local_profile_id,
            ProfileDeviceLink.study_profile_id == study_profile_id,
            ProfileDeviceLink.student_account_id == StudyProfile.account_id,
            ProfileDeviceLink.status == "active",
            StudyProfile.status == "active",
        )
        .with_for_update()
    )
    if link is None:
        link_error("LINK_OWNERSHIP_MISMATCH", 403)
    return link
