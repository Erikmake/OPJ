"""Edición completa: unir tramos en un solo video, ritmo, voz, gancho de 2 s y gráficos."""
from __future__ import annotations

import json
import subprocess

import pytest

from app import cli
from app.config import video_config
from app.services import audio_enhance, editorial, media, overlays
from app.services.captions import build_ass, build_timeline, map_time, remap_words
from app.services.clip_selector import validate_proposals
from app.services.editorial import ClipProposal, PlatformCopy
from app.services.transcription import Segment, Word

from .conftest import SEGMENTS, make_video


def seg(a, b, text="cada mes se rematan mil propiedades"):
    ws = text.split()
    step = (b - a) / len(ws)
    return Segment(a, b, text, [Word(a + i * step, a + (i + 1) * step, w) for i, w in enumerate(ws)])


def prop(ranges, **kw):
    c = PlatformCopy("t", "d", ["#x"])
    return ClipProposal(ranges[0][0], ranges[-1][1], "hook", "topic", "afirmacion", "lista", "r",
                        {"tiktok": c, "instagram": c}, ranges=ranges, hook_overlay={"text": "Gancho"}, **kw)


# ----------------------------------------------------------------------------- un solo video con varios tramos
def test_selector_joins_ranges_in_order_and_defaults_to_one_clip():
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    cuts = validate_proposals([prop([(0, 1), (4, 5)]), prop([(8, 9)])], segs, 120.0)
    assert len(cuts) == 1, "por defecto sale un solo video por grabación"
    c = cuts[0]
    assert c.ranges == [(0, 1), (4, 5)] and (c.first, c.last) == (0, 5)
    assert c.segment_indices() == [0, 1, 4, 5]
    assert len(c.spans) == 2 and c.spans[0][1] <= c.spans[1][0]


def test_selector_trims_last_range_to_the_limit_with_speedup():
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    cfg = video_config()
    limit = cfg["clips"]["max_duration"] * cfg["speed"]["max"]  # 75 s de material como máximo
    c = validate_proposals([prop([(0, 3), (5, 11)])], segs, 120.0)[0]
    assert sum(b - a for a, b in c.spans) <= limit + 0.5
    assert c.ranges[0] == (0, 3)


def test_selector_rejects_overlapping_ranges_between_clips(monkeypatch):
    monkeypatch.setitem(video_config()["clips"], "max_clips_per_recording", 3)
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    cuts = validate_proposals([prop([(0, 2)]), prop([(2, 4)]), prop([(6, 8)])], segs, 120.0)
    assert [c.ranges for c in cuts] == [[(0, 2)], [(6, 8)]]


def test_adjacent_ranges_do_not_overlap_because_of_padding():
    segs = [seg(0, 10), seg(10, 20), seg(20.05, 30), seg(30, 40)]
    c = validate_proposals([prop([(0, 1), (2, 3)])], segs, 40.0)[0]
    assert c.spans[0][1] <= c.spans[1][0]


# ----------------------------------------------------------------------------- ritmo
def test_speed_reaches_target_pace_with_caps():
    cfg = video_config()
    assert audio_enhance.choose_speed(150, cfg) == pytest.approx(185 / 150, abs=0.01)
    assert audio_enhance.choose_speed(100, cfg) == cfg["speed"]["max"]  # habla muy lento: tope 1,25×
    assert audio_enhance.choose_speed(240, cfg) == 1.0  # habla rápido: nunca se ralentiza
    assert audio_enhance.choose_speed(0, cfg) == 1.0  # sin palabras: no se toca


def test_speed_increases_to_fit_max_duration_within_cap():
    cfg = video_config()
    s = audio_enhance.choose_speed(185, cfg, total_seconds=66, max_duration=60)
    assert s == pytest.approx(1.1, abs=0.01)
    assert audio_enhance.choose_speed(185, cfg, total_seconds=200, max_duration=60) == cfg["speed"]["max"]


