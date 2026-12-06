"""Aprendizaje: patrones detectados y propuestas para los directores."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.database.models import CreativeRule
from app.services import audit
from app.services.learning import recommendations, run_learning

router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[Admin])

VALID = {"observacion_preliminar", "patron_repetido", "hipotesis_en_evaluacion", "regla_validada", "descartada"}


def rule_out(r: CreativeRule) -> dict:
    return {"id": str(r.id), "category": r.category, "rule": r.rule, "status": r.status, "confidence": r.confidence,
            "sample_size": r.sample_size, "evidence": r.evidence, "updated_at": r.updated_at.isoformat()}


@router.post("/learn")
def learn(db: Session = Depends(get_db)) -> dict:
    rules = run_learning(db)
    db.commit()
    return {"updated": len(rules), "recommendations": recommendations(db)}


@router.get("/rules")
def rules(db: Session = Depends(get_db)) -> list[dict]:
    return [rule_out(r) for r in db.scalars(select(CreativeRule).order_by(CreativeRule.category, CreativeRule.rule))]


class RulePatch(BaseModel):
    status: str


@router.patch("/rules/{rid}")
def set_rule_status(rid: uuid.UUID, body: RulePatch, db: Session = Depends(get_db)) -> dict:
    """Validar o descartar una regla es una decisión humana (idealmente tras un experimento)."""
    if body.status not in VALID:
        raise HTTPException(400, f"Estado inválido. Usa: {', '.join(sorted(VALID))}")
    rule = db.get(CreativeRule, rid)
    if rule is None:
        raise HTTPException(404)
    rule.status = body.status
    audit.log(db, "rule_status_changed", "creative_rule", rule.id, {"status": body.status})
    db.commit()
    return rule_out(rule)
