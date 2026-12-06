"""Integración TikTok (FASE 5 — pendiente).

Antes de implementar, revisar la documentación oficial vigente:
  https://developers.tiktok.com/doc/content-posting-api-get-started
  https://developers.tiktok.com/doc/display-api-get-started

Flujo previsto (Content Posting API, Direct Post):
  1. OAuth (Login Kit) con scopes user.info.basic, video.list, video.publish.
  2. Consultar información del creador (opciones de privacidad permitidas).
  3. Inicializar la publicación con PULL_FROM_URL (URL firmada de R2; el dominio debe verificarse en TikTok)
     o FILE_UPLOAD.
  4. Consultar el estado con el publish_id hasta que termine. Guardar el publish_id ANTES de esperar,
     para que un reintento consulte el estado en vez de volver a subir (idempotencia).
  5. Mientras la app no esté auditada, todo se publica como SELF_ONLY (privado).

Métricas (Display API, scope video.list): listar/consultar videos propios con los campos
id, create_time, share_url, title, video_description, duration, view_count, like_count,
comment_count, share_count. Guardados, alcance y retención no están disponibles: quedan nulos.
"""
from __future__ import annotations

from app.integrations.base import MetricsResult, PublishRequest, PublishResult


class TikTokPublisher:
    platform = "tiktok"
    simulated = False

    def publish(self, account_token: str | None, req: PublishRequest) -> PublishResult:
        raise NotImplementedError("Integración TikTok pendiente (Fase 5). Usa PUBLISHING_MODE=simulated.")

    def check_status(self, account_token: str | None, publish_id: str) -> PublishResult:
        raise NotImplementedError("Integración TikTok pendiente (Fase 5).")

    def fetch_metrics(self, account_token: str | None, platform_post_id: str, *, seed: str = "") -> MetricsResult:
        raise NotImplementedError("Integración TikTok pendiente (Fase 5).")
