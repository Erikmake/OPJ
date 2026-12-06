"""Modo asistido: el sistema deja el video listo, avisa, y la persona publica y confirma."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest import mock

import httpx
import pytest
from sqlalchemy import func, select

from app import config
from app.database.models import Account, Clip, Job, MetricSnapshot, Publication, PublishingJob, Recording, Script
from app.services import notifier, publishing
from app.services.retention import cleanup
from app.services.storage import get_storage

from .conftest import AUTH


@pytest.fixture
def ready_setup(db, tmp_path):
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"v" * 2048)
    rec = Recording(original_filename="r.mp4", status="processed")
    db.add(rec)
    db.flush()
    clip = Clip(recording_id=rec.id, start_time=0, end_time=30, selected_text="texto", status="pending_review",
                storage_key=f"clips/{rec.id}.mp4", created_at=datetime.now(timezone.utc) - timedelta(days=30))
    db.add(clip)
    db.flush()
    db.add(Script(clip_id=clip.id, platform="tiktok", title="Mi título", description="Descripción",
                  hashtags=["#pymes", "#chile"], version=1))
    acc = Account(platform="tiktok", account_name="@yo", publish_method="assisted")
    db.add(acc)
    db.commit()
    get_storage().put_file(clip.storage_key, f)
    publishing.approve_clip(db, clip, [acc.id], datetime.now(timezone.utc) - timedelta(minutes=1))
    db.commit()
    return clip, acc


def test_due_assisted_job_becomes_ready_not_published(client, db, ready_setup):
    clip, acc = ready_setup
    client.post("/api/jobs/run-due", headers=AUTH)
    db.expire_all()
    job = db.scalars(select(PublishingJob)).one()
    assert job.publishing_status == "ready" and job.notified_at is not None
    assert db.scalar(select(func.count(Publication.id))) == 0  # nada se publica sin la persona
    assert db.get(Clip, clip.id).status == "approved"

    queue_ = client.get("/api/assisted", headers=AUTH).json()
    assert len(queue_) == 1
    item = queue_[0]
    assert item["caption"] == "Mi título\n\nDescripción\n\n#pymes #chile"
    assert item["video_url"] and item["account_name"] == "@yo"

    # La retención nunca borra un video listo para publicar
    assert str(clip.id) not in cleanup(db, now=datetime.now(timezone.utc) + timedelta(days=60))["clips"]


def test_confirm_creates_single_manual_publication(client, db, ready_setup):
    client.post("/api/jobs/run-due", headers=AUTH)
    job = db.scalars(select(PublishingJob)).one()
    r1 = client.post(f"/api/jobs/{job.id}/confirm", headers=AUTH, json={"url": "https://www.tiktok.com/@yo/video/1"})
    r2 = client.post(f"/api/jobs/{job.id}/confirm", headers=AUTH, json={})
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["publication_id"] == r2.json()["publication_id"]  # doble clic no duplica
    db.expire_all()  # la API usó otra sesión
    pub = db.scalars(select(Publication)).one()
    assert pub.manual and not pub.simulated and pub.published_url.endswith("/video/1")
    assert db.get(Clip, job.clip_id).status == "published"
    assert client.get("/api/assisted", headers=AUTH).json() == []

    # Métricas anotadas a mano: una por hito, sin sobrescribir
    url = f"/api/publications/{pub.id}/metrics/manual"
    assert client.post(url, headers=AUTH, json={"checkpoint": "24h", "views": 1500, "likes": 90}).status_code == 200
    assert client.post(url, headers=AUTH, json={"checkpoint": "24h", "views": 9}).status_code == 409
    snap = db.scalars(select(MetricSnapshot)).one()
    assert snap.views == 1500 and snap.shares is None  # lo no anotado queda vacío


def test_manual_publication_in_live_mode_does_not_schedule_api_metrics(db, ready_setup, monkeypatch):
    monkeypatch.setenv("PUBLISHING_MODE", "live")
    config.get_settings.cache_clear()
    publishing.run_due_publications(db)
    job = db.scalars(select(PublishingJob)).one()
    publishing.confirm_manual(db, job)
    db.commit()
    assert db.scalar(select(func.count(Job.id)).where(Job.kind == "collect_metrics")) == 0


def test_postpone_ready_job_goes_back_to_waiting(client, db, ready_setup):
    client.post("/api/jobs/run-due", headers=AUTH)
    job = db.scalars(select(PublishingJob)).one()
    later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    r = client.patch(f"/api/jobs/{job.id}", headers=AUTH, json={"scheduled_at": later})
    assert r.json()["publishing_status"] == "waiting"
    db.refresh(job)
    assert job.notified_at is None


def _telegram(monkeypatch, handler):
    monkeypatch.setenv("NOTIFY_PROVIDER", "telegram")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:SECRETO")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    config.get_settings.cache_clear()
    real = httpx.Client
    return mock.patch.object(notifier.httpx, "Client",
                             lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_telegram_sends_video_and_caption(db, ready_setup, monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path.rsplit("/", 1)[-1])
        if calls[-1] == "sendMessage":
            assert b"Mi+t%C3%ADtulo" in request.content or "Mi título".encode() in request.content
        return httpx.Response(200, json={"ok": True})

    with _telegram(monkeypatch, handler):
        publishing.run_due_publications(db)
    assert calls == ["sendVideo", "sendMessage"]
    job = db.scalars(select(PublishingJob)).one()
    assert job.publishing_status == "ready" and job.notified_at and not job.error_message


def test_telegram_failure_keeps_job_ready_and_hides_token(db, ready_setup, monkeypatch):
    with _telegram(monkeypatch, lambda r: httpx.Response(500)):
        publishing.run_due_publications(db)
    job = db.scalars(select(PublishingJob)).one()
    assert job.publishing_status == "ready" and job.notified_at is None
    assert "Telegram" in job.error_message and "SECRETO" not in job.error_message


def test_accounts_default_to_assisted(client):
    acc = client.post("/api/accounts", headers=AUTH, json={"platform": "instagram", "account_name": "x"}).json()
    assert acc["publish_method"] == "assisted"
    bad = client.patch(f"/api/accounts/{acc['id']}", headers=AUTH, json={"publish_method": "scraping"})
    assert bad.status_code == 400
