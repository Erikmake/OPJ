"""Animaciones que dibuja el programa: catálogo, reglas y un detector que sugiere cuál calza con cada frase.

Las sugerencias son pistas para el director (qué se dijo y qué animación lo muestra), no decisiones: él elige las que ayudan.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache

from app.config import REPO_ROOT, map_config
from app.services.transcription import Segment

NEW_TYPES = ("flow", "timeline", "ring", "icon", "map")
MAX_FULL = 4  # animaciones a pantalla completa por video: la cara es la protagonista


def plain(text: str) -> str:
    """Minúsculas y sin tildes."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


@lru_cache
def icon_names() -> tuple[str, ...]:
    return tuple(json.loads((REPO_ROOT / "remotion" / "src" / "icons.json").read_text(encoding="utf-8")))


@lru_cache
def places() -> dict[str, tuple[float, float]]:
    return {k: (float(v[0]), float(v[1])) for k, v in (map_config().get("lugares") or {}).items()}


def percent(value) -> float | None:
    m = re.fullmatch(r"\s*(\d{1,3}(?:[.,]\d+)?)\s*%?\s*", str(value or ""))
    v = float(m.group(1).replace(",", ".")) if m else None
    return v if v is not None and 0 <= v <= 100 else None


def problem(spec: dict) -> str | None:
    """Qué le falta a una animación nueva para poder dibujarse; None si está bien."""
    kind, items, points = spec.get("type"), spec.get("items") or [], spec.get("points") or []
    unknown = [i for i in [spec.get("icon"), *(spec.get("icons") or [])] if i and i not in icon_names()]
    if unknown:
        return f"ícono desconocido `{unknown[0]}` (hay: {', '.join(icon_names())})"
    if kind == "flow":
        if not 2 <= len(items) <= 4 or any(not str(i).strip() or len(str(i)) > 32 for i in items):
            return "necesita `items`: 2 a 4 pasos de hasta 32 caracteres"
        if spec.get("icons") and len(spec["icons"]) != len(items):
            return "`icons` debe traer un ícono por paso (o quedar vacío)"
    elif kind == "timeline":
        if not 2 <= len(points) <= 4 or any(not str(p.get("value", "")).strip() for p in points):
            return "necesita `points`: 2 a 4 hitos con `value` (cuándo) y `label` (qué pasa)"
    elif kind == "ring":
        if percent(spec.get("value")) is None:
            return "necesita `value` entre 0 y 100 (un solo porcentaje)"
    elif kind == "icon":
        if not spec.get("icon") or not str(spec.get("text", "")).strip():
            return "necesita `icon` y `text`"
    elif kind == "map":
        missing = [p for p in spec.get("places") or [] if p not in places()]
        if missing:
            return f"el lugar `{missing[0]}` no está en config/mapa.yaml (hay: {', '.join(places())})"
        if len(spec.get("places") or []) > 5:
            return "admite hasta 5 lugares"
    return None


def scene_data(spec: dict) -> dict | None:
    """Campos limpios de una animación nueva para Remotion. None si no se puede dibujar."""
    if problem(spec):
        return None
    kind = spec["type"]
    title, label = str(spec.get("title", "")), str(spec.get("label", ""))
    if kind == "flow":
        return {"title": title, "items": [str(i) for i in spec["items"]], "icons": list(spec.get("icons") or [])}
    if kind == "timeline":
        return {"title": title, "points": [{"value": str(p["value"]), "label": str(p.get("label", ""))} for p in spec["points"]]}
    if kind == "ring":
        return {"title": title, "target": percent(spec["value"]), "label": label}
    if kind == "icon":
        return {"icon": spec["icon"], "text": str(spec["text"])}
    return {"title": title, "value": str(spec.get("value", "")), "label": label,
            "places": [{"name": p, "lat": places()[p][0], "lon": places()[p][1]} for p in spec.get("places") or []]}


def simple_version(spec: dict) -> dict:
    """La misma información con los gráficos sencillos (borradores y máquinas sin Remotion)."""
    kind = spec.get("type")
    if kind == "flow":
        return {**spec, "type": "list"}
    if kind == "timeline":
        return {**spec, "type": "list", "items": [": ".join(x for x in (str(p.get("value", "")), str(p.get("label", ""))) if x)
                                                  for p in spec.get("points") or []]}
    if kind == "ring":
        return {**spec, "type": "stat", "value": f"{percent(spec.get('value')) or 0:g} %"}
    if kind == "icon":
        return {**spec, "type": "label"}
    if kind == "map":
        if str(spec.get("value", "")).strip():
            return {**spec, "type": "stat", "label": spec.get("label") or spec.get("title", "")}
        return {**spec, "type": "label", "text": spec.get("title") or spec.get("label") or ", ".join(spec.get("places") or []) or "Chile"}
    return spec


# ----------------------------------------------------------------------------- detector para los directores
_NUMBER = r"\d[\d.,]*"
_MONTHS = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"


def hints_for(text: str) -> list[str]:
    """Animaciones que calzan con una frase, de la más específica a la más general (máximo 3)."""
    t = plain(text)
    out: list[str] = []
    n_pct = len(re.findall(rf"{_NUMBER}\s*(?:%|por ciento)", t))
    if n_pct >= 2 or (n_pct and re.search(rf"{_NUMBER}\s*(?:%|por ciento)?\s*(?:a|al|y)\s*(?:el |un )?{_NUMBER}\s*(?:%|por ciento)", t)):
        out.append("`compare` o `bars` (dos porcentajes)")
    elif n_pct:
        out.append("`ring` (un porcentaje)")
    if re.search(rf"\b(?:19|20)\d\d\b|\b(?:{_MONTHS})\b", t) or len(re.findall(r"\b(?:meses|mes|anos?|dias?|semanas?)\b", t)) >= 2:
        out.append("`timeline` (fechas o plazos; con una sola fecha, `stat`)")
    named = [p for p in places() if re.search(rf"\b{re.escape(plain(p))}\b", t)]
    if named or re.search(r"\b(?:chile|pais|regiones|mapa|geolocaliza\w*)\b", t):
        out.append(f"`map` ({', '.join(named[:5]) or 'Chile'})")
    if re.search(r"\b(?:primero|segundo|luego|finalmente|al final|paso)\b|\bir\b.*\by\b|\bpara ir\b", t) and len(t.split()) >= 6:
        out.append("`flow` (pasos o proceso, junto con las frases vecinas)")
    if re.search(rf"\$|{_NUMBER}\s*(?:mil|millones|pesos|uf)\b|\b(?:mil|millones)\b", t):
        out.append("`counter` (cifra grande)")
    if re.search(r"\b(?:dos|tres|cuatro|cinco|\d)\s+(?:formas|maneras|cosas|tipos|errores|razones|pasos|ideas)\b", t):
        out.append("`list` (enumeración)")
    if re.search(r"\b(?:en vez de|antes .* ahora|en cambio|mas que|menos que)\b", t):
        out.append("`compare` (contraste)")
    return out[:3]


def advice(segments: list[Segment]) -> str:
    """Lista de oportunidades por segmento, para el encargo del director. Vacía si no hay ninguna."""
    lines = [f"- [{i}] {' · '.join(h)}" for i, s in enumerate(segments) if (h := hints_for(s.text))]
    if not lines:
        return ""
    return ("# Oportunidades de animación (detectadas en lo que se dijo)\n\nSon pistas, no obligaciones: elige las que ayuden a entender "
            "la idea central (manual de ganchos y gráficos, sección 3c) y "
            " comprueba cada cifra en la transcripción.\n\n" + "\n".join(lines) + "\n")