def test_speech_rate_and_atempo_chain():
    words = [Word(i, i + 0.3, "p") for i in range(30)]
    assert audio_enhance.speech_rate_wpm(words, 20.0) == pytest.approx(90.0)
    assert audio_enhance.atempo_chain(1.0) == ""
    assert audio_enhance.atempo_chain(1.25) == "atempo=1.2500"
    assert audio_enhance.atempo_chain(3.0).count("atempo") == 2  # atempo admite hasta 2,0 por filtro


def test_captions_follow_the_speedup():
    timeline = build_timeline([(0.0, 10.0)])
    words = remap_words([seg(0, 10, "uno dos tres")], timeline, speed=2.0)
    assert words[-1].end <= 5.01  # el video dura la mitad, los subtítulos también


# ----------------------------------------------------------------------------- audio
def test_voice_chain_two_passes_and_stages():
    cfg = video_config()
    first = audio_enhance.voice_chain(cfg, 1.2, None, final_limit=False)
    assert "highpass" in first and "dynaudnorm" in first and "atempo=1.2000" in first
    assert "print_format=json" in first and "linear=true" not in first
    measured = {"input_i": "-30", "input_tp": "-5", "input_lra": "4", "input_thresh": "-40", "target_offset": "0.5"}
    second = audio_enhance.voice_chain(cfg, 1.2, measured)
    assert "linear=true" in second and "measured_I=-30" in second and "alimiter" in second.split("loudnorm")[1]
    # el orden importa: limpiar antes de acelerar y nivelar, y nivelar antes del volumen final
    assert first.index("highpass") < first.index("atempo") < first.index("dynaudnorm") < first.index("loudnorm")


def test_parse_loudnorm_json_ignores_invalid_measurements():
    ok = 'ruido\n{\n"input_i": "-28.0", "input_tp": "-5", "input_lra": "5", "input_thresh": "-38", "target_offset": "1"\n}'
    assert audio_enhance.parse_loudnorm_json(ok)["input_i"] == "-28.0"
    silent = ok.replace('"-28.0"', '"-inf"')
    assert audio_enhance.parse_loudnorm_json(silent) is None
    assert audio_enhance.parse_loudnorm_json("sin json") is None


def test_audio_chain_can_be_disabled():
    cfg = json.loads(json.dumps(video_config()))
    cfg["audio"]["enabled"] = False
    assert audio_enhance.cleaning_chain(cfg) == "" and audio_enhance.leveling_chain(cfg) == ""


# ----------------------------------------------------------------------------- gancho y gráficos
def test_wrap_is_balanced_and_has_no_orphan_words():
    lines = overlays.wrap("1.000 propiedades se rematan cada mes", 17)
    assert len(lines) == 3 and all(len(line) >= 6 for line in lines)
    assert " ".join(lines) == "1.000 propiedades se rematan cada mes"


def test_overlay_layer_has_hook_for_two_seconds_and_respects_gap():
    cfg = video_config()
    timed = [overlays.TimedOverlay({"type": "stat", "value": "50 %", "label": "x"}, 0.5, 4.0),
             overlays.TimedOverlay({"type": "bars", "title": "t", "bars": [{"label": "a", "value": 1}, {"label": "b", "value": 2}]}, 10, 14),
             overlays.TimedOverlay({"type": "list", "items": ["a", "b"]}, 39.5, 41)]
    style, events = overlays.build_overlay_layer({"text": "1.000 propiedades", "highlight": "1.000"}, timed, cfg, 1080, 40.0, 2.0)
    assert style.startswith("Style: Card")
    hook = [e for e in events if e.startswith("Dialogue: 3,0:00:00.00,0:00:02.00")]
    assert hook, "el gancho debe estar en pantalla desde el primer cuadro hasta los 2 s"
    stat = [e for e in events if "50 %" in e]
    assert stat and stat[0].split(",")[1] >= "0:00:02.25", "el gráfico espera a que termine el gancho"
    assert any("\\p1" in e for e in events), "las tarjetas y barras son formas dibujadas"
    # el último gráfico empieza 0,5 s antes del final: dura < 0,8 s tras recortar al total, así que no se dibuja
    assert not any(",0:00:39.50," in e for e in events)


