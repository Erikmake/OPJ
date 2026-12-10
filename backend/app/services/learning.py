"""Analista de aprendizaje: detecta patrones con evidencia, sin confundir correlación con causalidad.

Método:
- Rendimiento relativo = vistas a 72 h / mediana de vistas a 72 h de la MISMA cuenta (corrige tamaño/edad).
- Para cada característica (director, gancho, duración, horario, día…) se calcula la mediana del
  rendimiento relativo, la proporción de publicaciones sobre la mediana y el tamaño de muestra.
- El nivel de confianza sigue instructions/manual_aprendizaje.md. "Regla validada" solo se asigna
  manualmente tras un experimento registrado (content_experiments).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Account, Clip, CreativeRule, MetricSnapshot, Publication, Script, ScriptCard
from app.services.topics import topic_for_director

DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
LABELS = {
    "director": "Director",
    "hook_type": "Tipo de gancho",
    "narrative_structure": "Estructura narrativa",
    "duration": "Duración",
    "hour": "Horario",
    "weekday": "Día",
    "platform": "Plataforma",
    "hashtag_count": "Cantidad de hashtags",
    "topic": "Tema de la línea editorial",
    "story": "Historia del banco",
}


def _duration_bucket(d: float | None) -> str:
    if d is None:
        return "desconocida"
    if d < 30:
        return "<30s"
    if d < 45:
        return "30-45s"
    return "45-60s"


def _hour_bucket(h: int) -> str:
    if 6 <= h < 11:
        return "mañana (6-11)"
    if 11 <= h < 15:
        return "mediodía (11-15)"
    if 15 <= h < 19:
        return "tarde (15-19)"
    if 19 <= h < 24:
        return "noche (19-24)"
    return "madrugada (0-6)"


def classify(n: int, lift: float, share_above: float) -> str:
    if n < 5:
        return "observacion_preliminar"
    if n >= 12 and abs(lift - 1) >= 0.20 and (share_above >= 0.65 or share_above <= 0.35):
        return "hipotesis_en_evaluacion"
    if share_above >= 0.65 or share_above <= 0.35:
        return "patron_repetido"
    return "observacion_preliminar"


def build_dataset(db: Session, checkpoint: str = "72h") -> list[dict]:
    rows = db.execute(
        select(Publication, MetricSnapshot, Clip, Account)
        .join(MetricSnapshot, MetricSnapshot.publication_id == Publication.id)
        .join(Clip, Clip.id == Publication.clip_id)
        .join(Account, Account.id == Publication.account_id)
        .where(MetricSnapshot.checkpoint == checkpoint, MetricSnapshot.views.is_not(None))
    ).all()
    by_account: dict = defaultdict(list)
    for pub, snap, clip, acc in rows:
        by_account[acc.id].append((pub, snap, clip, acc))
    data = []
    for items in by_account.values():
        med = statistics.median(s.views for _, s, _, _ in items) or 1
        for pub, snap, clip, acc in items:
            tz = ZoneInfo(acc.timezone or "America/Santiago")
            when = pub.published_at if pub.published_at.tzinfo else pub.published_at.replace(tzinfo=timezone.utc)
            local = when.astimezone(tz)
            script = db.scalar(select(Script).where(Script.clip_id == clip.id, Script.platform == pub.platform)
                               .order_by(Script.version.desc()))
            n_tags = len(script.hashtags or []) if script else 0
            card = db.get(ScriptCard, clip.script_card_id) if clip.script_card_id else None
            data.append({
                "publication_id": str(pub.id),
                "relative": snap.views / med,
                "views": snap.views,
                "features": {
                    "director": clip.director or "desconocido",
                    "hook_type": clip.hook_type or "desconocido",
                    "narrative_structure": clip.narrative_structure or "desconocida",
                    "duration": _duration_bucket(clip.duration),
                    "hour": _hour_bucket(local.hour),
                    "weekday": DAYS[local.weekday()],
                    "platform": pub.platform,
                    "hashtag_count": "0-3" if n_tags <= 3 else "4-6" if n_tags <= 6 else "7+",
                    "topic": topic_for_director(clip.director),
                    **({"story": card.story_ref} if card and card.story_ref else {}),
                },
            })
    return data


def run_learning(db: Session) -> list[CreativeRule]:
    data = build_dataset(db)
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in data:
        for cat, val in row["features"].items():
            groups[(cat, val)].append(row["relative"])
    rules = []
    for (cat, val), values in sorted(groups.items()):
        n = len(values)
        lift = statistics.median(values)
        share = sum(1 for v in values if v > 1) / n
        status = classify(n, lift, share)
        direction = "rinde más" if lift > 1 else "rinde menos" if lift < 1 else "rinde igual"
        text = (f"{LABELS.get(cat, cat)} = «{val}» {direction} que la mediana de su cuenta "
                f"(×{lift:.2f}, {share:.0%} sobre la mediana, n={n}).")
        key = f"{cat}:{val}"
        rule = db.scalar(select(CreativeRule).where(CreativeRule.feature_key == key))
        if rule is None:
            rule = CreativeRule(category=cat, feature_key=key, rule=text)
            db.add(rule)
        if rule.status in ("regla_validada", "descartada"):
            # Decisiones humanas: se actualiza la evidencia, no el estado
            rule.evidence = {"lift": lift, "share_above_median": share, "n": n}
            rule.sample_size = n
            continue
        rule.rule = text
        rule.evidence = {"lift": round(lift, 4), "share_above_median": round(share, 4), "n": n}
        rule.sample_size = n
        rule.confidence = round(min(1.0, n / 25) * abs(share - 0.5) * 2, 3)
        rule.status = status
        rules.append(rule)
    db.flush()
    return rules


def recommendations(db: Session, min_status: tuple[str, ...] = ("patron_repetido", "hipotesis_en_evaluacion",
                                                                "regla_validada")) -> list[str]:
    """Texto que el analista propone incorporar a las instrucciones (requiere aprobación humana)."""
    rules = db.scalars(select(CreativeRule).where(CreativeRule.status.in_(min_status))
                       .order_by(CreativeRule.confidence.desc())).all()
    return [r.rule for r in rules]
