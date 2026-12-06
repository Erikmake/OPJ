"""Condiciones de entrega (sección 19): flujo completo con video real, en modo simulado.

1. Cargar grabaciones (incluida una dañada) · 2. Procesarlas · 3. Generar video final ·
4. Mostrarlo para aprobación · 5. Publicación simulada · 6. Estadísticas de prueba ·
7. Análisis · 8. Recuperar todo tras "destruir" el entorno (nuevas conexiones a la misma base).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from sqlalchemy import func, select

from app.database.models import (
    AuditEvent,
    Clip,
    CostEvent,
    Job,
    MetricSnapshot,
    Publication,
    PublishingJob,
    Recording,
)
from app.services import media, queue
from app.workers.runner import HANDLERS

from .conftest import AUTH, make_video, reset_singletons


def _upload(client, files: dict[str, bytes]) -> list[str]:
    slots = client.post("/api/uploads/presign", headers=AUTH,
                        json={"files": [{"filename": n, "content_type": "video/mp4"} for n in files]}).json()
    for slot, data in zip(slots, files.values()):
        u = urlparse(slot["upload_url"])
        r = client.put(f"{u.path}?{u.query}", content=data, headers=slot["headers"])
        assert r.status_code == 200, r.text
    ids = [s["recording_id"] for s in slots]
    r = client.post("/api/uploads/complete", headers=AUTH, json={"recording_ids": ids})
    assert r.status_code == 200, r.text
    return ids


def test_requires_auth(client):
    assert client.get("/api/clips").status_code == 401
    assert client.get("/api/clips", headers={"Authorization": "Bearer otro"}).status_code == 401
    assert client.get("/health").json()["publishing_mode"] == "simulated"


def test_full_flow(client, db, tmp_path):
    video = make_video(tmp_path / "v1.mp4", transcript=False)
    ids = _upload(client, {"v1.mp4": video.read_bytes(), "dañado.mp4": b"esto no es un video"})

    # 2. Procesamiento por el trabajador (cola sobre la base de datos)
    queue.drain(db, HANDLERS)
    good, bad = (db.get(Recording, __import__("uuid").UUID(i)) for i in ids)
    db.refresh(good), db.refresh(bad)
    assert bad.status == "failed" and "dañado" in bad.error_message
    assert good.status == "processed", good.error_message
    assert good.retention_until is not None

    # 3–4. Video final pendiente de revisión, con QC y textos por plataforma
    pending = client.get("/api/clips?status=pending_review", headers=AUTH).json()
    assert len(pending) >= 1
    clip = pending[0]
    assert clip["qc_report"]["passed"], clip["qc_report"]
    assert clip["qc_report"]["removed_silence_seconds"] > 1.5  # el silencio de 3 s se recortó
    assert set(clip["scripts"]) == {"tiktok", "instagram"}
    u = urlparse(clip["video_url"])
    vid = client.get(f"{u.path}?{u.query}")
    assert vid.status_code == 200 and len(vid.content) > 10_000
    out = tmp_path / "out.mp4"
    out.write_bytes(vid.content)
    p = media.probe(out)
    assert (p.width, p.height, round(p.fps)) == (1080, 1920, 30)
    assert p.video_codec == "h264" and p.audio_codec == "aac" and p.duration <= 61
    # URL firmada alterada => rechazada
    assert client.get(f"{u.path}?exp=9999999999&sig=falsa").status_code == 403

    # Edición humana del título (crea versión nueva)
    r = client.patch(f"/api/clips/{clip['id']}/scripts/tiktok", headers=AUTH,
                     json={"title": "Título editado", "hashtags": ["pymes", "#chile"]})
    assert r.json()["scripts"]["tiktok"]["version"] == 2
    assert r.json()["scripts"]["tiktok"]["hashtags"] == ["#pymes", "#chile"]

    # Cuentas y aprobación hacia ambas plataformas
    tk = client.post("/api/accounts", headers=AUTH, json={"platform": "tiktok", "account_name": "t1", "publish_method": "api"}).json()
    ig = client.post("/api/accounts", headers=AUTH, json={"platform": "instagram", "account_name": "i1",
                                                         "publish_method": "api"}).json()
    when = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    r = client.post(f"/api/clips/{clip['id']}/approve", headers=AUTH,
                    json={"account_ids": [tk["id"], ig["id"]], "scheduled_at": when})
    assert r.status_code == 200, r.text
    jobs = r.json()["jobs"]
    assert {j["privacy_level"] for j in jobs} == {"SELF_ONLY", None}  # TikTok privado hasta la auditoría

    # 5. Publicación simulada + prevención de duplicados
    client.post("/api/jobs/run-due", headers=AUTH)
    client.post("/api/jobs/run-due", headers=AUTH)
    client.post(f"/api/clips/{clip['id']}/approve", headers=AUTH, json={"account_ids": [tk["id"]]})
    client.post("/api/jobs/run-due", headers=AUTH)
    assert db.scalar(select(func.count(Publication.id))) == 2
    assert db.scalar(select(func.count(PublishingJob.id))) == 2
    pubs = client.get("/api/publications", headers=AUTH).json()
    assert all(p["simulated"] for p in pubs)
    assert client.get(f"/api/clips/{clip['id']}", headers=AUTH).json()["status"] == "published"

    # 6. Métricas: los trabajos de 24h/72h/7d quedan programados; se adelantan para la prueba
    metric_jobs = db.scalars(select(Job).where(Job.kind == "collect_metrics")).all()
    assert len(metric_jobs) == 6
    for j in metric_jobs:
        j.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    queue.drain(db, HANDLERS)
    snaps = db.scalars(select(MetricSnapshot)).all()
    assert len(snaps) == 6
    tiktok_snaps = [s for s in snaps if db.get(Publication, s.publication_id).platform == "tiktok"]
    assert all(s.saves is None and s.reach is None for s in tiktok_snaps)  # no se inventan métricas

    # 7. Análisis
    learn = client.post("/api/analytics/learn", headers=AUTH).json()
    assert learn["updated"] > 0
    rules = client.get("/api/analytics/rules", headers=AUTH).json()
    assert all(r["status"] == "observacion_preliminar" for r in rules)  # n pequeño: sin conclusiones

    costs = client.get("/api/costs/summary", headers=AUTH).json()
    assert costs["recordings"] == 2 and costs["final_videos"] >= 1
    assert "compute" in costs["by_service"]
    assert db.scalar(select(func.count(AuditEvent.id))) > 0

    # 8. "Destruir" el entorno: se descartan conexiones, cachés y objetos en memoria
    clip_id = clip["id"]
    db.close()
    reset_singletons()
    from app.database.session import get_sessionmaker

    with get_sessionmaker()() as fresh:
        assert fresh.scalar(select(func.count(Recording.id))) == 2
        assert fresh.scalar(select(func.count(Publication.id))) == 2
        assert fresh.scalar(select(func.count(MetricSnapshot.id))) == 6
        assert fresh.scalar(select(func.count(CostEvent.id))) > 0
        assert fresh.get(Clip, __import__("uuid").UUID(clip_id)).status == "published"
