"""Calendario de publicaciones y publicaciones realizadas."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.api.serializers import job_out
from app.database.models import MetricSnapshot, Publication, PublishingJob
from app.services.analytics import FIELDS, collect_metrics
from app.services.publishing import run_due_publications

router = APIRouter(prefix="/api", tags=["publications"], dependencies=[Admin])


@router.get("/jobs")
def calendar(status: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    q = select(PublishingJob).order_by(PublishingJob.scheduled_at)
    if status:
        q = q.where(PublishingJob.publishing_status == status)
    return [job_out(j) for j in db.scalars(q)]


@router.post("/jobs/run-due")
def run_due(db: Session = Depends(get_db)) -> list[dict]:
    """Ejecuta ahora las publicaciones vencidas (normalmente lo hace el trabajador cada minuto)."""
    return [job_out(j) for j in run_due_publications(db)]


def snapshot_out(s: MetricSnapshot) -> dict:
    return {"checkpoint": s.checkpoint, "captured_at": s.captured_at.isoformat(), **{f: getattr(s, f) for f in FIELDS}}


@router.get("/publications")
def list_publications(db: Session = Depends(get_db)) -> list[dict]:
    out = []
    for p in db.scalars(select(Publication).order_by(Publication.published_at.desc())):
        snaps = db.scalars(select(MetricSnapshot).where(MetricSnapshot.publication_id == p.id)
                           .order_by(MetricSnapshot.captured_at)).all()
        out.append({"id": str(p.id), "clip_id": str(p.clip_id), "account_id": str(p.account_id),
                    "platform": p.platform, "platform_post_id": p.platform_post_id, "url": p.published_url,
                    "published_at": p.published_at.isoformat(), "simulated": p.simulated,
                    "metrics": [snapshot_out(s) for s in snaps]})
    return out


@router.post("/publications/{pid}/metrics")
def collect_now(pid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    if db.get(Publication, pid) is None:
        raise HTTPException(404)
    snap = collect_metrics(db, {"publication_id": str(pid), "checkpoint": "manual"})
    db.commit()
    return snapshot_out(snap)
