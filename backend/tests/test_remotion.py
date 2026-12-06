"""Capa de Remotion: la escena (datos de gancho, gráficos y tarjetas) y el render de punta a punta."""
from __future__ import annotations

import json
import subprocess

import numpy as np
import pytest

from app import cli, config
from app.services import remotion_layer
from app.services.overlays import TimedOverlay, build_overlay_scene
from app.services.transcription import Word

from .conftest import make_video
from .test_edicion_completa import _plan


def _scene(specs, hook=None, total=30.0, hook_seconds=2.0, cards=None):
    timed = [TimedOverlay(s, a, b) for s, a, b in specs]
    return build_overlay_scene(hook, timed, config.video_config(), total, hook_seconds, cards=cards)


def test_scene_has_every_overlay_type_with_clean_data():
    sc = _scene([
        ({"type": "stat", "value": "≈ $250 millones", "label": "al mes"}, 3, 6),
        ({"type": "counter", "value": "1.000", "suffix": " casos", "label": "al mes"}, 6, 9),
        ({"type": "bars", "title": "Rent.", "bars": [{"label": "Mín", "value": 50, "display": "50 %"},
                                                       {"label": "Máx", "value": 100}]}, 9, 12),
        ({"type": "list", "title": "Pasos", "items": ["a", "b", "c", "d", "e"]}, 12, 16),
        ({"type": "label", "text": "Forma 1"}, 16, 19),
        ({"type": "compare", "left": {"value": "6 m", "label": "rápido"}, "right": {"value": "14 m"}}, 19, 23),
        ({"type": "image", "text": "Pie", "mode": "card", "path": "x.jpg"}, 23, 26),
    ], hook={"text": "1.000 propiedades al mes", "kicker": "Chile", "highlight": "1.000"})
    kinds = [i["type"] for i in sc["items"]]
    assert kinds == ["stat", "counter", "bars", "list", "label", "compare", "image"]
    by = {i["type"]: i for i in sc["items"]}
    assert by["counter"]["target"] == 1000 and by["counter"]["decimals"] == 0 and by["counter"]["suffix"] == " casos"
    assert by["bars"]["bars"][1]["display"] == "100" and by["list"]["items"] == ["a", "b", "c", "d"]  # máx. 4
    assert by["image"]["mode"] == "card" and by["image"]["top"] == sc["zoneY"] + sc["imageCardH"] + 46
    assert sc["hook"]["seconds"] == 2.0 and sc["hook"]["highlight"] == "1.000"
    json.dumps(sc)  # debe poder escribirse como JSON


def test_scene_drops_invalid_overlays_and_waits_for_the_hook():
    sc = _scene([
        ({"type": "counter", "value": "mucho"}, 3, 6),             # sin número
        ({"type": "compare", "left": {"value": "1"}}, 3, 6),        # falta un lado
        ({"type": "image", "mode": "card"}, 3, 6),                  # sin pie de foto: solo la dibuja FFmpeg
        ({"type": "stat", "value": "5", "label": "x"}, 0.5, 3.5),   # empieza durante el gancho
    ], hook={"text": "Gancho"})
    assert [i["type"] for i in sc["items"]] == ["stat"]
    assert sc["items"][0]["start"] >= 2.0 + 0.25 - 1e-6


def test_scene_cards_and_hook_card():
    sc = _scene([], hook=None, cards=[({"text": "Mil propiedades", "kicker": "Dato", "highlight": "Mil"}, 0.0, 3.0),
                                      ({"text": "", "kicker": ""}, 4.0, 5.0)])
    assert sc["hook"] is None and len(sc["cards"]) == 1 and sc["cards"][0]["end"] == 3.0


def test_props_carry_words_and_caption_style():
    props = remotion_layer.build_props({"hook": None, "items": [], "cards": []}, [Word(0.0, 0.5, "hola")], 4.0,
                                       config.video_config())
    assert props["total"] == 4.0 and props["words"] == [[0.0, 0.5, "hola"]]
    assert props["captions"]["enabled"] and props["captions"]["perChunk"] == 3


def _yellow_pixels(video, t, crop):
    w, h, x, y = crop
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf",
                          f"crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(int)
    return int(((a[:, 0] > 220) & (a[:, 1] > 180) & (a[:, 2] < 90)).sum())


@pytest.mark.skipif(not remotion_layer.available(), reason="Remotion no está instalado (npm install en remotion/)")
def test_full_edit_with_remotion_layer(tmp_path, capsys):
    config.video_config()["style"]["engine"] = "remotion"
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work)]) == 0
    capsys.readouterr()
    plan = _plan(first_segment=0, last_segment=4, ranges=[[0, 4]], overlays=[
        {"type": "stat", "at_segment": 2, "seconds": 3, "value": "1.000", "label": "al mes"}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"), "--plan",
                     str(work / "plan.json"), "--export", str(salida)]) == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed" and report["clips"][0]["qc_passed"], report
    out = salida / "clip-1.mp4"
    # el gancho (primeros 2 s) lleva el marcador amarillo arriba; con el motor ASS no hay amarillo sólido tan grande
    assert _yellow_pixels(out, 1.2, (1080, 700, 0, 100)) > 3000
