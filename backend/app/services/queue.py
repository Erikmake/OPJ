"""Cola de trabajos sobre la propia base de datos.

En PostgreSQL usa `SELECT ... FOR UPDATE SKIP LOCKED`, lo que permite varios trabajadores
sin Redis. Para 5–50 videos diarios es más que suficiente y elimina un servicio pagado.
"""
from __future__ import annotations

import traceback
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Job

STALE_LOCK = timedelta(hours=2)


def enqueue(
    db: Session,
    kind: str,
    payload: dict,
    *,
    dedupe_key: str | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 3,
) -> Job | None:
    """Encola un trabajo. Con `dedupe_key` no se duplica aunque se llame dos veces."""
    if dedupe_key:
        existing = db.scalar(select(Job).where(Job.dedupe_key == dedupe_key))
        if existing:
            return existing
    job = Job(
        kind=kind,
        payload=payload,
        dedupe_key=dedupe_key,
        run_after=run_after or datetime.now(timezone.utc),
        max_attempts=max_attempts,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return db.scalar(select(Job).where(Job.dedupe_key == dedupe_key))
    return job


def claim_next(db: Session, kinds: list[str] | None = None) -> Job | None:
    now = datetime.now(timezone.utc)
    stmt = (
        select(Job)
        .where(
            ((Job.status == "queued") & (Job.run_after <= now))
            | ((Job.status == "running") & (Job.locked_at < now - STALE_LOCK))
        )
        .order_by(Job.run_after)
        .limit(1)
    )
    if kinds:
        stmt = stmt.where(Job.kind.in_(kinds))
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalar(stmt)
    if job is None:
        return None
    job.status = "running"
    job.locked_at = now
    job.attempts += 1
    db.commit()
    return job


def run_one(db: Session, handlers: dict[str, Callable[[Session, dict], None]], kinds: list[str] | None = None) -> Job | None:
    """Toma un trabajo, lo ejecuta y registra el resultado. Devuelve el trabajo o None si no había."""
    job = claim_next(db, kinds or list(handlers))
    if job is None:
        return None
    job_id: uuid.UUID = job.id
    try:
        handlers[job.kind](db, dict(job.payload or {}))
        db.commit()
        job = db.get(Job, job_id)
        job.status = "done"
        job.last_error = None
        db.commit()
    except Exception as exc:  # noqa: BLE001 - registrar cualquier fallo del trabajo
        db.rollback()
        job = db.get(Job, job_id)
        job.last_error = f"{exc}\n{traceback.format_exc(limit=5)}"[:4000]
        if job.attempts >= job.max_attempts:
            job.status = "failed"
        else:
            job.status = "queued"
            job.run_after = datetime.now(timezone.utc) + timedelta(minutes=2 ** job.attempts)
        db.commit()
    return job


def drain(db: Session, handlers: dict[str, Callable[[Session, dict], None]], max_jobs: int = 100) -> int:
    """Ejecuta trabajos hasta vaciar la cola (útil en pruebas y en el modo `--once`)."""
    n = 0
    while n < max_jobs and run_one(db, handlers) is not None:
        n += 1
    return n
