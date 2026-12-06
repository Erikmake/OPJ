"""Recolección de métricas: cada medición (24 h, 72 h, 7 d) es una fila nueva, nunca se sobrescribe."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Account, MetricSnapshot, Publication
from app.integrations import get_publisher
from app.services.publishing import _account_token

FIELDS = ("views", "likes", "comments", "shares", "saves", "reach", "impressions",
          "average_watch_time", "completion_rate", "followers_gained")


def collect_metrics(db: Session, payload: dict) -> MetricSnapshot | None:
    pub = db.get(Publication, uuid.UUID(payload["publication_id"]))
    checkpoint = payload.get("checkpoint", "manual")
    if pub is None:
        return None
    if checkpoint != "manual":
        existing = db.scalar(select(MetricSnapshot).where(MetricSnapshot.publication_id == pub.id,
                                                          MetricSnapshot.checkpoint == checkpoint))
        if existing:
            return existing
    account = db.get(Account, pub.account_id)
    publisher = get_publisher(pub.platform)
    if pub.simulated and not publisher.simulated:
        from app.integrations.simulated import SimulatedPublisher

        publisher = SimulatedPublisher(pub.platform)
    if not pub.platform_post_id and not publisher.simulated:
        return None  # publicada a mano sin id de la plataforma: las métricas se ingresan en el panel
    token = None if publisher.simulated else _account_token(db, account)
    m = publisher.fetch_metrics(token, pub.platform_post_id or f"manual-{pub.id}", seed=checkpoint)
    snap = MetricSnapshot(publication_id=pub.id, checkpoint=None if checkpoint == "manual" else checkpoint,
                          raw_metrics_json=m.raw, **{f: getattr(m, f) for f in FIELDS})
    db.add(snap)
    db.flush()
    return snap


def record_manual_metrics(db: Session, pub: Publication, checkpoint: str, values: dict) -> MetricSnapshot:
    """Métricas copiadas a mano desde la app (modo asistido). Una medición por hito; nunca se sobrescribe."""
    cp = None if checkpoint == "manual" else checkpoint
    if cp is not None and db.scalar(select(MetricSnapshot).where(MetricSnapshot.publication_id == pub.id,
                                                                  MetricSnapshot.checkpoint == cp)):
        raise ValueError(f"Ya existe la medición «{cp}» para esta publicación")
    snap = MetricSnapshot(publication_id=pub.id, checkpoint=cp, raw_metrics_json={"source": "manual"},
                          **{f: values.get(f) for f in FIELDS})
    db.add(snap)
    db.flush()
    return snap
