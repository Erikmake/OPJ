"""Audios grabados aparte por la persona: gancho y tramos donde no sale la cara (se muestra una tarjeta o imagen)."""
from __future__ import annotations

import json
import subprocess

import pytest

from app import cli
from app.services import editorial, material, media
from app.services.clip_selector import validate_proposals
from app.services.editorial import ClipProposal, PlatformCopy
from app.services.material import AudioClip, MaterialLibrary
from app.services.transcription import Segment, Word

from .conftest import make_video
from .test_edicion_completa import COPY, _plan, seg


def make_audio(path, text, seconds=2.5, freq=300):
    """Audio de prueba (tono) con su transcripción de apoyo: `<archivo>.transcript.json`."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
                    "-ar", "44100", str(path)], check=True)
    words = text.split()
    step = seconds / len(words)
    segs = [{"start": 0.0, "end": seconds, "text": text,
             "words": [{"start": i * step, "end": (i + 1) * step, "word": w} for i, w in enumerate(words)]}]
    path.with_name(path.name + ".transcript.json").write_text(json.dumps({"segments": segs}), encoding="utf-8")
    return path


def make_image(path, color="red"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=640x360", "-frames:v", "1",
                    str(path)], check=True)
    return path


def lib_with(**audios) -> MaterialLibrary:
    lib = MaterialLibrary(folder=None)
    for name, (text, dur) in audios.items():
        words = text.split()
        step = dur / len(words)
        s = Segment(0.0, dur, text, [Word(i * step, (i + 1) * step, w) for i, w in enumerate(words)])
        lib.audios[name] = AudioClip(name, None, dur, [s])
    lib.images["mapa.jpg"] = None
    return lib


# ----------------------------------------------------------------------------- biblioteca de materiales
def test_library_transcribes_once_and_lists_for_the_agent(tmp_path):
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_audio(folder / "gancho.wav", "en chile se rematan mil propiedades al mes", 3.0)
    make_image(folder / "mapa.jpg")
    lib = material.load_library(folder)
    assert set(lib.audios) == {"gancho.wav"} and set(lib.images) == {"mapa.jpg"}
    assert lib.audios["gancho.wav"].duration == pytest.approx(3.0, abs=0.1)
    brief = lib.brief()
    assert "`gancho.wav`" in brief and "en chile se rematan mil propiedades al mes" in brief and "`mapa.jpg`" in brief
    assert (folder / "transcripciones.json").exists()
    (folder / "gancho.wav.transcript.json").unlink()  # la segunda vez sale de la caché
    again = material.load_library(folder)
    assert again.audios["gancho.wav"].text.startswith("en chile")


def test_transcribe_command_puts_materials_in_the_brief(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_audio(folder / "gancho.wav", "en chile se rematan mil propiedades al mes", 3.0)
    assert cli.main(["transcribe", str(video), "--out", str(tmp_path / "trabajo"), "--material", str(folder)]) == 0
    brief = (tmp_path / "trabajo" / "para_el_agente.md").read_text(encoding="utf-8")
    assert "Materiales subidos" in brief and "gancho.wav" in brief and "`audios`" in brief


# ----------------------------------------------------------------------------- validación del plan
def _validate(tmp_path, clip, library, segs=None):
    plan = _plan(**clip)
    f = tmp_path / "plan.json"
    f.write_text(json.dumps(plan), encoding="utf-8")
    segs = segs or [seg(i * 5, i * 5 + 5) for i in range(7)]
    return editorial.PlanFileEditorial(f, library).plan(segs, 35.0)


GOOD = ("en chile se rematan mil propiedades al mes", 3.0)


@pytest.mark.parametrize("clip,library,message", [
    ({"audios": [{"file": "nada.wav"}]}, lib_with(g=GOOD), "no está en la carpeta de materiales"),
    ({"ranges": [[0, 2]], "audios": [{"file": "g", "at_segment": 1, "card": {"text": "x"}}]}, lib_with(g=GOOD),
     "ningún tramo de `ranges` empieza ahí"),
    ({"ranges": [[0, 2], [4, 6]], "audios": [{"file": "g", "at_segment": 4}]}, lib_with(g=GOOD), "necesita `card.text` o `card.image`"),
    ({"audios": [{"file": "g", "card": {"image": "otra.jpg"}}]}, lib_with(g=GOOD), "la imagen `otra.jpg` no está"),
    ({"audios": [{"file": "g"}, {"file": "h"}]}, lib_with(g=GOOD, h=GOOD), "solo un audio puede abrir el video"),
    ({"audios": [{"file": "g"}], "hook_clip": {"segment": 3}}, lib_with(g=GOOD), "quita `hook_clip`"),
    ({"audios": [{"file": "g"}]}, lib_with(g=("ya que en chile se rematan mil propiedades", 3.0)), "empieza con «ya»"),
    ({"audios": [{"file": "g"}]}, lib_with(g=("hola amigos de todo el canal", 3.0)), "empieza con «hola»"),
    ({"audios": [{"file": "g"}]}, lib_with(g=("en chile se rematan mil propiedades al mes", 9.0)), "debe durar entre 1 y 6 s"),
    ({"audios": [{"file": "g"}]}, None, "no se indicó la carpeta de materiales"),
])
def test_plan_with_audios_is_checked(tmp_path, clip, library, message):
    with pytest.raises(editorial.PlanFileError, match=message):
        _validate(tmp_path, clip, library)


def test_plan_with_audios_is_accepted(tmp_path):
    lib = lib_with(g=GOOD, h=("hay cuatro formas de ganar dinero", 3.0))
    plan = _validate(tmp_path, {"ranges": [[0, 2], [4, 6]], "audios": [
        {"file": "g"},
        {"file": "h", "at_segment": 4, "card": {"text": "4 formas", "image": "mapa.jpg"}}]}, lib)
    a = plan.clips[0].audios
    assert a[0]["at_segment"] is None and a[1]["at_segment"] == 4 and a[1]["card"]["image"] == "mapa.jpg"


def test_system_prompt_explains_audios():
    text = editorial.system_prompt()
    assert "`audios` (opcional)" in text and "no sale la cara" in text


# ----------------------------------------------------------------------------- selector
def prop(ranges, audios):
    c = PlatformCopy("t", "d", ["#x"])
    return ClipProposal(ranges[0][0], ranges[-1][1], "hook", "topic", "afirmacion", "lista", "r",
                        {"tiktok": c, "instagram": c}, ranges=ranges, hook_overlay={"text": "G"}, audios=audios)


def test_selector_maps_audios_to_ranges_and_counts_their_time():
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    lib = lib_with(g=GOOD, h=("hay cuatro formas de ganar dinero", 4.0))
    audios = [{"file": "g", "at_segment": None, "card": {}}, {"file": "h", "at_segment": 4, "card": {"text": "x"}}]
    c = validate_proposals([prop([(0, 1), (4, 5)], audios)], segs, 120.0, lib)[0]
    assert [(i["file"], i["before_range"]) for i in c.inserts] == [("g", None), ("h", 1)]


def test_selector_drops_audios_whose_range_was_trimmed_away():
    segs = [seg(i * 10, i * 10 + 10) for i in range(12)]
    lib = lib_with(h=("hay cuatro formas de ganar dinero", 4.0))
    audios = [{"file": "h", "at_segment": 9, "card": {"text": "x"}}]
    c = validate_proposals([prop([(0, 6), (9, 11)], audios)], segs, 120.0, lib)[0]  # el máximo recorta el último tramo
    assert c.ranges == [(0, 6)] and c.inserts == []


# ----------------------------------------------------------------------------- edición completa
def _mean_rgb(video, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf", "scale=1:1",
                          "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    return tuple(raw[:3])


def test_full_edit_with_recorded_audios_and_image(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_audio(folder / "gancho.wav", "en chile se rematan mil propiedades al mes", 3.0, freq=300)
    make_audio(folder / "parte.wav", "hay cuatro formas de ganar dinero", 3.0, freq=500)
    make_image(folder / "mapa.jpg", "red")
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work), "--material", str(folder)]) == 0
    capsys.readouterr()
    plan = _plan(first_segment=0, last_segment=6, ranges=[[0, 2], [4, 6]],
                 hook_overlay={"kicker": "Remates", "text": "Mil propiedades al mes", "highlight": "Mil"},
                 audios=[{"file": "gancho.wav", "card": {"image": "mapa.jpg"}},
                         {"file": "parte.wav", "at_segment": 4, "card": {"kicker": "Cuatro formas", "text": "Hay cuatro formas de ganar"}}],
                 overlays=[{"type": "label", "at_segment": 6, "seconds": 3, "text": "Lo primero que reviso"}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"), "--plan",
                     str(work / "plan.json"), "--export", str(salida), "--material", str(folder)]) == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed" and report["clips"][0]["qc_passed"], report

    out = salida / "clip-1.mp4"
    info = media.probe(out)
    assert (info.width, info.height) == (1080, 1920)
    lufs = media.measure_loudness(out)
    assert lufs == pytest.approx(-14.0, abs=1.5), lufs
    # al principio suena el audio de gancho sobre la imagen roja (no sale la cara): el cuadro es rojizo
    r, g, b = _mean_rgb(out, 0.4)
    assert r > g + 15 and r > b + 15, (r, g, b)
    # más adelante vuelve el video de la grabación (sin dominante roja)
    r2, g2, b2 = _mean_rgb(out, info.duration - 1.0)
    assert not (r2 > g2 + 15 and r2 > b2 + 15), (r2, g2, b2)
    textos = (salida / "textos.md").read_text(encoding="utf-8")
    assert "Audio aparte `gancho.wav`" in textos and "abre el video" in textos and "Audio aparte `parte.wav`" in textos


# ----------------------------------------------------------------------------- imágenes sueltas y gráficos animados
from app.services.overlays import TimedOverlay, build_overlay_layer, format_number, parse_number  # noqa: E402


@pytest.mark.parametrize("text,expected", [("1.000", (1000.0, 0)), ("2,5", (2.5, 1)), ("250", (250.0, 0)),
                                           ("$250 millones", (250.0, 0)), ("1.234,5", (1234.5, 1)), ("x", None)])
def test_parse_number_understands_chilean_format(text, expected):
    assert parse_number(text) == expected


def test_format_number_uses_dots_for_thousands():
    assert format_number(7000, 0) == "7.000" and format_number(2.5, 1) == "2,5"


def _layer(spec, start=3.0, end=7.0):
    cfg = video_config_copy()
    return build_overlay_layer(None, [TimedOverlay(spec, start, end)], cfg, 1080, 30.0, 2.0)[1]


def video_config_copy():
    from app.config import video_config
    return video_config()


def test_counter_counts_up_to_the_final_value():
    ev = _layer({"type": "counter", "value": "1.000", "prefix": "", "suffix": " propiedades", "label": "al mes"})
    texts = [e.rsplit("}", 1)[-1] for e in ev if e.startswith("Dialogue: 2,") and "propiedades" in e]
    assert len(texts) >= 8, "varios cuadros de animación"
    assert texts[0].startswith("0") and texts[-1] == "1.000 propiedades"
    values = [int(t.split(" ")[0].replace(".", "")) for t in texts]
    assert values == sorted(values), "la cifra solo sube"


def test_compare_draws_both_sides_and_vs():
    ev = "\n".join(_layer({"type": "compare", "title": "Remates", "left": {"label": "Sin experiencia", "value": "0 %"},
                          "right": {"label": "Con experiencia", "value": "100 %"}}))
    for needle in ("0 %", "100 %", "Sin", "Con", "VS", "Remates"):  # las etiquetas pueden partirse en dos líneas
        assert needle in ev
    assert ev.count("experiencia") == 2


@pytest.mark.parametrize("overlay,library,message", [
    ({"type": "counter", "at_segment": 1, "value": "mucho"}, None, "necesita `value` numérico"),
    ({"type": "compare", "at_segment": 1, "left": {"value": "1"}}, None, "necesita `left` y `right`"),
    ({"type": "image", "at_segment": 1, "file": "mapa.jpg"}, None, "no se indicó la carpeta de materiales"),
    ({"type": "image", "at_segment": 1, "file": "otra.jpg"}, lib_with(), "la imagen `otra.jpg`"),
    ({"type": "image", "at_segment": 1, "file": "mapa.jpg", "mode": "mitad"}, lib_with(), "`mode` de la imagen"),
    ({"type": "image", "at_segment": 1, "file": "mapa.jpg", "motion": "gira"}, lib_with(), "`motion` de la imagen"),
])
def test_new_overlay_types_are_checked(tmp_path, overlay, library, message):
    with pytest.raises(editorial.PlanFileError, match=message):
        _validate(tmp_path, {"overlays": [overlay]}, library)


def test_image_overlay_is_accepted(tmp_path):
    plan = _validate(tmp_path, {"overlays": [{"type": "image", "at_segment": 1, "file": "mapa.jpg", "mode": "card",
                                              "motion": "pan", "text": "Mapa"}]}, lib_with())
    assert plan.clips[0].overlays[0]["file"] == "mapa.jpg" and plan.clips[0].overlays[0]["mode"] == "card"


def _frames(video, vf):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps=2,{vf},scale=1:1", "-pix_fmt", "rgb24",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]


def test_full_edit_with_loose_images_and_animated_graphics(tmp_path, capsys):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_image(folder / "foto_roja.jpg", "red")
    make_image(folder / "foto_verde.jpg", "green")
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    assert cli.main(["transcribe", str(video), "--out", str(work), "--material", str(folder)]) == 0
    brief = (work / "para_el_agente.md").read_text(encoding="utf-8")
    assert "foto_roja.jpg" in brief and "foto_verde.jpg" in brief
    capsys.readouterr()
    plan = _plan(first_segment=0, last_segment=6, ranges=[[0, 6]], overlays=[
        {"type": "image", "at_segment": 1, "seconds": 3, "file": "foto_roja.jpg", "mode": "fullscreen", "motion": "zoom_in",
         "text": "Pie de foto"},
        {"type": "image", "at_segment": 3, "seconds": 3, "file": "foto_verde.jpg", "mode": "card", "motion": "pan"},
        {"type": "counter", "at_segment": 5, "seconds": 3, "value": "1.000", "suffix": " casos", "label": "al mes"}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"), "--plan",
                     str(work / "plan.json"), "--export", str(salida), "--material", str(folder)]) == 0
    report = json.loads(capsys.readouterr().out)[0]
    assert report["status"] == "processed" and report["clips"][0]["qc_passed"], report
    out = salida / "clip-1.mp4"
    whole = _frames(out, "null")
    reds = [i for i, (r, g, b) in enumerate(whole) if r > g + 40 and r > b + 40]
    assert len(reds) >= 3, f"la imagen roja a pantalla completa debe verse ≥ 1,5 s: {len(reds)} cuadros"
    card = _frames(out, "crop=900:440:90:300")
    greens = [i for i, (r, g, b) in enumerate(card) if g > r + 30 and g > b + 30]
    assert len(greens) >= 2, "la imagen verde en marco aparece arriba"
    assert not any(r > g + 40 and r > b + 40 for r, g, b in card[:3]), "al inicio no hay imagen (solo el gancho)"
    assert media.measure_loudness(out) == pytest.approx(-14.0, abs=1.5)
