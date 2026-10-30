from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import AuthenticatedDevice, authenticate_device, database_session
from backend.app.db.models import Device

router = APIRouter(tags=["heartbeat"])


class Heartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    software_version: str = Field(min_length=1, max_length=64)
    installed_pack_count: int = Field(ge=0)
    pending_attempt_count: int = Field(ge=0)
    free_storage_bytes: int = Field(ge=0, le=2**63 - 1)
    auto_sync_enabled: bool | None = None
    diagnostic_summary: Literal["OK", "DEGRADED", "ACTION_REQUIRED", "ERROR"]


@router.post("/api/v1/devices/heartbeat")
@router.post("/api/v1/device/heartbeat")
def heartbeat(
    body: Heartbeat,
    request: Request,
    device: Annotated[AuthenticatedDevice, Depends(authenticate_device)],
    session: Annotated[Session, Depends(database_session)],
):
    row = session.get(Device, device.database_id)
    for name, value in body.model_dump().items():
        setattr(row, name, value)
    row.last_seen_at = request.app.state.clock()
    row.last_heartbeat_at = row.last_seen_at
    session.commit()
    return {"status": "accepted"}
