"""Revisor de cumplimiento: revisa un clip antes de aprobarlo.

Tres controles:
1. Contenido: reglas de palabras de config/compliance.yaml sobre lo que se dice en el video (texto y gancho), sus gráficos
   y sobre los textos de publicación de cada plataforma. Avisa si hay voz clonada con IA.
2. Duplicados: un mismo clip va a una sola cuenta por plataforma (config/publishing.yaml).
3. Estado de la cuenta: incidentes anotados (suspensión, restricción, videos bajados).

Es un filtro, no un abogado: avisa ante la duda y la decisión final es de la persona.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import compliance_config, publishing_config, video_config
from app.database.models import Account, AccountIncident, Clip, PublishingJob, Script
from app.services import voice_clone

BLOCK, WARN = "bloqueo", "advertencia"
INCIDENT_KINDS = ("advertencia", "video_bajado", "restriccion", "suspension", "alcance_bajo")
# Trabajos que ya no ocupan la cuenta de esa plataforma (se puede aprobar el clip en otra cuenta)
_FREE_STATES = ("cancelled", "failed")


@dataclass
class Finding:
    rule: str
    severity: str
    message: str
    where: str = ""
    match: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@lru_cache
def _rules() -> list[tuple[dict, re.Pattern]]:
    out = []
    for r in compliance_config().get("rules", []) or []:
        flags = 0 if r.get("case_sensitive") else re.IGNORECASE
        out.append((r, re.compile(r["pattern"], flags)))
    return out


def check_text(text: str, where: str = "") -> list[Finding]:
    found = []
    for rule, rx in _rules():
        m = rx.search(text or "")
        if m:
            found.append(Finding(rule["id"], rule.get("severity", WARN), rule.get("message", ""), where,
                                 m.group(0).strip()[:80]))
    return found


def _latest_scripts(db: Session, clip_id: uuid.UUID, platforms: set[str]) -> dict[str, Script]:
    out = {}
    for platform in platforms:
        s = db.scalar(select(Script).where(Script.clip_id == clip_id, Script.platform == platform)
                      .order_by(Script.version.desc()))
        if s:
            out[platform] = s
    return out


def check_content(db: Session, clip: Clip, platforms: set[str] | None = None) -> list[Finding]:
    platforms = platforms or {"tiktok", "instagram"}
    findings = check_text(clip.selected_text, "lo que se dice") + check_text(clip.hook or "", "gancho")
    overlay = (clip.qc_report or {}).get("hook_overlay") or {}
    if isinstance(overlay, dict):
        findings += check_text(" ".join(str(overlay.get(k) or "") for k in ("kicker", "text")), "gancho en pantalla")
    for shown in (clip.qc_report or {}).get("screen_texts") or []:
        findings += check_text(shown, "gráficos en pantalla")
    for platform, s in _latest_scripts(db, clip.id, platforms).items():
        caption = "\n".join([s.title or "", s.description or "", " ".join(s.hashtags or [])])
        findings += check_text(caption, f"texto de {platform}")
    if voice_clone.in_report(clip.qc_report):
        findings.append(Finding("voz_ia", WARN, "Tiene voz clonada con IA: al publicar, activa la etiqueta de contenido "
                                "generado con IA de la plataforma.", "audio", "voz clonada"))
    if (video_config().get("music") or {}).get("enabled"):
        findings.append(Finding("musica", WARN, "La música automática está activa: confirma que la pista tenga "
                                "licencia para uso comercial en redes.", "música"))
    # Una regla repetida en varios lugares se informa una vez por lugar; nada más.
    seen, unique = set(), []
    for f in findings:
        if (f.rule, f.where) not in seen:
            seen.add((f.rule, f.where))
            unique.append(f)
    return unique


def check_accounts(db: Session, clip: Clip, accounts: list[Account]) -> list[Finding]:
    cfg = compliance_config()
    findings: list[Finding] = []
    if publishing_config().get("one_account_per_platform_per_clip", True):
        by_platform: dict[str, list[str]] = {}
        for a in accounts:
            by_platform.setdefault(a.platform, []).append(a.account_name)
        for platform, names in by_platform.items():
            if len(names) > 1:
                findings.append(Finding("duplicado", BLOCK, f"El mismo clip va a {len(names)} cuentas de {platform} "
                                        f"({', '.join(names)}). Cada cuenta lleva clips distintos.", platform))
        ids = {a.id for a in accounts}
        others = db.execute(select(PublishingJob, Account).join(Account, Account.id == PublishingJob.account_id)
                            .where(PublishingJob.clip_id == clip.id,
                                   PublishingJob.publishing_status.not_in(_FREE_STATES))).all()
        for job, acc in others:
            if acc.id not in ids and acc.platform in by_platform:
                findings.append(Finding("duplicado", BLOCK, f"Este clip ya está aprobado o publicado en la cuenta "
                                        f"{acc.account_name} de {acc.platform}.", acc.platform))
    now = datetime.now(timezone.utc)
    recent = now - timedelta(days=int(cfg.get("warning_incident_days", 30)))
    blocking = set(cfg.get("blocking_incidents", ["suspension", "restriccion"]))
    warning = set(cfg.get("warning_incidents", ["advertencia", "video_bajado", "alcance_bajo"]))
    for a in accounts:
        for inc in db.scalars(select(AccountIncident).where(AccountIncident.account_id == a.id,
                                                            AccountIncident.resolved_at.is_(None))):
            when = inc.occurred_at if inc.occurred_at.tzinfo else inc.occurred_at.replace(tzinfo=timezone.utc)
            if inc.kind in blocking:
                findings.append(Finding("cuenta_" + inc.kind, BLOCK, f"La cuenta {a.account_name} tiene una "
                                        f"{inc.kind} sin resolver: {inc.detail}".strip(), a.account_name))
            elif inc.kind in warning and when >= recent:
                findings.append(Finding("cuenta_" + inc.kind, WARN, f"La cuenta {a.account_name} tuvo "
                                        f"{inc.kind.replace('_', ' ')} el {when:%d-%m}: {inc.detail}".strip(),
                                        a.account_name))
    return findings


def review(db: Session, clip: Clip, accounts: list[Account]) -> list[Finding]:
    return check_content(db, clip, {a.platform for a in accounts} or None) + check_accounts(db, clip, accounts)


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.severity == BLOCK]


def add_incident(db: Session, account: Account, kind: str, detail: str = "", clip_id: uuid.UUID | None = None,
                 occurred_at: datetime | None = None) -> AccountIncident:
    if kind not in INCIDENT_KINDS:
        raise ValueError(f"Tipo inválido. Usa: {', '.join(INCIDENT_KINDS)}")
    inc = AccountIncident(account_id=account.id, kind=kind, detail=detail, clip_id=clip_id,
                          occurred_at=occurred_at or datetime.now(timezone.utc))
    db.add(inc)
    db.flush()
    return inc
