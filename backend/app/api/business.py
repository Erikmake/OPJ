"""Después del video: consultas y ventas, fichas del guionista, incidentes de cuentas y reporte de mezcla."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.database.models import Account, AccountIncident, Clip, Lead
from app.services import business, compliance

router = APIRouter(prefix="/api", tags=["business"], dependencies=[Admin])


def lead_out(lead: Lead) -> dict:
    return {"id": str(lead.id), "clip_id": str(lead.clip_id) if lead.clip_id else None,
            "account_id": str(lead.account_id) if lead.account_id else None, "tracking_code": lead.tracking_code,
            "channel": lead.channel, "status": lead.status, "product": lead.product, "amount_clp": lead.amount_clp,
            "note": lead.note, "received_at": lead.received_at.isoformat()}


class LeadIn(BaseModel):
    code: str | None = None
    clip_id: uuid.UUID | None = None
    status: str = "consulta"
    product: str | None = None
    amount_clp: int | None = None
    channel: str = "whatsapp"
    note: str = ""
    received_at: datetime | None = None


class LeadPatch(BaseModel):
    status: str | None = None
    amount_clp: int | None = None
    product: str | None = None


class CardsIn(BaseModel):
    fichas: list[dict]


class CardLinkIn(BaseModel):
    code: str


class IncidentIn(BaseModel):
    kind: str
    detail: str = ""
    clip_id: uuid.UUID | None = None
    occurred_at: datetime | None = None


@router.get("/report/mix")
def report_mix(days: int = 7, db: Session = Depends(get_db)) -> dict:
    return business.mix_report(db, days=days)


@router.post("/leads")
def create_lead(body: LeadIn, db: Session = Depends(get_db)) -> dict:
    if not body.code and not body.clip_id:
        raise HTTPException(400, "Indica el código del video o el clip")
    try:
        lead = business.record_lead(db, code=body.code, clip_id=body.clip_id, status=body.status, product=body.product,
                                    amount_clp=body.amount_clp, channel=body.channel, note=body.note,
                                    received_at=body.received_at)
    except business.BusinessError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return lead_out(lead)


@router.get("/leads")
def list_leads(db: Session = Depends(get_db)) -> list[dict]:
    return [lead_out(x) for x in db.scalars(select(Lead).order_by(Lead.received_at.desc()).limit(500))]


@router.patch("/leads/{lid}")
def patch_lead(lid: uuid.UUID, body: LeadPatch, db: Session = Depends(get_db)) -> dict:
    lead = db.get(Lead, lid)
    if lead is None:
        raise HTTPException(404)
    try:
        business.update_lead(db, lead, status=body.status, amount_clp=body.amount_clp, product=body.product)
    except business.BusinessError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return lead_out(lead)


@router.post("/cards")
def load_cards(body: CardsIn, db: Session = Depends(get_db)) -> dict:
    try:
        new, updated = business.load_cards(db, body.fichas)
    except business.BusinessError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"new": new, "updated": updated}


@router.get("/cards/performance")
def cards_performance(db: Session = Depends(get_db)) -> dict:
    return {"fichas": business.card_performance(db), "historias": business.story_performance(db)}


@router.post("/clips/{cid}/card")
def link_card(cid: uuid.UUID, body: CardLinkIn, db: Session = Depends(get_db)) -> dict:
    clip = db.get(Clip, cid)
    if clip is None:
        raise HTTPException(404, "Clip inexistente")
    try:
        card = business.link_card(db, clip, body.code)
    except business.BusinessError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return {"clip_id": str(clip.id), "card": card.code}


def incident_out(i: AccountIncident) -> dict:
    return {"id": str(i.id), "account_id": str(i.account_id), "kind": i.kind, "detail": i.detail,
            "occurred_at": i.occurred_at.isoformat(), "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None}


@router.post("/accounts/{aid}/incidents")
def add_incident(aid: uuid.UUID, body: IncidentIn, db: Session = Depends(get_db)) -> dict:
    acc = db.get(Account, aid)
    if acc is None:
        raise HTTPException(404, "Cuenta inexistente")
    try:
        inc = compliance.add_incident(db, acc, body.kind, body.detail, body.clip_id, body.occurred_at)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return incident_out(inc)


@router.get("/accounts/{aid}/incidents")
def list_incidents(aid: uuid.UUID, db: Session = Depends(get_db)) -> list[dict]:
    return [incident_out(i) for i in db.scalars(select(AccountIncident).where(AccountIncident.account_id == aid)
                                                .order_by(AccountIncident.occurred_at.desc()))]


@router.post("/incidents/{iid}/resolve")
def resolve_incident(iid: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    inc = db.get(AccountIncident, iid)
    if inc is None:
        raise HTTPException(404)
    inc.resolved_at = datetime.now(timezone.utc)
    db.commit()
    return incident_out(inc)
