"""Grabaciones y clips generados."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.api.serializers import clip_out, recording_out
from app.database.models import Clip, CreativeBrief, ProcessingRun, Recording, Transcript
from app.services.queue import enqueue

router = APIRouter(prefix="/api", tags=["videos"], dependencies=[Admin])


@router.get("/recordings")
def list_recordings(status: str | None = None, limit: int = 100, db: Session = Depends(get_db)) -> list[dict]:
    q = select(Recording).order_by(Recording.upload_date.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Recording.status == status)
    return [recording_out(r) for r in db.scalars(q)]


@router.get("/recordings/{rid}")
def get_recording(rid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    rec = db.get(Recording, rid)
    if rec is None:
        raise HTTPException(404)
    tr = db.scalar(select(Transcript).where(Transcript.recording_id == rid))
    briefs = db.scalars(select(CreativeBrief).where(CreativeBrief.recording_id == rid)).all()
    runs = db.scalars(select(ProcessingRun).where(ProcessingRun.recording_id == rid)
                      .order_by(ProcessingRun.started_at)).all()
    return {
        **recording_out(rec),
        "transcript": {"full_text": tr.full_text, "segments": tr.segments_json, "provider": tr.provider} if tr else None,
        "briefs": [{"director": b.director, "subject": b.subject, "central_idea": b.central_idea, "hook": b.hook,
                    "editorial_decision": b.editorial_decision, "reasoning": b.reasoning, "provider": b.provider}
                   for b in briefs],
        "clips": [clip_out(db, c) for c in rec.clips],
        "processing_runs": [{"stage": r.stage, "status": r.status, "error": r.error_message,
                             "started_at": r.started_at.isoformat(),
                             "finished_at": r.finished_at.isoformat() if r.finished_at else None} for r in runs],
    }


@router.post("/recordings/{rid}/reprocess")
def reprocess(rid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    rec = db.get(Recording, rid)
    if rec is None:
        raise HTTPException(404)
    if rec.file_deleted_at:
        raise HTTPException(409, "El original ya fue eliminado por la política de retención")
    rec.status = "uploaded"
    n = len(db.scalars(select(CreativeBrief.id).where(CreativeBrief.recording_id == rid)).all()) + 1
    enqueue(db, "process_recording", {"recording_id": str(rid)}, dedupe_key=f"process:{rid}:{n}")
    db.commit()
    return recording_out(rec)


@router.get("/clips")
def list_clips(status: str | None = None, limit: int = 100, db: Session = Depends(get_db)) -> list[dict]:
    q = select(Clip).order_by(Clip.created_at.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Clip.status == status)
    return [clip_out(db, c) for c in db.scalars(q)]


@router.get("/clips/{cid}")
def get_clip(cid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    clip = db.get(Clip, cid)
    if clip is None:
        raise HTTPException(404)
    return clip_out(db, clip)
