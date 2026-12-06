"""Eliminación de archivos vencidos en R2. Los datos editoriales y métricas se conservan siempre."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import retention_config
from app.database.models import Clip, PublishingJob, Recording
from app.services import audit
from app.services.storage import get_storage

PENDING = ["waiting", "in_progress", "submitted", "ready"]


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _has_pending_jobs(db: Session, clip_ids: list) -> bool:
    if not clip_ids:
        return False
    return db.scalar(select(PublishingJob.id).where(PublishingJob.clip_id.in_(clip_ids),
                                                    PublishingJob.publishing_status.in_(PENDING)).limit(1)) is not None


def cleanup(db: Session, now: datetime | None = None, dry_run: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    cfg = retention_config()
    storage = get_storage()
    deleted = {"recordings": [], "clips": []}

    for rec in db.scalars(select(Recording).where(Recording.file_deleted_at.is_(None),
                                                  Recording.retention_until.is_not(None))):
        if aware(rec.retention_until) > now:
            continue
        clip_ids = [c.id for c in rec.clips]
        if _has_pending_jobs(db, clip_ids):
            continue
        if not dry_run and rec.storage_key:
            storage.delete(rec.storage_key)
            rec.file_deleted_at = now
            audit.log(db, "file_deleted", "recording", rec.id, {"key": rec.storage_key})
        deleted["recordings"].append(str(rec.id))

    limit = timedelta(days=int(cfg.get("rendered_days", 14)))
    for clip in db.scalars(select(Clip).where(Clip.file_deleted_at.is_(None), Clip.storage_key.is_not(None))):
        if aware(clip.created_at) + limit > now:
            continue
        if cfg.get("keep_while_pending_publication", True) and _has_pending_jobs(db, [clip.id]):
            continue
        if clip.status in ("pending_review", "approved"):
            continue  # nunca borrar algo que aún espera decisión o publicación
        if not dry_run:
            storage.delete(clip.storage_key)
            if clip.thumbnail_key:
                storage.delete(clip.thumbnail_key)
            clip.file_deleted_at = now
            audit.log(db, "file_deleted", "clip", clip.id, {"key": clip.storage_key})
        deleted["clips"].append(str(clip.id))
    db.flush()
    return deleted
