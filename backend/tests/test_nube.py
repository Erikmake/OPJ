"""Fallos de producción: errores visibles, planes de la API validados, claves de ejemplo y texto de los gráficos."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from app.config import REPO_ROOT, Settings
from app.database.models import Clip, Recording
from app.services import compliance, editorial, pipeline, queue, storage
from app.services.transcription import Segment, Word
from sqlalchemy import select

from .conftest import make_video


def _enqueue(db, video: Path, attempts: int = 1) -> Recording:
    rec = Recording(original_filename=video.name, status="uploaded")
    db.add(rec)
    db.flush()
    rec.storage_key = f"originals/{rec.id}.mp4"
    storage.get_storage().put_file(rec.storage_key, video)
    queue.enqueue(db, "process_recording", {"recording_id": str(rec.id)}, max_attempts=attempts)
    db.commit()
    return rec


HANDLERS = {"process_recording": pipeline.process_recording}


def test_editorial_failure_is_visible_on_the_recording(db, tmp_path):
    video = make_video(tmp_path / "v.mp4", duration=25)
    provider = mock.Mock()
    provider.plan.side_effect = RuntimeError("Error de la API de Claude (400)")
    editorial.set_editorial(provider)
    rec = _enqueue(db, video)
    assert queue.run_one(db, HANDLERS).status == "failed"
    db.refresh(rec)
    assert rec.status == "failed" and "API de Claude (400)" in rec.error_message


def test_recording_fails_when_no_clip_could_be_rendered(db, tmp_path):
    rec = _enqueue(db, make_video(tmp_path / "v.mp4", duration=25))
    with mock.patch.object(pipeline, "render_clip", side_effect=RuntimeError("sin espacio en disco")):
        queue.run_one(db, HANDLERS)
    db.refresh(rec)
    assert rec.status == "failed" and "sin espacio en disco" in rec.error_message
    assert db.scalar(select(Clip)).status == "render_failed"


# --- planes de la API
def _response(first_word_dropped: int):
    copy = editorial._CopyModel(title="t", description="d", hashtags=["#ia"])
    plan = editorial._PlanModel(
        director="tecnologia", subject="IA", central_idea="c", target_audience="p", hook="h", editorial_decision="publish",
        reasoning="r", clips=[editorial._ClipModel(
            first_segment=0, last_segment=3, ranges=[[0, 3, first_word_dropped, 0]], hook="h", topic="ia",
            hook_overlay=editorial._HookModel(text="La IA cambia el trabajo"), hook_type="opinion", narrative_structure="opinion",
            reasoning="r", tiktok=copy, instagram=copy)])
    return SimpleNamespace(parsed_output=plan, stop_reason="end_turn", model="m",
                           usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def _segments():
    out = []
    for i in range(4):
        ws = [Word(i * 5 + k, i * 5 + k + 1, w) for k, w in enumerate("Entonces la IA cambia todo".split())]
        out.append(Segment(i * 5.0, i * 5.0 + 5, " ".join(w.word for w in ws), ws))
    return out


def test_api_plan_is_corrected_once_with_the_error():
    with mock.patch("anthropic.Anthropic") as cls:
        parse = cls.return_value.beta.messages.parse
        parse.side_effect = [_response(0), _response(1)]
        plan = editorial.ClaudeEditorial("m", "low").plan(_segments(), 20)
    assert plan.clips[0].trims == [(1, 0)]
    assert plan.usage == {"model": "m", "input_tokens": 2000, "output_tokens": 200}, "se cobran los dos intentos"
    assert "empieza con «entonces»" in parse.call_args.kwargs["messages"][0]["content"]


def test_api_plan_that_keeps_breaking_rules_is_rejected():
    with mock.patch("anthropic.Anthropic") as cls:
        cls.return_value.beta.messages.parse.return_value = _response(0)
        with pytest.raises(RuntimeError, match="no cumple las reglas"):
            editorial.ClaudeEditorial("m", "low").plan(_segments(), 20)
        assert cls.return_value.beta.messages.parse.call_count == 2


# --- cumplimiento
def test_compliance_reads_graphics_and_cards(db):
    texts = pipeline.screen_texts([{"type": "list", "title": "Datos", "items": ["RUT 12.345.678-9"]},
                                   {"type": "compare", "left": {"value": "1", "label": "a"}, "right": {"value": "2"}},
                                   {"kicker": "Dato", "text": "Ganancia asegurada"}])
    assert texts == ["Datos", "RUT 12.345.678-9", "1 a", "2", "Dato Ganancia asegurada"]
    clip = Clip(selected_text="hola", hook="hola", qc_report={"screen_texts": texts})
    found = {(f.rule, f.where) for f in compliance.check_content(db, clip) if f.severity == compliance.BLOCK}
    assert found == {("rut", "gráficos en pantalla"), ("promesa_ganancia", "gráficos en pantalla")}


# --- claves
@pytest.mark.parametrize("token", ["dev-token-cambiar", "cambia-esto-por-un-token-largo", "", "corto"])
def test_production_refuses_example_secrets(token):
    with pytest.raises(ValueError, match="API_ADMIN_TOKEN"):
        Settings(environment="production", api_admin_token=token, url_signing_secret="x" * 32, _env_file=None)
    Settings(environment="production", api_admin_token="a" * 32, url_signing_secret="x" * 32, _env_file=None)
    Settings(environment="development", api_admin_token=token, _env_file=None)


def test_worker_image_has_everything_the_editor_needs():
    docker = (REPO_ROOT / "Dockerfile.worker").read_text()
    for part in ("remotion/node_modules", "fetch_rnnoise.sh", "WhisperModel", "(cd remotion && node ensure-browser.mjs)"):
        assert part in docker
    worker = (REPO_ROOT / "render.yaml").read_text().split("type: worker")[1]
    assert "./Dockerfile.worker" in worker
