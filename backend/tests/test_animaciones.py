"""Animaciones: escena, pantalla completa, audios animados, reglas del plan y pistas para los directores."""
from __future__ import annotations

import shutil

import pytest

from app import config
from app.services import animations, remotion_layer
from app.services.editorial import PlanFileError, _AudioModel, _OverlayModel, _validate_new_overlay, _validate_scenes
from app.services.material import AudioClip
from app.services.overlays import build_overlay_layer, build_overlay_scene
from app.services.transcription import Segment, Word

from .test_remotion import _scene

FLOW = {"type": "flow", "title": "Cómo", "items": ["Reunir", "Comprar", "Vender"], "icons": ["dinero", "martillo", "casa"]}
TIME = {"type": "timeline", "points": [{"value": "2013", "label": "primera"}, {"value": "Hoy", "label": "Zoom"}]}
RING = {"type": "ring", "value": "50 %", "label": "mínimo"}
ICON = {"type": "icon", "icon": "documento", "text": "Informe"}
MAP = {"type": "map", "value": "1.000", "label": "al mes", "places": ["Santiago"], "full": True}
ALL = [FLOW, TIME, RING, ICON, MAP]


def test_scene_has_the_new_animations():
    items = _scene([(s, 3 + 3 * i, 6 + 3 * i) for i, s in enumerate(ALL)])["items"]
    by = {i["type"]: i for i in items}
    assert list(by) == ["flow", "timeline", "ring", "icon", "map"]
    assert by["ring"]["target"] == 50 and by["timeline"]["points"][0]["value"] == "2013"
    assert by["map"]["places"][0]["lat"] == pytest.approx(-33.45) and by["map"]["full"]


def test_full_screen_windows_are_merged_so_the_background_does_not_blink():
    sc = _scene([({**FLOW, "full": True}, 3, 6), ({**ICON, "full": True}, 6.3, 9), ({**RING, "full": True}, 15, 18), (TIME, 20, 23)])
    assert sc["backdrops"] == [{"start": 3, "end": 9}, {"start": 15, "end": 18}]


def test_audio_card_scenes_replace_the_still_text_and_cover_the_whole_audio():
    card = {"text": "quieto", "timed_scenes": [(MAP, 10.4), (ICON, 13.0)]}
    sc = _scene([({"type": "label", "text": "antes"}, 8, 11)], cards=[(card, 10.0, 16.0)])
    assert sc["cards"] == []
    assert [(i["type"], i["start"], i["end"]) for i in sc["items"]] == [("label", 8, 10.0), ("map", 10.0, 13.0), ("icon", 13.0, 16.0)]
    assert sc["backdrops"][0]["start"] < 10 and sc["backdrops"][0]["end"] > 16


def test_without_remotion_the_information_is_still_shown():
    from app.services.overlays import TimedOverlay
    timed = [TimedOverlay(s, 3 + 3 * i, 6 + 3 * i) for i, s in enumerate(ALL)]
    _, events = build_overlay_layer(None, timed, config.video_config(), 1080, 30.0, 0.0,
                                    cards=[({"timed_scenes": [(ICON, 25.0)]}, 25.0, 28.0)])
    text = "\n".join(events)
    for expected in ("Comprar", "2013", "50", "Informe", "1.000"):
        assert expected in text


@pytest.mark.parametrize("bad, msg", [
    ({"type": "flow", "items": ["uno"]}, "2 a 4 pasos"),
    ({**FLOW, "icons": ["dinero"]}, "un ícono por paso"),
    ({"type": "timeline", "points": [{"value": "2013"}]}, "2 a 4 hitos"),
    ({"type": "ring", "value": "150"}, "entre 0 y 100"),
    ({"type": "icon", "icon": "cohete", "text": "x"}, "ícono desconocido"),
    ({**MAP, "places": ["Atlántida"]}, "config/mapa.yaml"),
    ({**MAP, "full": False}, "no cabe en la franja"),
])
def test_plan_rules_explain_what_is_missing(bad, msg):
    with pytest.raises(PlanFileError, match=msg):
        _validate_new_overlay(1, _OverlayModel(at_segment=0, **bad), None)


def _clip(n):
    return AudioClip(name="v.wav", path=None, duration=5.0, segments=[Segment(0, 5, "x", [Word(i, i + .5, "x") for i in range(n)])])


def test_audio_scene_rules():
    def audio(*scenes, at=3):
        return _AudioModel(file="v.wav", at_segment=at, card={"scenes": list(scenes)})

    _validate_scenes(1, audio({**MAP, "at_word": 0}, {**ICON, "at_word": 5}), _clip(8))
    for bad, msg in [(audio({**ICON, "at_word": 9}), "at_word"), (audio({**ICON, "at_word": 4}, {**MAP, "at_word": 4}), "at_word"),
                     (audio(ICON, at=None), "abre el video"), (audio({"type": "cta", "title": "x"}), "no admiten")]:
        with pytest.raises(PlanFileError, match=msg):
            _validate_scenes(1, bad, _clip(8))


