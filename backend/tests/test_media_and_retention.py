"""FFmpeg, encuadre vertical, control de calidad, retención y publicación idempotente."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest

from app.database.models import Account, Clip, PublishingJob, Recording
from app.services import media, publishing
from app.services.retention import cleanup
from app.services.storage import get_storage
from app.services.transcription import FakeTranscriber
from app.services.video_editor import render_clip
from app.services.visual_quality import inspect_video

from .conftest import make_video


def test_probe_rejects_corrupted(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"\x00" * 1000)
    with pytest.raises(media.MediaError):
        media.probe(bad)


def test_fake_transcriber_uses_sidecar(sample_video):
    tr = FakeTranscriber().transcribe(sample_video, 40)
    assert tr.segments[0].text.startswith("El error")
    assert tr.segments[0].words  # palabras con marcas de tiempo


def test_render_vertical_from_vertical_source(tmp_path):
    """Un original ya vertical no se recorta; el resultado pasa el control de calidad."""
    src = make_video(tmp_path / "vert.mp4", duration=20, size="720x1280", silence=(8, 10))
    p = media.probe(src)
    segs = FakeTranscriber().transcribe(src, p.duration).segments[:3]
    res = render_clip(src, p, 0.0, 14.0, segs, tmp_path / "work", "c1")
    assert res.crop.w == 720 and res.crop.h == 1280
    assert 11 < res.duration < 14  # se recortó el silencio 8–10 s
    report = inspect_video(res.output)
    assert report["passed"], report


def test_qc_detects_wrong_format(tmp_path):
    report = inspect_video(make_video(tmp_path / "h.mp4", duration=8, transcript=False))
    assert not report["passed"]
    assert {c["check"] for c in report["checks"] if not c["ok"]} >= {"resolucion"}


def _clip(db, status="pending_review", created=None, key="clips/x.mp4") -> Clip:
    rec = Recording(original_filename="a.mp4", storage_key=f"originals/{uuid.uuid4()}.mp4",
                    retention_until=datetime.now(timezone.utc) - timedelta(days=1), status="processed")
    db.add(rec)
    db.flush()
    c = Clip(recording_id=rec.id, start_time=0, end_time=30, selected_text="x", status=status, storage_key=key,
             created_at=created or datetime.now(timezone.utc))
    db.add(c)
    db.flush()
    return c


def test_retention_deletes_expired_but_keeps_pending(db, tmp_path):
    storage = get_storage()
    f = tmp_path / "f.mp4"
    f.write_bytes(b"x" * 100)
    old = datetime.now(timezone.utc) - timedelta(days=20)
    published = _clip(db, "published", old, "clips/pub.mp4")
    pending = _clip(db, "pending_review", old, "clips/pend.mp4")
    for c in (published, pending):
        storage.put_file(c.storage_key, f)
        storage.put_file(c.recording.storage_key, f)
    db.commit()
    result = cleanup(db)
    db.commit()
    assert str(published.id) in result["clips"] and not storage.exists("clips/pub.mp4")
    assert str(pending.id) not in result["clips"] and storage.exists("clips/pend.mp4")
    assert published.recording.file_deleted_at is not None  # original vencido y sin publicaciones pendientes


def test_publish_is_idempotent_under_double_claim(db, tmp_path):
    f = tmp_path / "f.mp4"
    f.write_bytes(b"x" * 100)
    clip = _clip(db, "pending_review", key="clips/idem.mp4")
    get_storage().put_file(clip.storage_key, f)
    acc = Account(platform="tiktok", account_name="t", publish_method="api")
    db.add(acc)
    db.commit()
    publishing.approve_clip(db, clip, [acc.id], datetime.now(timezone.utc) - timedelta(minutes=1))
    db.commit()
    job = db.query(PublishingJob).one()
    from app.integrations.simulated import SimulatedPublisher

    original, calls = SimulatedPublisher.publish, []

    def spy(self, token, req):
        calls.append(req.idempotency_key)
        return original(self, token, req)

    with mock.patch.object(SimulatedPublisher, "publish", spy):
        publishing.publish_job(db, job.id)
        publishing.publish_job(db, job.id)  # segundo intento: ya no está "waiting" => no publica
    assert len(calls) == 1
    assert db.get(PublishingJob, job.id).publishing_status == "published"


def test_failed_publish_retries_then_fails(db, tmp_path):
    f = tmp_path / "f.mp4"
    f.write_bytes(b"x")
    clip = _clip(db, key="clips/retry.mp4")
    get_storage().put_file(clip.storage_key, f)
    acc = Account(platform="instagram", account_name="i", publish_method="api")
    db.add(acc)
    db.commit()
    publishing.approve_clip(db, clip, [acc.id], datetime.now(timezone.utc) - timedelta(minutes=1))
    db.commit()
    job = db.query(PublishingJob).one()
    with mock.patch("app.integrations.simulated.SimulatedPublisher.publish", side_effect=RuntimeError("caída")):
        for _ in range(5):  # el quinto intento ya no se ejecuta: quedó en "failed"
            publishing.publish_job(db, job.id)
    j = db.get(PublishingJob, job.id)
    assert j.publishing_status == "failed" and j.retry_count == 4 and "caída" in j.error_message
