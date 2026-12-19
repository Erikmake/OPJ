"""Avisos al teléfono cuando un video está listo para publicar (modo asistido).

Proveedor `telegram`: un bot de Telegram (API oficial de bots, gratuita) te envía el video y, en un mensaje
aparte, el texto listo para copiar. Desde Telegram compartes el video directo a TikTok o Instagram.
Configurar: TELEGRAM_BOT_TOKEN (de @BotFather) y TELEGRAM_CHAT_ID (ver docs/MODO_ASISTIDO.md).
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

import httpx

from app.config import get_settings
from app.services.storage import get_storage

log = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"
TELEGRAM_UPLOAD_LIMIT = 49 * 1024 * 1024  # los bots pueden subir archivos de hasta 50 MB


class NotifyError(RuntimeError):
    pass


def build_caption(title: str, description: str, hashtags: list[str]) -> str:
    parts = [p.strip() for p in (title, description) if p and p.strip()]
    if hashtags:
        parts.append(" ".join(hashtags))
    return "\n\n".join(parts)


def notify_ready(*, platform: str, account_name: str, caption: str, video_key: str | None, job_id: str,
                 tracking_code: str | None = None) -> str:
    """Envía el aviso. Devuelve el proveedor usado; lanza NotifyError si falla."""
    s = get_settings()
    if s.notify_provider != "telegram":
        return "none"
    if not s.telegram_bot_token or not s.telegram_chat_id:
        raise NotifyError("Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID")
    base = f"{TELEGRAM_API}/bot{s.telegram_bot_token}"
    header = f"🎬 Listo para publicar en {platform.capitalize()} · {account_name}"
    panel = f"{s.public_base_url.rstrip('/')}/#publicar"
    try:
        with httpx.Client(timeout=120) as http:
            sent_video = False
            if video_key:
                storage = get_storage()
                size = storage.size(video_key) or 0
                if 0 < size <= TELEGRAM_UPLOAD_LIMIT:
                    with tempfile.TemporaryDirectory() as tmp:
                        path = storage.download_to(video_key, Path(tmp) / "video.mp4")
                        with path.open("rb") as fh:
                            r = http.post(f"{base}/sendVideo",
                                          data={"chat_id": s.telegram_chat_id, "caption": header,
                                                "supports_streaming": "true"},
                                          files={"video": ("video.mp4", fh, "video/mp4")})
                    r.raise_for_status()
                    sent_video = True
            text = (header if not sent_video else "📋 Texto para copiar:") + f"\n\n{caption}\n\n" \
                f"Cuando lo publiques, confírmalo aquí: {panel}"
            if tracking_code:
                text += f"\n\n🔖 Código de seguimiento: {tracking_code} (anótalo cuando llegue una consulta por este video)"
            r = http.post(f"{base}/sendMessage", data={"chat_id": s.telegram_chat_id, "text": text[:4000],
                                                       "disable_web_page_preview": "true"})
            r.raise_for_status()
    except httpx.HTTPError as exc:
        # Nunca incluir la URL (contiene el token del bot) en el error
        raise NotifyError(f"Telegram falló: {type(exc).__name__}") from None
    return "telegram"
