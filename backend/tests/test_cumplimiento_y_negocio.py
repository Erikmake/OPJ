"""Revisor de cumplimiento, consultas y ventas por video, fichas del guionista y reporte de mezcla."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app import cli, config
from app.database.models import (
    Account,
    AuditEvent,
    Clip,
    Lead,
    MetricSnapshot,
    Publication,
    PublishingJob,
    Recording,
    Script,
    ScriptCard,
)
from app.services import business, compliance, publishing
from app.services.learning import build_dataset
from app.services.topics import topic_for_director, topics

from .conftest import AUTH

REPO = Path(__file__).resolve().parents[2]
NOW = datetime.now(timezone.utc)


def _clip(db, text="Revisa las bases completas antes de postular.", director="estrategia", caption="Bases") -> Clip:
    rec = Recording(original_filename="r.mp4", status="processed")
    db.add(rec)
    db.flush()
    clip = Clip(recording_id=rec.id, start_time=0, end_time=30, selected_text=text, director=director,
                hook="Una licitación se pierde por un papel.", status="pending_review", duration=40)
    db.add(clip)
    db.flush()
    for platform in ("tiktok", "instagram"):
        db.add(Script(clip_id=clip.id, platform=platform, title=caption, description="", hashtags=["#chile"]))
    db.flush()
    return clip


def _acc(db, name, platform="tiktok") -> Account:
    acc = Account(platform=platform, account_name=name, publish_method="assisted")
    db.add(acc)
    db.flush()
    return acc


def _publish(db, clip, acc, views=None, when=None) -> Publication:
    job = PublishingJob(clip_id=clip.id, account_id=acc.id, idempotency_key=f"t:{clip.id}:{acc.id}",
                        scheduled_at=NOW, publishing_status="published",
                        tracking_code=publishing.new_tracking_code(db))
    db.add(job)
    db.flush()
    pub = Publication(publishing_job_id=job.id, account_id=acc.id, clip_id=clip.id, platform=acc.platform,
                      published_at=when or NOW - timedelta(days=1), simulated=True)
    db.add(pub)
    db.flush()
    if views is not None:
        db.add(MetricSnapshot(publication_id=pub.id, checkpoint="72h", views=views))
        db.flush()
    return pub


# --------------------------------------------------------------------------- 1. revisor de contenido
@pytest.mark.parametrize("text,rule,severity", [
    ("Su RUT es 12.345.678-9 y aparece en el aviso", "rut", "bloqueo"),
    ("La causa rol C-1234-2024 del juzgado", "rol_causa", "bloqueo"),
    ("Con esto tienes ganancia asegurada", "promesa_ganancia", "bloqueo"),
    ("Yo tomo 500 mg de esto en la mañana", "dosis", "bloqueo"),
    ("Ese tipo es un estafador", "acusacion_delito", "advertencia"),
    ("El abogado Juan Pérez cobró el remanente", "nombre_en_critica", "advertencia"),
    ("Esa base es una mierda", "groseria", "advertencia"),
])
def test_content_rules(text, rule, severity):
    found = {f.rule: f.severity for f in compliance.check_text(text)}
    assert found.get(rule) == severity


def test_clean_text_passes():
    assert compliance.check_text("La licitación pedía una garantía de seriedad y nadie la leyó. "
                                 "Mándame el ID de la licitación y te digo qué te falta.") == []


def test_blocked_content_needs_a_reason(db):
    clip = _clip(db, text="Si compras en remate tienes rentabilidad garantizada.")
    acc = _acc(db, "@nike")
    with pytest.raises(publishing.ComplianceError) as exc:
        publishing.approve_clip(db, clip, [acc.id])
    assert any(f.rule == "promesa_ganancia" for f in exc.value.findings)
    assert db.scalar(select(PublishingJob)) is None

    jobs = publishing.approve_clip(db, clip, [acc.id], override_reason="El texto se corrige en la descripción")
    assert len(jobs) == 1 and clip.status == "approved"
    assert any(f["rule"] == "promesa_ganancia" for f in clip.qc_report["compliance"])
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "compliance_override"))
    assert ev.details["reason"].startswith("El texto")


def test_warnings_do_not_block(db):
    clip = _clip(db, text="Ese martillero es un ladrón, mira el aviso.")
    acc = _acc(db, "@nike")
    publishing.approve_clip(db, clip, [acc.id])
    assert clip.status == "approved"
    assert [f["rule"] for f in clip.qc_report["compliance"]] == ["acusacion_delito"]


# --------------------------------------------------------------------------- 1. duplicados y cuentas
def test_same_clip_one_account_per_platform(db):
    clip = _clip(db)
    tk1, tk2, ig = _acc(db, "@nike"), _acc(db, "@nike.cuentas"), _acc(db, "@nike_ig", "instagram")
    with pytest.raises(publishing.ComplianceError):
        publishing.approve_clip(db, clip, [tk1.id, tk2.id])
    jobs = publishing.approve_clip(db, clip, [tk1.id, ig.id])  # una por plataforma: permitido
    assert len(jobs) == 2
    with pytest.raises(publishing.ComplianceError) as exc:
        publishing.approve_clip(db, clip, [tk2.id])  # ya va en @nike
    assert "@nike" in str(exc.value)
    # Volver a aprobar en la misma cuenta no es duplicado (la idempotencia lo maneja)
    assert len(publishing.approve_clip(db, clip, [tk1.id])) == 1
    # Si se rechaza, el clip queda libre para otra cuenta
    publishing.reject_clip(db, clip)
    clip.status = "pending_review"
    assert len(publishing.approve_clip(db, clip, [tk2.id])) == 1


def test_account_incidents(db):
    clip = _clip(db)
    acc = _acc(db, "@nike")
    inc = compliance.add_incident(db, acc, "suspension", "Suspendida por 7 días")
    with pytest.raises(publishing.ComplianceError):
        publishing.approve_clip(db, clip, [acc.id])
    inc.resolved_at = NOW
    compliance.add_incident(db, acc, "video_bajado", "Bajaron el video del remate")
    publishing.approve_clip(db, clip, [acc.id])
    assert any(f["rule"] == "cuenta_video_bajado" and f["severity"] == "advertencia"
               for f in clip.qc_report["compliance"])
    with pytest.raises(ValueError):
        compliance.add_incident(db, acc, "inventado")


def test_api_compliance_and_tracking_code(client, db):
    clip = _clip(db, text="Su RUT es 12.345.678-9")
    tk1, tk2 = _acc(db, "@a"), _acc(db, "@b")
    db.commit()
    r = client.get(f"/api/clips/{clip.id}/compliance?account_ids={tk1.id},{tk2.id}", headers=AUTH).json()
    assert r["blocked"] and {f["rule"] for f in r["findings"]} >= {"rut", "duplicado"}
    r = client.post(f"/api/clips/{clip.id}/approve", headers=AUTH, json={"account_ids": [str(tk1.id)]})
    assert r.status_code == 409 and r.json()["detail"]["findings"][0]["rule"] == "rut"
    r = client.post(f"/api/clips/{clip.id}/approve", headers=AUTH,
                    json={"account_ids": [str(tk1.id)], "override_reason": "El RUT es de la empresa, público"})
    assert r.status_code == 200, r.text
    code = r.json()["jobs"][0]["tracking_code"]
    assert re.fullmatch(r"[A-Z2-9]{5}", code)

    r = client.post(f"/api/accounts/{tk1.id}/incidents", headers=AUTH, json={"kind": "advertencia", "detail": "x"})
    assert r.status_code == 200
    assert client.get(f"/api/accounts/{tk1.id}/incidents", headers=AUTH).json()[0]["kind"] == "advertencia"


def test_tracking_code_in_caption(db, monkeypatch):
    clip = _clip(db)
    acc = _acc(db, "@nike")
    job = publishing.approve_clip(db, clip, [acc.id])[0]
    assert job.tracking_code not in publishing.caption_for(db, job, "tiktok")
    monkeypatch.setitem(config.publishing_config(), "tracking_code_in_caption", True)
    assert f"código {job.tracking_code}" in publishing.caption_for(db, job, "tiktok")


# --------------------------------------------------------------------------- 2. consultas y ventas
def test_leads_by_code(db, client):
    clip = _clip(db)
    acc = _acc(db, "@nike")
    pub = _publish(db, clip, acc)
    code = db.get(PublishingJob, pub.publishing_job_id).tracking_code
    lead = business.record_lead(db, code=code.lower())
    assert lead.clip_id == clip.id and lead.account_id == acc.id and lead.product == "licitacion_pro"
    business.update_lead(db, lead, status="cliente", amount_clp=30000)
    with pytest.raises(business.BusinessError):
        business.record_lead(db, code="ZZZZZ")
    with pytest.raises(business.BusinessError):
        business.update_lead(db, lead, status="raro")
    db.commit()
    r = client.post("/api/leads", headers=AUTH, json={"clip_id": str(clip.id), "note": "pregunta precio"})
    assert r.status_code == 200 and r.json()["product"] == "licitacion_pro"
    assert len(client.get("/api/leads", headers=AUTH).json()) == 2


# --------------------------------------------------------------------------- 3. reporte de mezcla
def test_topics_match_editorial_line():
    table = (REPO / "instructions" / "linea_editorial.md").read_text(encoding="utf-8")
    shares = [int(x) for x in re.findall(r"\|\s*(\d+) %\s*\|", table)]
    assert sorted(shares) == sorted(t["share"] for t in topics().values())
    assert sum(t["share"] for t in topics().values()) == 100
    directors = set(config.directors_config()["directors"])
    for t in topics().values():
        assert set(t["directors"]) <= directors
    assert topic_for_director("remates") == "remates" and topic_for_director("inversiones") == "otros"


def test_mix_report(db, client):
    tk, ig = _acc(db, "@nike"), _acc(db, "@nike_ig", "instagram")
    for i, director in enumerate(["estrategia", "estrategia", "remates", "estilo_vida"]):
        c = _clip(db, director=director)
        _publish(db, c, tk if i % 2 == 0 else ig, views=100 * (i + 1))
    old = _clip(db, director="tecnologia")
    _publish(db, old, tk, when=NOW - timedelta(days=30))  # fuera de la semana
    lic = db.scalars(select(Clip).where(Clip.director == "estrategia")).first()
    business.record_lead(db, clip_id=lic.id, status="cliente", amount_clp=30000)
    compliance.add_incident(db, tk, "advertencia", "aviso de prueba")
    db.commit()

    r = business.mix_report(db, days=7)
    assert r["publications"] == 4
    by = {t["topic"]: t for t in r["topics"]}
    assert by["licitaciones"]["real_pct"] == 50.0 and by["licitaciones"]["target_pct"] == 35
    assert by["licitaciones"]["clientes"] == 1 and by["licitaciones"]["median_views"] == 150
    assert by["ia"]["publications"] == 0 and by["negocios"]["gap_pct"] == -25.0
    assert r["totals"]["ventas_clp"] == 30000 and r["incidents"][0]["kind"] == "advertencia"
    text = business.format_mix_report(r)
    assert "Licitaciones y Compra Ágil" in text and "falta" in text and "$30.000" in text
    assert client.get("/api/report/mix?days=7", headers=AUTH).json()["publications"] == 4
    assert cli.main(["reporte", "--dias", "7"]) == 0


# --------------------------------------------------------------------------- 4. fichas del guionista
def test_cards_link_and_performance(db, tmp_path, client):
    f = tmp_path / "fichas.json"
    f.write_text(json.dumps({"fichas": [
        {"code": "G-20261210-01", "session_date": "2026-12-10", "topic": "licitaciones",
         "hook": "Mi primo tenía 150 observaciones en una licitación.", "points": ["a", "b", "c"],
         "story_ref": "El primo y las observaciones"},
        {"code": "G-20261210-02", "topic": "remates", "hook": "Un remanente se reclama a nombre del dueño.",
         "story_ref": "El remanente"},
    ]}), encoding="utf-8")
    assert cli.main(["fichas", "cargar", str(f)]) == 0
    db.expire_all()
    assert db.scalar(select(ScriptCard).where(ScriptCard.code == "G-20261210-01")).topic == "licitaciones"
    with pytest.raises(business.BusinessError):
        business.load_cards(db, [{"code": "X", "hook": "h", "topic": "cripto"}])

    tk = _acc(db, "@nike")
    c1 = _clip(db)
    business.link_card(db, c1, "G-20261210-01")
    pub = _publish(db, c1, tk, views=900)
    business.record_lead(db, clip_id=c1.id)
    c2 = _clip(db, director="remates")
    db.commit()
    r = client.post(f"/api/clips/{c2.id}/card", headers=AUTH, json={"code": "G-20261210-02"})
    assert r.status_code == 200

    perf = {p["code"]: p for p in business.card_performance(db)}
    assert perf["G-20261210-01"]["status"] == "recorded" and perf["G-20261210-01"]["median_views"] == 900
    assert perf["G-20261210-01"]["consultas"] == 1 and perf["G-20261210-02"]["publications"] == 0
    stories = business.story_performance(db)
    assert stories[0]["story_ref"] == "El primo y las observaciones"
    assert cli.main(["fichas", "rendimiento"]) == 0

    # El analista aprende por tema y por historia
    row = next(r for r in build_dataset(db) if r["publication_id"] == str(pub.id))
    assert row["features"]["topic"] == "licitaciones"
    assert row["features"]["story"] == "El primo y las observaciones"


def test_plan_file_accepts_card():
    from app.services.editorial import _ClipModel

    assert "card" in _ClipModel.model_fields
    skill = (REPO / ".claude" / "skills" / "guionista" / "SKILL.md").read_text(encoding="utf-8")
    assert "fichas cargar" in skill and "reporte" in skill


def test_cli_lead_and_incident(db):
    clip = _clip(db)
    acc = _acc(db, "@nike")
    pub = _publish(db, clip, acc)
    code = db.get(PublishingJob, pub.publishing_job_id).tracking_code
    db.commit()
    assert cli.main(["consulta", "--codigo", code, "--estado", "cliente", "--monto", "30000"]) == 0
    assert cli.main(["consulta", "--codigo", "NOEXI"]) == 1
    assert cli.main(["incidente", "@nike", "--tipo", "restriccion", "--detalle", "sin live"]) == 0
    assert cli.main(["incidente", "@nike", "--resolver"]) == 0
    db.expire_all()
    assert db.scalar(select(Lead)).amount_clp == 30000
