"""Pruebas unitarias: cortes, subtítulos, cola, cifrado, aprendizaje, calendario."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.database.models import Account, Job, PublishingJob
from app.services import crypto, queue
from app.services.captions import build_ass, build_timeline, map_time, remap_words
from app.services.clip_selector import validate_proposals
from app.services.editorial import ClipProposal, HeuristicEditorial, PlatformCopy, classify_hook
from app.services.learning import classify
from app.services.scheduler import suggest_slots
from app.services.transcription import Segment, Word


def seg(a, b, text="hola mundo"):
    return Segment(a, b, text, [Word(a, b, w) for w in text.split()])


def prop(i, j):
    c = PlatformCopy("t", "d", ["#x"])
    return ClipProposal(i, j, "hook", "topic", "afirmacion", "lineal", "r", {"tiktok": c, "instagram": c})


@pytest.fixture
def multi_clip_no_speedup(monkeypatch):
    """Modo antiguo: varios clips y sin aceleración (la duración máxima es la del video final)."""
    from app.config import video_config

    cfg = video_config()
    monkeypatch.setitem(cfg["clips"], "max_clips_per_recording", 3)
    monkeypatch.setitem(cfg["speed"], "enabled", False)


def test_clip_selector_trims_to_max_and_rejects_overlap_and_short(multi_clip_no_speedup):
    segs = [seg(i * 10, i * 10 + 10) for i in range(10)]  # 100 s
    cuts = validate_proposals([prop(0, 9), prop(2, 3), prop(8, 8)], segs, 100.0)
    assert len(cuts) == 1  # (2,3) se solapa con el primero; (8,8) dura 10 s < mínimo 12
    c = cuts[0]
    assert c.end - c.start <= 60 + 0.3
    assert c.last == 5  # se quitaron segmentos del final, sin cortar frases


def test_clip_selector_allows_multiple_independent_clips(multi_clip_no_speedup):
    segs = [seg(i * 10, i * 10 + 10) for i in range(10)]
    cuts = validate_proposals([prop(0, 2), prop(4, 6)], segs, 100.0)
    assert [(c.first, c.last) for c in cuts] == [(0, 2), (4, 6)]


def test_timeline_mapping_and_ass():
    tl = build_timeline([(10.0, 15.0), (18.0, 20.0)])
    assert map_time(12.0, tl) == pytest.approx(2.0)
    assert map_time(16.0, tl) == pytest.approx(5.0)  # silencio recortado: se ancla al siguiente tramo
    assert map_time(19.0, tl) == pytest.approx(6.0)
    words = remap_words([seg(10, 15, "uno dos tres cuatro"), seg(18, 20, "cinco {seis}")], tl)
    assert len(words) == 6
    ass = build_ass(words, {"words_per_chunk": 3}, 1080, 1920)
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert ass.count("Dialogue:") == 6
    assert "{seis}" not in ass  # llaves escapadas para no romper el formato ASS


def test_queue_dedupe_retry_and_fail(db):
    calls = {"n": 0}

    def boom(_db, _payload):
        calls["n"] += 1
        raise RuntimeError("falla")

    j1 = queue.enqueue(db, "x", {}, dedupe_key="k1", max_attempts=2)
    j2 = queue.enqueue(db, "x", {}, dedupe_key="k1")
    db.commit()
    assert j1.id == j2.id
    queue.run_one(db, {"x": boom})
    job = db.get(Job, j1.id)
    assert job.status == "queued" and job.attempts == 1  # se reintenta más tarde (backoff)
    job.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    queue.run_one(db, {"x": boom})
    assert db.get(Job, j1.id).status == "failed"
    assert calls["n"] == 2


def test_crypto_roundtrip():
    enc = crypto.encrypt("secreto-oauth")
    assert "secreto" not in enc
    assert crypto.decrypt(enc) == "secreto-oauth"
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt("basura")


def test_learning_confidence_levels():
    assert classify(3, 2.0, 1.0) == "observacion_preliminar"
    assert classify(6, 1.1, 0.7) == "patron_repetido"
    assert classify(15, 1.5, 0.8) == "hipotesis_en_evaluacion"
    assert classify(30, 1.0, 0.5) == "observacion_preliminar"  # sin efecto claro no hay patrón


def test_heuristic_director_and_hook():
    segs = [seg(i * 5, i * 5 + 5, "mi pyme tenía un problema de margen y flujo de caja con cada cliente") for i in range(8)]
    plan = HeuristicEditorial().plan(segs, 40)
    assert plan.director == "empresarial"
    assert plan.editorial_decision == "publish" and plan.clips
    assert classify_hook("¿Sabías esto?") == "pregunta"
    empty = HeuristicEditorial().plan([seg(0, 2, "hola")], 2)
    assert empty.editorial_decision == "discard"


def test_scheduler_respects_gap_and_daily_max(db):
    acc = Account(platform="tiktok", account_name="a")
    db.add(acc)
    db.commit()
    now = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)  # 06:00 en Santiago (verano, UTC-3)
    slots = suggest_slots(db, acc, 6, now=now)
    assert len(slots) == 6
    for a, b in zip(slots, slots[1:]):
        assert b - a >= timedelta(minutes=120)
    by_day = {}
    for s in slots:
        by_day.setdefault(s.date(), 0)
        by_day[s.date()] += 1
    assert max(by_day.values()) <= 3
    # Un horario ya ocupado no se vuelve a proponer
    import uuid

    from app.database.models import Clip, Recording
    rec = Recording(original_filename="r.mp4")
    db.add(rec)
    db.flush()
    clip = Clip(recording_id=rec.id, start_time=0, end_time=30, selected_text="x")
    db.add(clip)
    db.flush()
    db.add(PublishingJob(clip_id=clip.id, account_id=acc.id, scheduled_at=slots[0],
                         idempotency_key=str(uuid.uuid4()), publishing_status="waiting"))
    db.commit()
    again = suggest_slots(db, acc, 3, now=now)
    assert slots[0] not in again
    assert all(abs(s - slots[0]) >= timedelta(minutes=120) for s in again)