def test_build_ass_merges_captions_and_overlays():
    cfg = video_config()
    style, events = overlays.build_overlay_layer({"text": "Hola"}, [], cfg, 1080, 30.0, 2.0)
    ass = build_ass([Word(0, 1, "hola")], cfg["captions"], 1080, 1920, style, events)
    assert ass.count("\nStyle:") == 2 and "Dialogue: 0," in ass and "Dialogue: 3," in ass


# ----------------------------------------------------------------------------- validación del plan del agente
COPY = {"title": "t", "description": "d", "hashtags": ["#x"]}


def _plan(**clip):
    base = {"first_segment": 0, "last_segment": 6, "ranges": [], "hook_overlay": {"text": "Gancho"}, "overlays": [],
            "hook": "h", "topic": "t", "hook_type": "cifra", "narrative_structure": "lista", "reasoning": "r",
            "tiktok": COPY, "instagram": COPY}
    base.update(clip)
    return {"director": "empresarial", "subject": "s", "central_idea": "c", "target_audience": "a", "hook": "h",
            "editorial_decision": "publish", "reasoning": "r", "clips": [base]}


def _validate(tmp_path, plan):
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan), encoding="utf-8")
    segs = [seg(i * 5, i * 5 + 5) for i in range(7)]
    return editorial.PlanFileEditorial(f).plan(segs, 35.0)


@pytest.mark.parametrize("clip,message", [
    ({"ranges": [[0, 2], [2, 4]]}, "orden original y sin solaparse"),
    ({"ranges": [[0, 1], [3, 99]]}, "fuera de la transcripción"),
    ({"hook_overlay": {"text": "  "}}, "falta `hook_overlay.text`"),
    ({"ranges": [[0, 1]], "overlays": [{"type": "stat", "at_segment": 5, "value": "1"}]}, "no está en los tramos"),
    ({"overlays": [{"type": "pie", "at_segment": 1}]}, "tipo de gráfico desconocido"),
    ({"overlays": [{"type": "stat", "at_segment": 1}]}, "no tiene contenido"),
    ({"overlays": [{"type": "list", "at_segment": 1, "items": list("abcde")}]}, "máximo 4"),
])
def test_plan_validation_errors_are_clear(tmp_path, clip, message):
    with pytest.raises(editorial.PlanFileError, match=message):
        _validate(tmp_path, _plan(**clip))


def test_plan_with_ranges_and_overlays_is_accepted(tmp_path):
    plan = _validate(tmp_path, _plan(ranges=[[0, 1], [3, 5]], overlays=[
        {"type": "stat", "at_segment": 4, "value": "50 %", "label": "x", "seconds": 3},
        {"type": "bars", "at_segment": 1, "bars": [{"label": "a", "value": 5, "display": "5 %"}]}]))
    c = plan.clips[0]
    assert c.segment_ranges() == [(0, 1), (3, 5)] and (c.first_segment, c.last_segment) == (0, 5)
    assert c.hook_overlay["text"] == "Gancho" and [o["type"] for o in c.overlays] == ["stat", "bars"]


def test_system_prompt_teaches_hook_graphics_and_single_video():
    text = editorial.system_prompt()
    for needle in ("Manual de ganchos y gráficos", "`hook_overlay` es **obligatorio**", "un solo clip", "`ranges`"):
        assert needle in text
    assert "manual_ganchos" in editorial.prompt_bundle()  # se versiona con el resto de los prompts
    for needle in ("`hook_clip`", "Nunca empieza", "quitar_al_inicio", "decir lo mismo que el gancho hablado"):
        assert needle in text, needle
    manual = editorial.prompt_bundle()["manual_ganchos"]
    assert "En Chile se rematan mil propiedades al mes" in manual and "Ya que en Chile" in manual
    assert "4e. Dirección de arte" in manual and "Exclusiones" in manual  # llega al director y se versiona con el resto


