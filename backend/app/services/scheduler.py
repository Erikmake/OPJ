"""Calendario: propone horarios por cuenta respetando separación, máximo diario y rendimiento histórico."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import publishing_config
from app.database.models import Account, MetricSnapshot, Publication, PublishingJob

MIN_HISTORY = 8  # publicaciones mínimas antes de ordenar horarios por rendimiento


def _hour_performance(db: Session, account: Account) -> dict[int, float]:
    """Rendimiento relativo (vistas / mediana de la cuenta) por hora local de publicación."""
    tz = ZoneInfo(account.timezone or publishing_config().get("timezone", "America/Santiago"))
    rows = db.execute(
        select(Publication.published_at, MetricSnapshot.views)
        .join(MetricSnapshot, MetricSnapshot.publication_id == Publication.id)
        .where(Publication.account_id == account.id, MetricSnapshot.checkpoint == "72h",
               MetricSnapshot.views.is_not(None))
    ).all()
    if len(rows) < MIN_HISTORY:
        return {}
    med = statistics.median(v for _, v in rows) or 1
    by_hour: dict[int, list[float]] = defaultdict(list)
    for published_at, views in rows:
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        by_hour[published_at.astimezone(tz).hour].append(views / med)
    return {h: statistics.median(v) for h, v in by_hour.items() if len(v) >= 2}


def suggest_slots(db: Session, account: Account, count: int = 1, now: datetime | None = None,
                  days_ahead: int = 7) -> list[datetime]:
    cfg = publishing_config()
    tz = ZoneInfo(account.timezone or cfg.get("timezone", "America/Santiago"))
    now = now or datetime.now(timezone.utc)
    gap = timedelta(minutes=int(cfg.get("min_gap_minutes", 120)))
    per_day = int(cfg.get("max_posts_per_day", 3))
    taken = [
        (j.scheduled_at if j.scheduled_at.tzinfo else j.scheduled_at.replace(tzinfo=timezone.utc))
        for j in db.scalars(select(PublishingJob).where(
            PublishingJob.account_id == account.id,
            PublishingJob.publishing_status.in_(["waiting", "in_progress", "submitted", "ready", "published"]),
            PublishingJob.scheduled_at >= now - timedelta(days=1)))
    ]
    perf = _hour_performance(db, account)
    slot_times = [time.fromisoformat(s) for s in cfg.get("default_slots", ["13:00", "19:30"])]
    chosen: list[datetime] = []
    local_today = now.astimezone(tz).date()
    for d in range(days_ahead + 1):
        day = local_today + timedelta(days=d)
        # Con historial suficiente, los mejores horarios de la cuenta van primero dentro de cada día
        ordered = sorted(slot_times, key=lambda t: -perf.get(t.hour, 1.0)) if perf else slot_times
        for st in ordered:
            cand = datetime.combine(day, st, tzinfo=tz).astimezone(timezone.utc)
            if cand <= now + timedelta(minutes=15):
                continue
            same_day = [t for t in taken + chosen if t.astimezone(tz).date() == day]
            if len(same_day) >= per_day:
                break
            if any(abs(cand - t) < gap for t in taken + chosen):
                continue
            chosen.append(cand)
            if len(chosen) >= count:
                return chosen
    return chosen