@pytest.mark.parametrize("text, kind", [
    ("Ya que en Chile se están rematando al mes mil viviendas", "map"),
    ("Reunir fondos para ir, comprar las propiedades y venderla", "flow"),
    ("La compré en el año 2013", "timeline"),
    ("Sube un 40 por ciento", "ring"),
    ("La rentabilidad es muy alta, del 50 al 100%", "compare"),
    ("son cuatro formas que tengo para ganar dinero", "list"),
])
def test_hints_match_what_was_said(text, kind):
    assert any(f"`{kind}`" in h for h in animations.hints_for(text))


def test_no_hints_for_small_talk():
    assert animations.advice([Segment(0, 1, "Chao, que estén bien", [])]) == ""


@pytest.mark.skipif(not (shutil.which("node") and remotion_layer.available()), reason="sin Remotion")
def test_remotion_draws_a_full_screen_that_covers_the_face(tmp_path):
    from PIL import Image
    from app.services.overlays import TimedOverlay
    timed = [TimedOverlay({**s, "full": True}, 0.4 + 0.85 * i, 1.25 + 0.85 * i) for i, s in enumerate(ALL)]
    sc = build_overlay_scene(None, timed, config.video_config(), 5.0, 0.0)
    pattern = str(remotion_layer.render_layer(sc, [], 5.0, tmp_path / "capa", config.video_config()))
    assert {Image.open(pattern % i).mode for i in range(150)} == {"RGBA"}  # si cambia a mitad, FFmpeg corta la imagen
    assert Image.open(pattern % 3).convert("RGBA").getpixel((40, 1700))[3] == 0      # antes: se ve la cara
    assert Image.open(pattern % 60).convert("RGBA").getpixel((40, 1700))[3] >= 253   # durante: tapada
    assert Image.open(pattern % 148).convert("RGBA").getpixel((40, 1700))[3] == 0    # después: se ve de nuevo


def test_opaque_frames_get_transparency_back(tmp_path):
    from PIL import Image
    Image.new("RGB", (4, 4), "red").save(tmp_path / "a.png")
    remotion_layer._ensure_alpha(tmp_path / "a.png")
    assert Image.open(tmp_path / "a.png").mode == "RGBA"


# ----------------------------------------------------------------------------- video narrado sin cara
def _narrated(**extra):
    from .test_audios_aparte import GOOD, lib_with
    lib = lib_with(g=GOOD, h=("hay cuatro formas de ganar dinero", 40.0))
    return {"ranges": [[4, 6]], "voice_only": True, "audios": [
        {"file": "g"}, {"file": "h", "at_segment": 4, "card": {"scenes": [ICON]}}], **extra}, lib


def test_voice_only_plan_rules(tmp_path):
    from .test_audios_aparte import _validate
    clip, lib = _narrated()
    assert _validate(tmp_path, clip, lib).clips[0].voice_only
    for extra, msg in [({"ranges": [[0, 2], [4, 6]]}, "uno por cada tramo"), ({"overlays": [{**ICON, "at_segment": 4}]}, "no sale la cara")]:
        with pytest.raises(PlanFileError, match=msg):
            _validate(tmp_path, _narrated(**extra)[0], lib)


def test_voice_only_counts_and_quotes_only_the_audios(tmp_path):
    from app.services.clip_selector import validate_proposals
    from .test_audios_aparte import prop, seg
    clip, lib = _narrated()
    p = prop([(4, 11)], [{"file": "g", "at_segment": None}, {"file": "h", "at_segment": 4}])  # 80 s de original: no cuentan
    p.voice_only = True
    cut = validate_proposals([p], [seg(i * 10, i * 10 + 10) for i in range(12)], 120.0, lib)[0]
    assert cut.ranges == [(4, 11)] and "cuatro formas" in cut.text and len(cut.inserts) == 2


@pytest.mark.skipif(not (shutil.which("node") and remotion_layer.available()), reason="sin Remotion")
def test_hook_card_is_drawn_over_the_backdrop(tmp_path):
    from PIL import Image
    sc = build_overlay_scene(None, [], config.video_config(), 1.0, 0.0, cards=[({"text": "MIL VIVIENDAS"}, 0.0, 1.0)])
    sc["backdrops"] = [{"start": 0, "end": 1.0, "tone": 0}]
    pattern = str(remotion_layer.render_layer(sc, [], 1.0, tmp_path / "capa", config.video_config()))
    assert Image.open(pattern % 15).convert("L").getextrema()[1] > 200  # sin el texto solo hay fondo oscuro