# ----------------------------------------------------------------------------- edición completa de punta a punta
def test_full_edit_single_video_from_chat(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work)]) == 0
    capsys.readouterr()
    plan = _plan(first_segment=0, last_segment=6, ranges=[[0, 2], [4, 6]],
                 hook_overlay={"kicker": "Pymes", "text": "El error que más plata cuesta", "highlight": "plata"},
                 overlays=[{"type": "label", "at_segment": 4, "seconds": 3, "text": "Lo primero que reviso"},
                           {"type": "stat", "at_segment": 6, "seconds": 3, "value": "20 %", "label": "del margen"}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"),
                     "--plan", str(work / "plan.json"), "--export", str(salida)]) == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed" and len(report["clips"]) == 1, "un solo video"
    assert report["clips"][0]["qc_passed"], report

    out = salida / "clip-1.mp4"
    info = media.probe(out)
    assert (info.width, info.height) == (1080, 1920)
    src_seconds = (14.0 + 0.3) + (38.0 - 23.0 + 0.3)  # tramos 0–2 y 4–6 con margen
    assert info.duration < src_seconds, "se recortaron silencios y se aceleró"
    assert media.measure_loudness(out) == pytest.approx(-14.0, abs=1.5)  # volumen fijo en cualquier grabación

    textos = (salida / "textos.md").read_text(encoding="utf-8")
    assert "Gancho en pantalla (2 s): «El error que más plata cuesta»" in textos and "velocidad" in textos

    # el gancho está en el primer segundo: la miniatura (a 1 s) difiere del cuadro sin gancho (a 4 s)
    def frame(t):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf",
                               "crop=1080:420:0:300,scale=108:42", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                              capture_output=True).stdout
    a, b = frame(1.0), frame(5.0)
    assert len(a) == len(b) == 108 * 42
    diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    assert diff > 8, "la franja superior debe mostrar el gancho (tarjeta con texto) y luego otra cosa"


# ----------------------------------------------------------------------------- gancho: recorte por palabra y gancho aparte
def test_selector_trims_words_inside_a_range():
    segs = [seg(0, 6, "ya que en chile se rematan mil propiedades"), seg(10, 20), seg(20, 36)]
    c = validate_proposals([prop([(0, 2)], trims=[(2, 0)])], segs, 40.0)[0]
    en = segs[0].words[2].start
    assert c.spans[0][0] == pytest.approx(en - 0.05, abs=0.01), "empieza en «en»; un margen mayor dejaría oír «que»"


def test_hook_clip_becomes_an_opener_outside_the_body():
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    segs[9] = seg(90, 100, "en chile se rematan mil propiedades al mes")
    hc = {"segment": 9, "drop_start_words": 0, "drop_end_words": 4}
    c = validate_proposals([prop([(0, 4)], hook_clip=hc)], segs, 120.0)[0]
    assert c.opener_segment == 9 and 89.9 <= c.opener[0] < 100
    assert c.opener[1] - c.opener[0] == pytest.approx(4 * 1.25, abs=0.05), "solo las 4 primeras palabras, sin invadir las vecinas"
    assert c.ranges == [(0, 4)], "el cuerpo no cambia: sigue desde el principio"


def _hook_plan(**hc):
    return _plan(first_segment=0, last_segment=6, ranges=[[0, 6]], hook_clip={"segment": 3, **hc})


def _segs_for_hook(text, a=14.0, b=16.0):
    segs = [seg(i * 5, i * 5 + 5) for i in range(7)]
    segs[3] = seg(a, b, text)
    return segs


def _validate_with(tmp_path, plan, segs):
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan), encoding="utf-8")
    return editorial.PlanFileEditorial(f).plan(segs, 35.0)


@pytest.mark.parametrize("text,drop,message", [
    ("ya que en chile se rematan mil propiedades", 0, "empieza con «ya»"),
    ("entonces hay todo un mundo de negocios", 0, "empieza con «entonces»"),
    ("a ver si podemos juntar fondos para esto", 0, "empieza con «a ver»"),
    ("hola amigos de todo el canal", 0, "empieza con «hola»"),
])
def test_hook_clip_rejects_bad_starts(tmp_path, text, drop, message):
    with pytest.raises(editorial.PlanFileError, match=message):
        _validate_with(tmp_path, _hook_plan(drop_start_words=drop), _segs_for_hook(text))


