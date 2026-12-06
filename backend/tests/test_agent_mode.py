"""Edición desde el chat de Claude Code: transcribir → el agente escribe plan.json → procesar y exportar."""
from __future__ import annotations

import json

from app import cli
from app.services import editorial, transcription

from .conftest import SEGMENTS, make_video

COPY = {"title": "El error de vender más", "description": "Vender más no siempre es ganar más.",
        "hashtags": ["#pymes", "#negocios"]}


def _plan(first: int, last: int) -> dict:
    return {"director": "empresarial", "subject": "Márgenes en pymes", "central_idea": "Medir antes de vender",
            "target_audience": "Dueños de pymes", "hook": "La mayoría de las pymes",
            "editorial_decision": "publish", "reasoning": "Idea completa y útil",
            "clips": [{"first_segment": first, "last_segment": last, "hook": "La mayoría de las pymes",
                       "hook_overlay": {"kicker": "Pymes", "text": "El error que más plata cuesta", "highlight": "plata"},
                       "topic": "margen", "hook_type": "error_comun", "narrative_structure": "problema_solucion",
                       "reasoning": "Problema y solución en un solo bloque",
                       "tiktok": COPY, "instagram": {**COPY, "title": "Vender más no es ganar más"}}]}


def test_transcribe_writes_brief_and_transcript(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    out = tmp_path / "trabajo"
    assert cli.main(["transcribe", str(video), "--out", str(out)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["segments"] == len(SEGMENTS)
    saved = json.loads((out / "transcripcion.json").read_text(encoding="utf-8"))
    assert saved["segments"][0]["words"], "debe guardar marcas por palabra para los subtítulos"
    brief = (out / "para_el_agente.md").read_text(encoding="utf-8")
    assert "Director ejecutivo" in brief and "[0] (" in brief and str(out / "plan.json") in brief


def test_process_with_agent_plan_exports_clips(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work)]) == 0
    capsys.readouterr()
    # la transcripción guardada debe bastar: se borra la fuente del transcriptor de prueba
    (tmp_path / "grabacion.mp4.transcript.json").unlink()
    (work / "plan.json").write_text(json.dumps(_plan(0, len(SEGMENTS) - 1)), encoding="utf-8")

    rc = cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"),
                   "--plan", str(work / "plan.json"), "--export", str(salida)])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed", report
    assert report["llm_tokens"] == {}, "el modo agente no gasta tokens de API"
    assert (salida / "clip-1.mp4").stat().st_size > 10_000
    textos = (salida / "textos.md").read_text(encoding="utf-8")
    assert "El error de vender más" in textos and "Vender más no es ganar más" in textos and "#pymes" in textos
    assert transcription.get_transcriber().name == "fake"  # proveedor original de la transcripción guardada
    assert editorial.get_editorial().name == "agente"


def test_invalid_plan_is_rejected_before_processing(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work = tmp_path / "trabajo"
    cli.main(["transcribe", str(video), "--out", str(work)])
    (work / "plan.json").write_text(json.dumps(_plan(0, 99)), encoding="utf-8")
    rc = cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"),
                   "--plan", str(work / "plan.json")])
    assert rc == 1
    assert "fuera de la transcripción" in capsys.readouterr().err
    (work / "plan.json").write_text("{no es json", encoding="utf-8")
    assert cli.main(["process", str(video), "--plan", str(work / "plan.json")]) == 1
