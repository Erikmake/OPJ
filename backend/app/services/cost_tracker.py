"""Registro de costos estimados por etapa (las tarifas están en config/costs.yaml)."""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import costs_config
from app.database.models import CostEvent


def record(db: Session, service: str, operation: str, quantity: float, unit: str, usd: float, *,
           recording_id: uuid.UUID | None = None, clip_id: uuid.UUID | None = None,
           account_id: uuid.UUID | None = None) -> CostEvent:
    ev = CostEvent(service=service, operation=operation, quantity=quantity, unit=unit,
                   estimated_cost_usd=round(usd, 6), recording_id=recording_id, clip_id=clip_id,
                   account_id=account_id)
    db.add(ev)
    return ev


def compute_seconds(db: Session, operation: str, seconds: float, **ids) -> CostEvent:
    rate = float(costs_config().get("compute", {}).get("usd_per_cpu_hour", 0.0))
    return record(db, "compute", operation, seconds, "cpu_seconds", seconds / 3600 * rate, **ids)


def llm_tokens(db: Session, usage: dict, **ids) -> list[CostEvent]:
    if not usage:
        return []
    prices = costs_config().get("llm", {}).get(usage.get("model", ""), {})
    inp, out = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
    return [
        record(db, "llm", f"{usage.get('model')}:input", inp, "tokens", inp / 1e6 * prices.get("input", 0), **ids),
        record(db, "llm", f"{usage.get('model')}:output", out, "tokens", out / 1e6 * prices.get("output", 0), **ids),
    ]


def storage_gb_days(db: Session, operation: str, size_bytes: int, days: float, **ids) -> CostEvent:
    rate = float(costs_config().get("storage", {}).get("r2_usd_per_gb_month", 0.015))
    gb = size_bytes / 1024 ** 3
    return record(db, "storage", operation, gb * days, "gb_days", gb * rate * days / 30, **ids)