def test_hook_clip_accepts_a_clean_start_after_trimming(tmp_path):
    segs = _segs_for_hook("ya que en chile se rematan mil propiedades")
    plan = _validate_with(tmp_path, _hook_plan(drop_start_words=2), segs)
    assert plan.clips[0].hook_clip == {"segment": 3, "drop_start_words": 2, "drop_end_words": 0}


def test_hook_clip_must_last_between_one_and_four_seconds(tmp_path):
    with pytest.raises(editorial.PlanFileError, match="debe durar entre 1 y 4 s"):
        _validate_with(tmp_path, _hook_plan(), _segs_for_hook("en chile se rematan mil propiedades", 14, 20))
    with pytest.raises(editorial.PlanFileError, match="debe durar entre 1 y 4 s"):
        _validate_with(tmp_path, _hook_plan(), _segs_for_hook("en chile se rematan mil propiedades", 14, 14.5))


def test_hook_clip_cannot_repeat_the_start_of_the_body(tmp_path):
    plan = _plan(first_segment=0, last_segment=6, ranges=[[3, 6]], hook_clip={"segment": 3})
    with pytest.raises(editorial.PlanFileError, match="se repetiría pegado"):
        _validate_with(tmp_path, plan, _segs_for_hook("en chile se rematan mil propiedades"))


def test_body_may_start_with_a_greeting_only_when_there_is_a_spoken_hook(tmp_path):
    segs = [seg(i * 5, i * 5 + 5, "hola amigos como estan hoy" if i == 0 else "cada mes se rematan mil propiedades")
            for i in range(7)]
    with pytest.raises(editorial.PlanFileError, match="el cuerpo del video"):
        _validate_with(tmp_path, _plan(ranges=[[0, 6]]), segs)  # sin gancho hablado, el inicio ES el gancho
    segs[3] = seg(14, 16, "en chile se rematan mil propiedades")
    assert _validate_with(tmp_path, _hook_plan(), segs).clips  # con gancho aparte, el saludo es válido


def test_body_cannot_start_with_a_connector(tmp_path):
    segs = [seg(i * 5, i * 5 + 5) for i in range(7)]
    segs[0] = seg(0, 5, "ya que en chile se rematan mil propiedades")
    segs[3] = seg(14, 16, "cada mes se rematan mil propiedades")
    with pytest.raises(editorial.PlanFileError, match="empieza con «ya»"):
        _validate_with(tmp_path, _hook_plan(), segs)


def test_trim_counts_are_checked(tmp_path):
    segs = [seg(i * 5, i * 5 + 5) for i in range(7)]
    with pytest.raises(editorial.PlanFileError, match="quitas más palabras"):
        _validate_with(tmp_path, _plan(ranges=[[0, 6, 99, 0]]), segs)


def test_full_edit_with_spoken_hook_in_front(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work)]) == 0
    capsys.readouterr()
    # gancho: «es el flujo de caja» (segmento 3, quitando «Lo primero que reviso en cualquier negocio»)
    plan = _plan(first_segment=0, last_segment=6, ranges=[[0, 2], [4, 6]],
                 hook_clip={"segment": 3, "drop_start_words": 7, "drop_end_words": 0},
                 hook_overlay={"kicker": "Pymes", "text": "Todo parte por el flujo de caja", "highlight": "flujo"},
                 overlays=[{"type": "label", "at_segment": 4, "seconds": 3, "text": "Lo primero que reviso"}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"),
                     "--plan", str(work / "plan.json"), "--export", str(salida)]) == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed" and report["clips"][0]["qc_passed"], report
    textos = (salida / "textos.md").read_text(encoding="utf-8")
    assert "Gancho hablado" in textos and "es el flujo de caja" in textos
    out = salida / "clip-1.mp4"
    assert media.measure_loudness(out) == pytest.approx(-14.0, abs=1.5)
