"""Integración Instagram (FASE 5 — pendiente).

Antes de implementar, revisar la documentación oficial vigente (Instagram API with Instagram Login):
  https://developers.facebook.com/docs/instagram-platform

Flujo previsto para Reels (cuenta profesional: creador o empresa):
  1. OAuth con Instagram Login; permisos de contenido y de insights que indique la documentación vigente.
  2. Crear contenedor: POST /{ig-user-id}/media con media_type=REELS, video_url=<URL firmada de R2>, caption.
  3. Consultar el estado del contenedor (status_code) hasta FINISHED. Guardar el id del contenedor
     ANTES de esperar (idempotencia: un reintento consulta, no crea otro contenedor).
  4. POST /{ig-user-id}/media_publish con creation_id. Guardar el id del medio publicado.
  5. Insights: GET /{ig-media-id}/insights con las métricas disponibles para Reels. No asumir
     que todas las métricas avanzadas existen para todas las cuentas.
  6. Renovar el token de larga duración antes de su vencimiento.
"""
from __future__ import annotations

from app.integrations.base import MetricsResult, PublishRequest, PublishResult


class InstagramPublisher:
    platform = "instagram"
    simulated = False

    def publish(self, account_token: str | None, req: PublishRequest) -> PublishResult:
        raise NotImplementedError("Integración Instagram pendiente (Fase 5). Usa PUBLISHING_MODE=simulated.")

    def check_status(self, account_token: str | None, publish_id: str) -> PublishResult:
        raise NotImplementedError("Integración Instagram pendiente (Fase 5).")

    def fetch_metrics(self, account_token: str | None, platform_post_id: str, *, seed: str = "") -> MetricsResult:
        raise NotImplementedError("Integración Instagram pendiente (Fase 5).")
