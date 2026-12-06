"""Panel de costos estimados."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.database.models import Clip, CostEvent, ProcessingRun, Recording

router = APIRouter(prefix="/api/costs", tags=["costs"], dependencies=[Admin])


@router.get("/summary")
def summary(days: int = 30, db: Session = Depends(get_db)) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    total = db.scalar(select(func.coalesce(func.sum(CostEvent.estimated_cost_usd), 0.0))
                      .where(CostEvent.created_at >= since)) or 0.0
    by_service = {s: round(v, 4) for s, v in db.execute(
        select(CostEvent.service, func.sum(CostEvent.estimated_cost_usd))
        .where(CostEvent.created_at >= since).group_by(CostEvent.service)).all()}
    by_day = {str(d): round(v, 4) for d, v in db.execute(
        select(func.date(CostEvent.created_at), func.sum(CostEvent.estimated_cost_usd))
        .where(CostEvent.created_at >= since).group_by(func.date(CostEvent.created_at))
        .order_by(func.date(CostEvent.created_at))).all()}
    n_rec = db.scalar(select(func.count(Recording.id)).where(Recording.upload_date >= since)) or 0
    n_clips = db.scalar(select(func.count(Clip.id)).where(Clip.created_at >= since,
                                                         Clip.status.in_(["pending_review", "approved", "published"]))) or 0
    minutes = db.scalar(select(func.coalesce(func.sum(Recording.duration), 0.0)).where(Recording.upload_date >= since)) or 0
    runs = db.execute(select(ProcessingRun.started_at, ProcessingRun.finished_at)
                      .where(ProcessingRun.started_at >= since, ProcessingRun.finished_at.is_not(None))).all()
    proc_seconds = sum((f - s).total_seconds() for s, f in runs)
    storage_gb = (db.scalar(select(func.coalesce(func.sum(Recording.file_size), 0))
                            .where(Recording.file_deleted_at.is_(None))) or 0) / 1024 ** 3
    return {
        "period_days": days,
        "total_usd": round(total, 4),
        "monthly_projection_usd": round(total / max(days, 1) * 30, 2),
        "per_recording_usd": round(total / n_rec, 4) if n_rec else None,
        "per_final_video_usd": round(total / n_clips, 4) if n_clips else None,
        "by_service": by_service,
        "by_day": by_day,
        "recordings": n_rec,
        "final_videos": n_clips,
        "source_minutes": round(minutes / 60, 1),
        "processing_hours": round(proc_seconds / 3600, 3),
        "originals_storage_gb": round(storage_gb, 3),
        "note": "Costos ESTIMADOS con tarifas de config/costs.yaml; compáralos con las facturas reales.",
    }
