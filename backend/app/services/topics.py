"""Temas de la línea editorial: a qué tema pertenece cada director y cuál es la meta de mezcla."""
from __future__ import annotations

from app.config import directors_config

OTHER = "otros"


def topics() -> dict[str, dict]:
    return directors_config().get("topics", {}) or {}


def topic_for_director(director: str | None) -> str:
    for key, t in topics().items():
        if director and director in (t.get("directors") or []):
            return key
    return OTHER


def topic_name(key: str) -> str:
    return topics().get(key, {}).get("name", "Otros (fuera de la línea editorial)")


def product_for_topic(key: str) -> str | None:
    return topics().get(key, {}).get("product")
