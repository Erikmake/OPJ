"""Proveedor Claude con el cliente simulado (sin llamadas reales ni costo)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import pytest

from app.services import editorial
from app.services.transcription import Segment


def _segments():
    return [Segment(i * 5.0, i * 5.0 + 5, f"frase {i} sobre inteligencia artificial") for i in range(10)]


def _response(director="tecnologia", stop="end_turn"):
    copy = editorial._CopyModel(title="La IA no te quita el trabajo", description="d", hashtags=["#ia"])
    plan = editorial._PlanModel(
        director=director, subject="IA", central_idea="c", target_audience="pymes", hook="h",
        editorial_decision="publish", reasoning="r",
        clips=[editorial._ClipModel(first_segment=1, last_segment=7, hook="frase 1", topic="ia",
                                    hook_overlay=editorial._HookModel(text="La IA no te quita el trabajo"),
                                    hook_type="opinion", narrative_structure="opinion", reasoning="r",
                                    tiktok=copy, instagram=copy)])
    return SimpleNamespace(parsed_output=plan, stop_reason=stop, model="claude-opus-5-5",
                           usage=SimpleNamespace(input_tokens=1200, output_tokens=300))


def test_claude_provider_maps_structured_output():
    with mock.patch("anthropic.Anthropic") as cls:
        cls.return_value.beta.messages.parse.return_value = _response()
        prov = editorial.ClaudeEditorial("claude-opus-5-5", "medium")
        plan = prov.plan(_segments(), 50)
        kwargs = cls.return_value.beta.messages.parse.call_args.kwargs
    assert plan.director == "tecnologia" and len(plan.clips) == 1
    assert plan.clips[0].copy["tiktok"].title.startswith("La IA")
    assert plan.usage == {"model": "claude-opus-5-5", "input_tokens": 1200, "output_tokens": 300}
    assert kwargs["model"] == "claude-opus-5-5"
    assert "[3] (15.0–20.0s)" in kwargs["messages"][0]["content"]  # el modelo ve segmentos numerados
    assert "Manual de voz" in kwargs["system"]


def test_claude_provider_unknown_director_and_refusal():
    with mock.patch("anthropic.Anthropic") as cls:
        cls.return_value.beta.messages.parse.return_value = _response(director="inventado")
        assert editorial.ClaudeEditorial("m", "low").plan(_segments(), 50).director == "observador"
        cls.return_value.beta.messages.parse.return_value = _response(stop="refusal")
        with pytest.raises(RuntimeError):
            editorial.ClaudeEditorial("m", "low").plan(_segments(), 50)
