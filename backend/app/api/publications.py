"""Calendario de publicaciones y publicaciones realizadas."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.api.serializers import clip_out, job_out
from app.database.models import Account, Clip, MetricSnapshot, Publication, PublishingJob
from app.services import publishing
from app.services.analytics import FIELDS, collect_metrics, record_manual_metrics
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
                    "published_at": p.published_at.isoformat(), "simulated": p.simulated, "manual": p.manual,
                    "metrics": [snapshot_out(s) for s in snaps]})
    return out


@router.post("/publications/{pid}/metrics")
def collect_now(pid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    if db.get(Publication, pid) is None:
        raise HTTPException(404)
    snap = collect_metrics(db, {"publication_id": str(pid), "checkpoint": "manual"})
    db.commit()
    return snapshot_out(snap)


# ----------------------------------------------------------------------------- modo asistido
@router.get("/assisted")
def assisted_queue(db: Session = Depends(get_db)) -> list[dict]:
    """Videos listos para publicar a mano (y los próximos 24 h), con todo lo necesario para hacerlo."""
    from datetime import datetime, timedelta, timezone

    soon = datetime.now(timezone.utc) + timedelta(hours=24)
    jobs = db.scalars(select(PublishingJob).join(Account, Account.id == PublishingJob.account_id).where(
        Account.publish_method == "assisted",
        (PublishingJob.publishing_status == "ready")
        | ((PublishingJob.publishing_status == "waiting") & (PublishingJob.scheduled_at <= soon))
    ).order_by(PublishingJob.scheduled_at)).all()
    out = []
    for j in jobs:
        acc, clip = db.get(Account, j.account_id), db.get(Clip, j.clip_id)
        c = clip_out(db, clip)
        out.append({**job_out(j), "platform": acc.platform, "account_name": acc.account_name,
                    "caption": publishing.caption_for(db, j, acc.platform), "video_url": c["video_url"],
                    "thumbnail_url": c["thumbnail_url"], "duration": c["duration"]})
    return out


class ConfirmIn(BaseModel):
    url: str | None = None


@router.post("/jobs/{jid}/confirm")
def confirm(jid: uuid.UUID, body: ConfirmIn, db: Session = Depends(get_db)) -> dict:
    """«Ya lo publiqué»: registra la publicación hecha desde la app oficial."""
    job = db.get(PublishingJob, jid)
    if job is None:
        raise HTTPException(404)
    try:
        pub = publishing.confirm_manual(db, job, body.url)
    except publishing.PublishingError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"publication_id": str(pub.id), "job": job_out(job)}


class ManualMetricsIn(BaseModel):
    checkpoint: str = "manual"  # 24h | 72h | 7d | manual
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    reach: int | None = None
    followers_gained: int | None = None


@router.post("/publications/{pid}/metrics/manual")
def manual_metrics(pid: uuid.UUID, body: ManualMetricsIn, db: Session = Depends(get_db)) -> dict:
    pub = db.get(Publication, pid)
    if pub is None:
        raise HTTPException(404)
    if body.checkpoint not in ("24h", "72h", "7d", "manual"):
        raise HTTPException(400, "checkpoint debe ser 24h, 72h, 7d o manual")
    try:
        snap = record_manual_metrics(db, pub, body.checkpoint, body.model_dump(exclude={"checkpoint"}))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return snapshot_out(snap)
