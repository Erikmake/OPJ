"""Registro de acciones sensibles (aprobaciones, publicaciones, borrados)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.database.models import AuditEvent

_SECRET_HINTS = ("token", "secret", "password", "authorization")


def _scrub(details: dict | None) -> dict | None:
    if not details:
        return details
    return {k: ("***" if any(h in k.lower() for h in _SECRET_HINTS) else v) for k, v in details.items()}


def log(db: Session, action: str, entity: str, entity_id: object | None = None, details: dict | None = None) -> None:
    db.add(AuditEvent(action=action, entity=entity, entity_id=str(entity_id) if entity_id else None,
                      details=_scrub(details)))
