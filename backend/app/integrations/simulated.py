"""Plataforma simulada: no publica nada real. Se usa en pruebas y mientras no haya APIs aprobadas."""
from __future__ import annotations

import hashlib
import random

from app.integrations.base import MetricsResult, PublishRequest, PublishResult


class SimulatedPublisher:
    simulated = True

    def __init__(self, platform: str):
        self.platform = platform

    def publish(self, account_token: str | None, req: PublishRequest) -> PublishResult:
        post_id = "sim-" + hashlib.sha1(req.idempotency_key.encode()).hexdigest()[:16]
        return PublishResult("published", publish_id=post_id, platform_post_id=post_id,
                             url=f"https://example.invalid/{self.platform}/{post_id}")

    def check_status(self, account_token: str | None, publish_id: str) -> PublishResult:
        return PublishResult("published", publish_id=publish_id, platform_post_id=publish_id,
                             url=f"https://example.invalid/{self.platform}/{publish_id}")

    def fetch_metrics(self, account_token: str | None, platform_post_id: str, *, seed: str = "") -> MetricsResult:
        rnd = random.Random(f"{platform_post_id}:{seed}")
        views = int(rnd.lognormvariate(7, 1))
        m = MetricsResult(
            views=views,
            likes=int(views * rnd.uniform(0.02, 0.09)),
            comments=int(views * rnd.uniform(0.001, 0.01)),
            shares=int(views * rnd.uniform(0.001, 0.02)),
            raw={"simulated": True},
        )
        if self.platform == "instagram":  # TikTok Display API no entrega guardados ni alcance: quedan nulos
            m.saves = int(views * rnd.uniform(0.002, 0.02))
            m.reach = int(views * rnd.uniform(0.6, 0.95))
        return m
