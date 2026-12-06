"""Selección de la integración según plataforma y modo (simulado / real)."""
from __future__ import annotations

from app.config import get_settings
from app.integrations.base import Publisher
from app.integrations.simulated import SimulatedPublisher


def get_publisher(platform: str) -> Publisher:
    if get_settings().publishing_mode != "live":
        return SimulatedPublisher(platform)
    if platform == "tiktok":
        from app.integrations.tiktok.client import TikTokPublisher

        return TikTokPublisher()
    if platform == "instagram":
        from app.integrations.instagram.client import InstagramPublisher

        return InstagramPublisher()
    raise ValueError(f"Plataforma no soportada: {platform}")
