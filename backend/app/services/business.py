"""Lo que pasa después del video: consultas, ventas, fichas del guionista y la mezcla de temas.

- Consultas (leads): se anotan con el código de seguimiento del video («L7K2Q») o con el id del clip.
- Fichas: el guionista las escribe antes de grabar; el plan editorial o `fichas vincular` las une al clip.
- Reporte: mezcla de temas publicada frente a la meta de la línea editorial, consultas y ventas por tema.
"""
from __future__ import annotations

import json
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Account,
    AccountIncident,
    Clip,
    Lead,
    MetricSnapshot,
    Publication,
    PublishingJob,
    ScriptCard,
)
from app.services import audit
from app.services.topics import OTHER, product_for_topic, topic_for_director, topic_name, topics

LEAD_STATUSES = ("consulta", "cliente", "perdido")


class BusinessError(ValueError):
    pass


# --------------------------------------------------------------------------- consultas y ventas
def record_lead(db: Session, *, code: str | None = None, clip_id: uuid.UUID | None = None, status: str = "consulta",
                product: str | None = None, amount_clp: int | None = None, channel: str = "whatsapp",
                note: str = "", received_at: datetime | None = None) -> Lead:
    """Anota una consulta (o una venta) y la une al video del que vino."""
    if status not in LEAD_STATUSES:
        raise BusinessError(f"Estado inválido. Usa: {', '.join(LEAD_STATUSES)}")
    job = None
    if code:
        job = db.scalar(select(PublishingJob).where(PublishingJob.tracking_code == code.strip().upper()))
        if job is None:
            raise BusinessError(f"No hay ningún video con el código {code}")
        clip_id = job.clip_id
    clip = db.get(Clip, clip_id) if clip_id else None
    if clip_id and clip is None:
        raise BusinessError(f"Clip {clip_id} inexistente")
    if product is None and clip is not None:
        product = product_for_topic(topic_for_director(clip.director))
    lead = Lead(publishing_job_id=job.id if job else None, clip_id=clip.id if clip else None,
                account_id=job.account_id if job else None, tracking_code=job.tracking_code if job else None,
                channel=channel, status=status, product=product, amount_clp=amount_clp, note=note,
                received_at=received_at or datetime.now(timezone.utc))
    db.add(lead)
    db.flush()
    audit.log(db, "lead_recorded", "lead", lead.id, {"status": status, "code": lead.tracking_code})
    return lead


def update_lead(db: Session, lead: Lead, *, status: str | None = None, amount_clp: int | None = None,
                product: str | None = None) -> Lead:
    if status is not None:
        if status not in LEAD_STATUSES:
            raise BusinessError(f"Estado inválido. Usa: {', '.join(LEAD_STATUSES)}")
        lead.status = status
    if amount_clp is not None:
        lead.amount_clp = amount_clp
    if product is not None:
        lead.product = product
    audit.log(db, "lead_updated", "lead", lead.id, {"status": lead.status})
    return lead


# --------------------------------------------------------------------------- fichas del guionista
def load_cards(db: Session, items: list[dict]) -> tuple[int, int]:
    """Carga o actualiza fichas (JSON que escribe el guionista). Devuelve (nuevas, actualizadas)."""
    valid = set(topics()) | {OTHER}
    new = updated = 0
    for it in items:
        code = str(it.get("code") or "").strip()
        if not code or not it.get("hook"):
            raise BusinessError("Cada ficha necesita `code` y `hook`")
        topic = it.get("topic") or OTHER
        if topic not in valid:
            raise BusinessError(f"Ficha {code}: tema «{topic}» no existe. Usa: {', '.join(sorted(valid))}")
        card = db.scalar(select(ScriptCard).where(ScriptCard.code == code))
        if card is None:
            card = ScriptCard(code=code)
            db.add(card)
            new += 1
        else:
            updated += 1
        card.session_date = it.get("session_date") or card.session_date
        card.topic, card.hook = topic, it["hook"]
        card.alt_hook = it.get("alt_hook") or card.alt_hook
        card.points = list(it.get("points") or card.points or [])
        card.story_ref = it.get("story_ref") or card.story_ref
        card.closing = it.get("closing") or card.closing
    db.flush()
    return new, updated


def load_cards_file(db: Session, path: str | Path) -> tuple[int, int]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return load_cards(db, data["fichas"] if isinstance(data, dict) else data)


