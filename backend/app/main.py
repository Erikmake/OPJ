"""Aplicación FastAPI de VideoBrain."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.api import accounts, analytics, approvals, business, costs, media, publications, uploads, videos
from app.config import get_settings
from app.database.session import get_engine

app = FastAPI(title="VideoBrain", version="0.1.0")

for r in (uploads.router, media.router, videos.router, approvals.router, accounts.router,
          publications.router, analytics.router, costs.router, business.router):
    app.include_router(r)

PANEL = Path(__file__).parent / "static" / "panel.html"


@app.get("/health")
def health() -> dict:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    s = get_settings()
    return {"ok": True, "environment": s.environment, "storage": s.storage_backend,
            "publishing_mode": s.publishing_mode, "editorial": s.editorial_provider,
            "transcription": s.transcription_provider}


@app.get("/", include_in_schema=False)
def panel() -> FileResponse:
    return FileResponse(PANEL)
