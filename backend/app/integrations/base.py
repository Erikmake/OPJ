"""Interfaz común para plataformas de publicación y métricas."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class PublishRequest:
    idempotency_key: str
    video_url: str           # URL temporal firmada (R2) desde donde la plataforma descarga el video
    video_path: str | None   # ruta local, para plataformas que exigen subir el archivo
    title: str
    description: str
    hashtags: list[str]
    privacy_level: str | None = None


@dataclass
class PublishResult:
    status: str                       # published | processing | failed
    publish_id: str | None = None     # id del proceso en la plataforma (para consultar estado sin re-subir)
    platform_post_id: str | None = None
    url: str | None = None
    error: str | None = None


@dataclass
class MetricsResult:
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    reach: int | None = None
    impressions: int | None = None
    average_watch_time: float | None = None
    completion_rate: float | None = None
    followers_gained: int | None = None
    raw: dict = field(default_factory=dict)


class Publisher(Protocol):
    platform: str
    simulated: bool

    def publish(self, account_token: str | None, req: PublishRequest) -> PublishResult: ...
    def check_status(self, account_token: str | None, publish_id: str) -> PublishResult: ...
    def fetch_metrics(self, account_token: str | None, platform_post_id: str, *, seed: str = "") -> MetricsResult: ...