def link_card(db: Session, clip: Clip, code: str) -> ScriptCard:
    card = db.scalar(select(ScriptCard).where(ScriptCard.code == code.strip()))
    if card is None:
        raise BusinessError(f"No existe la ficha {code}")
    clip.script_card_id = card.id
    card.status = "recorded"
    audit.log(db, "card_linked", "clip", clip.id, {"card": card.code})
    return card


# --------------------------------------------------------------------------- métricas comunes
def _latest_views(db: Session, publication_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Vistas de la medición más reciente de cada publicación."""
    if not publication_ids:
        return {}
    out: dict[uuid.UUID, tuple[datetime, int]] = {}
    for snap in db.scalars(select(MetricSnapshot).where(MetricSnapshot.publication_id.in_(publication_ids),
                                                        MetricSnapshot.views.is_not(None))):
        prev = out.get(snap.publication_id)
        if prev is None or snap.captured_at > prev[0]:
            out[snap.publication_id] = (snap.captured_at, snap.views)
    return {k: v for k, (_, v) in out.items()}


def _lead_stats(leads: list[Lead]) -> dict:
    clients = [lead for lead in leads if lead.status == "cliente"]
    return {"consultas": len(leads), "clientes": len(clients),
            "ventas_clp": sum(lead.amount_clp or 0 for lead in clients)}


def card_performance(db: Session) -> list[dict]:
    """Rendimiento por ficha: publicaciones, vistas, consultas y ventas. Lo lee el guionista."""
    rows = []
    for card in db.scalars(select(ScriptCard).order_by(ScriptCard.created_at)):
        clip_ids = list(db.scalars(select(Clip.id).where(Clip.script_card_id == card.id)))
        pubs = list(db.scalars(select(Publication).where(Publication.clip_id.in_(clip_ids)))) if clip_ids else []
        views = list(_latest_views(db, [p.id for p in pubs]).values())
        leads = list(db.scalars(select(Lead).where(Lead.clip_id.in_(clip_ids)))) if clip_ids else []
        rows.append({"code": card.code, "topic": card.topic, "story_ref": card.story_ref, "hook": card.hook,
                     "status": card.status, "clips": len(clip_ids), "publications": len(pubs),
                     "median_views": statistics.median(views) if views else None, **_lead_stats(leads)})
    return rows


def story_performance(db: Session) -> list[dict]:
    """Lo mismo agrupado por historia del banco: qué historias traen consultas."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in card_performance(db):
        if row["publications"]:
            groups[row["story_ref"] or "(sin historia)"].append(row)
    out = []
    for story, items in groups.items():
        views = [r["median_views"] for r in items if r["median_views"] is not None]
        out.append({"story_ref": story, "fichas": len(items), "publications": sum(r["publications"] for r in items),
                    "median_views": statistics.median(views) if views else None,
                    "consultas": sum(r["consultas"] for r in items), "clientes": sum(r["clientes"] for r in items)})
    return sorted(out, key=lambda r: (-r["consultas"], -(r["median_views"] or 0)))


# --------------------------------------------------------------------------- reporte semanal
def mix_report(db: Session, days: int = 7, now: datetime | None = None) -> dict:
    """Mezcla de temas publicada frente a la meta, por cuenta, con consultas y ventas por tema."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    rows = db.execute(select(Publication, Clip, Account).join(Clip, Clip.id == Publication.clip_id)
                      .join(Account, Account.id == Publication.account_id)
                      .where(Publication.published_at >= since, Publication.published_at <= now)).all()
    views = _latest_views(db, [p.id for p, _, _ in rows])
    leads = list(db.scalars(select(Lead).where(Lead.received_at >= since, Lead.received_at <= now)))
    clip_topic = {c.id: topic_for_director(c.director) for _, c, _ in rows}
    for lead in leads:
        if lead.clip_id and lead.clip_id not in clip_topic:
            c = db.get(Clip, lead.clip_id)
            clip_topic[lead.clip_id] = topic_for_director(c.director if c else None)

    total = len(rows)
    by_topic: dict[str, list] = defaultdict(list)
    by_account: dict[str, Counter] = defaultdict(Counter)
    for pub, clip, acc in rows:
        t = clip_topic[clip.id]
        by_topic[t].append(pub)
        by_account[f"{acc.platform} · {acc.account_name}"][t] += 1
    leads_by_topic: dict[str, list[Lead]] = defaultdict(list)
    for lead in leads:
        leads_by_topic[clip_topic.get(lead.clip_id, OTHER) if lead.clip_id else "sin_video"].append(lead)

    keys = list(topics()) + [k for k in (OTHER, "sin_video") if by_topic.get(k) or leads_by_topic.get(k)]
    table = []
    for k in keys:
        pubs = by_topic.get(k, [])
        target = topics().get(k, {}).get("share", 0)
        real = round(100 * len(pubs) / total, 1) if total else 0.0
        v = [views[p.id] for p in pubs if p.id in views]
        table.append({"topic": k, "name": topic_name(k) if k != "sin_video" else "Consultas sin video asociado",
                      "target_pct": target, "publications": len(pubs), "real_pct": real,
                      "gap_pct": round(real - target, 1), "median_views": statistics.median(v) if v else None,
                      **_lead_stats(leads_by_topic.get(k, []))})

    # Mismo clip en dos cuentas de la misma plataforma: no debería pasar (el revisor lo bloquea)
    seen: dict[tuple, set] = defaultdict(set)
    for pub, clip, acc in rows:
        seen[(clip.id, acc.platform)].add(acc.account_name)
    duplicates = [{"clip_id": str(c), "platform": p, "accounts": sorted(a)} for (c, p), a in seen.items() if len(a) > 1]
    incidents = db.execute(select(AccountIncident, Account).join(Account, Account.id == AccountIncident.account_id)
                           .where((AccountIncident.resolved_at.is_(None)) | (AccountIncident.occurred_at >= since))).all()
    return {
        "days": days, "since": since.isoformat(), "until": now.isoformat(), "publications": total,
        "topics": table,
        "accounts": {name: dict(c) for name, c in sorted(by_account.items())},
        "duplicates": duplicates,
        "incidents": [{"account": a.account_name, "platform": a.platform, "kind": i.kind, "detail": i.detail,
                       "occurred_at": i.occurred_at.isoformat(), "resolved": i.resolved_at is not None}
                      for i, a in incidents],
        "totals": _lead_stats(leads),
        "cards_planned": db.scalar(select(func.count(ScriptCard.id)).where(ScriptCard.status == "planned")) or 0,
    }


def format_mix_report(r: dict) -> str:
    lines = [f"Reporte de los últimos {r['days']} días · {r['publications']} publicaciones", "",
             f"{'Tema':<34}{'Meta':>6}{'Real':>7}{'Dif.':>7}{'Pub.':>6}{'Vistas':>9}{'Cons.':>7}{'Clien.':>7}"]
    for t in r["topics"]:
        mv = f"{t['median_views']:.0f}" if t["median_views"] is not None else "–"
        lines.append(f"{t['name'][:33]:<34}{t['target_pct']:>5}%{t['real_pct']:>6}%{t['gap_pct']:>+6}%"
                     f"{t['publications']:>6}{mv:>9}{t['consultas']:>7}{t['clientes']:>7}")
    tot = r["totals"]
    lines += ["", f"Consultas: {tot['consultas']} · clientes: {tot['clientes']} · ventas: ${tot['ventas_clp']:,} CLP"
              .replace(",", ".")]
    if r["publications"]:
        off = [t for t in r["topics"] if t["target_pct"] and abs(t["gap_pct"]) >= 10]
        for t in off:
            lines.append(f"⚠ {t['name']}: {'sobra' if t['gap_pct'] > 0 else 'falta'} "
                         f"({t['real_pct']}% frente a {t['target_pct']}% de meta)")
    if r["accounts"]:
        lines += ["", "Por cuenta:"]
        for name, c in r["accounts"].items():
            lines.append(f"  {name}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    if r["duplicates"]:
        lines += ["", "⚠ Clips repetidos en la misma plataforma:"]
        lines += [f"  {d['platform']}: {', '.join(d['accounts'])} (clip {d['clip_id'][:8]})" for d in r["duplicates"]]
    if r["incidents"]:
        lines += ["", "Incidentes de cuentas:"]
        lines += [f"  {i['platform']} · {i['account']}: {i['kind']}{' (resuelto)' if i['resolved'] else ''}"
                  f" — {i['detail']}" for i in r["incidents"]]
    lines += ["", f"Fichas del guionista sin grabar: {r['cards_planned']}"]
    return "\n".join(lines)
