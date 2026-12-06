"""Cuentas de destino (TikTok / Instagram)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.database.models import Account, OAuthCredential
from app.services import audit
from app.services.scheduler import suggest_slots

METHODS = ("assisted", "api")

router = APIRouter(prefix="/api/accounts", tags=["accounts"], dependencies=[Admin])


class AccountIn(BaseModel):
    platform: str
    account_name: str
    platform_account_id: str | None = None
    timezone: str = "America/Santiago"
    publish_method: str = "assisted"


class AccountPatch(BaseModel):
    enabled: bool | None = None
    auto_publish_enabled: bool | None = None
    account_name: str | None = None
    publish_method: str | None = None


def account_out(db: Session, a: Account) -> dict:
    connected = db.scalar(select(OAuthCredential.id).where(OAuthCredential.account_id == a.id)) is not None
    return {"id": str(a.id), "platform": a.platform, "account_name": a.account_name,
            "platform_account_id": a.platform_account_id, "enabled": a.enabled,
            "auto_publish_enabled": a.auto_publish_enabled, "timezone": a.timezone,
            "publish_method": a.publish_method, "oauth_connected": connected}


@router.get("")
def list_accounts(db: Session = Depends(get_db)) -> list[dict]:
    return [account_out(db, a) for a in db.scalars(select(Account).order_by(Account.platform, Account.account_name))]


@router.post("")
def create_account(body: AccountIn, db: Session = Depends(get_db)) -> dict:
    if body.platform not in ("tiktok", "instagram"):
        raise HTTPException(400, "Plataforma debe ser tiktok o instagram")
    if body.publish_method not in METHODS:
        raise HTTPException(400, "publish_method debe ser assisted o api")
    acc = Account(platform=body.platform, account_name=body.account_name, publish_method=body.publish_method,
                  platform_account_id=body.platform_account_id, timezone=body.timezone)
    db.add(acc)
    db.flush()
    audit.log(db, "account_created", "account", acc.id, {"platform": acc.platform, "name": acc.account_name})
    db.commit()
    return account_out(db, acc)


@router.patch("/{aid}")
def patch_account(aid: uuid.UUID, body: AccountPatch, db: Session = Depends(get_db)) -> dict:
    acc = db.get(Account, aid)
    if acc is None:
        raise HTTPException(404)
    if body.publish_method is not None and body.publish_method not in METHODS:
        raise HTTPException(400, "publish_method debe ser assisted o api")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(acc, field, value)
    audit.log(db, "account_updated", "account", acc.id, body.model_dump(exclude_none=True))
    db.commit()
    return account_out(db, acc)


@router.get("/{aid}/suggest-slots")
def slots(aid: uuid.UUID, count: int = 3, db: Session = Depends(get_db)) -> list[str]:
    acc = db.get(Account, aid)
    if acc is None:
        raise HTTPException(404)
    return [s.isoformat() for s in suggest_slots(db, acc, min(count, 20))]
