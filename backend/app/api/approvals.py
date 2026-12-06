"""Revisión humana: editar textos, aprobar, rechazar y reprogramar."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.api.serializers import clip_out, job_out
from app.database.models import Clip, PublishingJob
from app.services import publishing

router = APIRouter(prefix="/api", tags=["approvals"], dependencies=[Admin])


class ScriptPatch(BaseModel):
    title: str | None = None
    description: str | None = None
    hashtags: list[str] | None = None


class ApproveIn(BaseModel):
    account_ids: list[uuid.UUID]
    scheduled_at: datetime | None = None


class RejectIn(BaseModel):
    reason: str | None = None


class RescheduleIn(BaseModel):
    scheduled_at: datetime


def _clip(db: Session, cid: uuid.UUID) -> Clip:
    clip = db.get(Clip, cid)
    if clip is None:
        raise HTTPException(404, "Clip inexistente")
    return clip


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


@router.patch("/clips/{cid}/scripts/{platform}")
def patch_script(cid: uuid.UUID, platform: str, body: ScriptPatch, db: Session = Depends(get_db)) -> dict:
    if platform not in ("tiktok", "instagram"):
        raise HTTPException(400, "Plataforma inválida")
    clip = _clip(db, cid)
    tags = [t if t.startswith("#") else f"#{t}" for t in body.hashtags] if body.hashtags is not None else None
    publishing.edit_script(db, clip, platform, title=body.title, description=body.description, hashtags=tags)
    db.commit()
    return clip_out(db, clip)


@router.post("/clips/{cid}/approve")
def approve(cid: uuid.UUID, body: ApproveIn, db: Session = Depends(get_db)) -> dict:
    clip = _clip(db, cid)
    if not body.account_ids:
        raise HTTPException(400, "Elige al menos una cuenta de destino")
    try:
        jobs = publishing.approve_clip(db, clip, body.account_ids, _aware(body.scheduled_at))
    except publishing.PublishingError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"clip": clip_out(db, clip), "jobs": [job_out(j) for j in jobs]}


@router.post("/clips/{cid}/reject")
def reject(cid: uuid.UUID, body: RejectIn, db: Session = Depends(get_db)) -> dict:
    clip = _clip(db, cid)
    publishing.reject_clip(db, clip, body.reason)
    db.commit()
    return clip_out(db, clip)


@router.patch("/jobs/{jid}")
def reschedule(jid: uuid.UUID, body: RescheduleIn, db: Session = Depends(get_db)) -> dict:
    job = db.get(PublishingJob, jid)
    if job is None:
        raise HTTPException(404)
    try:
        publishing.reschedule(db, job, _aware(body.scheduled_at))
    except publishing.PublishingError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return job_out(job)
