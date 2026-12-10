"""Conversión de modelos a JSON para la API."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.database.models import Clip, PublishingJob, Recording
from app.services.publishing import latest_script
from app.services.storage import get_storage


def recording_out(r: Recording) -> dict:
    return {
        "id": str(r.id), "original_filename": r.original_filename, "status": r.status, "duration": r.duration,
        "file_size": r.file_size, "upload_date": r.upload_date.isoformat(), "error_message": r.error_message,
        "retention_until": r.retention_until.isoformat() if r.retention_until else None,
        "file_available": r.file_deleted_at is None,
    }


def clip_out(db: Session, c: Clip, with_urls: bool = True) -> dict:
    scripts = {}
    for platform in ("tiktok", "instagram"):
        s = latest_script(db, c.id, platform)
        if s:
            scripts[platform] = {"id": str(s.id), "title": s.title, "description": s.description,
                                 "hashtags": s.hashtags, "version": s.version, "edited_by_human": s.edited_by_human}
    available = c.storage_key and c.file_deleted_at is None
    storage = get_storage() if with_urls and available else None
    return {
        "id": str(c.id), "recording_id": str(c.recording_id), "status": c.status, "director": c.director,
        "start_time": c.start_time, "end_time": c.end_time, "duration": c.duration, "hook": c.hook,
        "hook_type": c.hook_type, "narrative_structure": c.narrative_structure, "topic": c.topic,
        "selected_text": c.selected_text, "qc_report": c.qc_report, "scripts": scripts,
        "video_url": storage.presign_get(c.storage_key) if storage else None,
        "thumbnail_url": storage.presign_get(c.thumbnail_key) if storage and c.thumbnail_key else None,
        "created_at": c.created_at.isoformat(),
    }


def job_out(j: PublishingJob) -> dict:
    return {
        "id": str(j.id), "clip_id": str(j.clip_id), "account_id": str(j.account_id),
        "scheduled_at": j.scheduled_at.isoformat(), "approval_status": j.approval_status,
        "publishing_status": j.publishing_status, "retry_count": j.retry_count, "error_message": j.error_message,
        "privacy_level": j.privacy_level, "tracking_code": j.tracking_code,
    }
