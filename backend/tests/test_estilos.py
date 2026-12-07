"""Estilos de video (hablado | dinamico | demo): validación del plan, sincronía por palabra, primeros planos,
subtítulos limpios, cierre (cta) y disposición con escenario + cara en marco."""
from __future__ import annotations

import json
import subprocess

import pytest

from app import cli, config
from app.services import editorial, media, remotion_layer
from app.services.overlays import TimedOverlay, build_overlay_scene
from app.services.pipeline import _word_time
from app.services.styles import resolve_style, zoom_expression, zoom_filter
from app.services.transcription import Word

from .conftest import make_video
from .test_audios_aparte import make_image
from .test_edicion_completa import _plan, _validate, seg


# ----------------------------------------------------------------------------- validación del plan
@pytest.mark.parametrize("clip,message", [
    ({"style": "cine"}, "`style` debe ser hablado, dinamico o demo"),
    ({"captions": "grandes"}, "`captions` debe ser"),
    ({"style": "demo", "zooms": [{"at_segment": 1}]}, "no se usan en el estilo `demo`"),
    ({"zooms": [{"at_segment": 1, "scale": 2.0}]}, "`scale` entre 1.1 y 1.35"),
    ({"zooms": [{"at_segment": 1, "seconds": 9}]}, "debe durar 1–5 s"),
    ({"zooms": [{"at_segment": 1, "at_word": 40}]}, "`at_word` 40 del primer plano no existe"),
    ({"ranges": [[0, 2]], "zooms": [{"at_segment": 5}]}, "no está en los tramos elegidos"),
    ({"overlays": [{"type": "label", "at_segment": 1, "text": "x", "at_word": 99}]}, "`at_word` 99 del gráfico"),
    ({"overlays": [{"type": "cta", "at_segment": 1}]}, "necesita `title` o `text`"),
    ({"overlays": [{"type": "cta", "at_segment": 1, "text": "x", "file": "no.jpg"}]}, "no está en la carpeta de materiales"),
])
def test_style_fields_are_checked(tmp_path, clip, message):
    with pytest.raises(editorial.PlanFileError, match=message):
        _validate(tmp_path, _plan(**clip))


def test_callout_rules(tmp_path):
    from .test_audios_aparte import lib_with

    lib = lib_with()
    lib.images["captura.png"] = None
    img = {"type": "image", "at_segment": 1, "file": "captura.png", "callout": [0.1, 0.2, 0.4, 0.2]}
    f = tmp_path / "plan.json"
    segs = [seg(i * 5, i * 5 + 5) for i in range(7)]

    def run(style, callout=None):
        o = {**img, **({"callout": callout} if callout else {})}
        f.write_text(json.dumps(_plan(style=style, overlays=[o])), encoding="utf-8")
        return editorial.PlanFileEditorial(f, lib).plan(segs, 35.0)

    with pytest.raises(editorial.PlanFileError, match="solo existe en el estilo `demo`"):
        run("hablado")
    with pytest.raises(editorial.PlanFileError, match=r"\[x, y, ancho, alto\]"):
        run("demo", [0.8, 0.2, 0.4, 0.2])  # se sale de la imagen
    plan = run("demo")
    assert plan.clips[0].style == "demo" and plan.clips[0].overlays[0]["callout"] == [0.1, 0.2, 0.4, 0.2]


def test_plan_carries_style_zooms_and_word_sync(tmp_path):
    plan = _validate(tmp_path, _plan(
        style="dinamico", emphasis=["gratis"], names=["Claude"],
        zooms=[{"at_segment": 2, "at_word": 3, "seconds": 2, "scale": 1.2}],
        overlays=[{"type": "label", "at_segment": 1, "at_word": 2, "text": "Mira"},
                  {"type": "cta", "at_segment": 4, "title": "Tutorial completo", "text": "enlace en mi perfil", "meta": "14:22"}]))
    c = plan.clips[0]
    assert (c.style, c.emphasis, c.names) == ("dinamico", ["gratis"], ["Claude"])
    assert c.zooms[0]["at_word"] == 3 and c.overlays[0]["at_word"] == 2 and c.overlays[1]["type"] == "cta"


def test_word_time_points_at_the_spoken_word():
    s = seg(10, 16, "uno dos tres cuatro cinco seis")  # una palabra por segundo
    assert _word_time([s], 0, 0) == 10 and _word_time([s], 0, 3) == pytest.approx(13)
    assert _word_time([s], 0, 99) == 10  # fuera de rango: el inicio del segmento


# ----------------------------------------------------------------------------- piezas del estilo
def test_resolve_style_per_style():
    cfg = config.video_config()
    h = resolve_style("hablado", None, cfg)
    assert (h.captions_mode, h.layout, h.captions_bottom) == ("karaoke", None, cfg["style"]["captions_bottom"])
    d = resolve_style("dinamico", None, cfg)
    assert d.captions_mode == "clean" and d.per_chunk == cfg["style"]["clean_captions_chunk"] and not d.demo
    m = resolve_style("demo", None, cfg)
    assert m.demo and m.layout["face"]["y"] > m.layout["stage"]["y"] + m.layout["stage"]["h"]  # el escenario va arriba
    assert m.captions_bottom == cfg["style"]["demo"]["captions_bottom"]
    assert resolve_style("dinamico", "karaoke", cfg).captions_mode == "karaoke"  # el plan puede forzarlo


def test_zoom_filter_is_valid_ffmpeg_and_keeps_size(tmp_path):
    expr = zoom_expression([(0.5, 1.5, 1.2)])
    assert "clip(" in expr and expr.startswith("1+")
    out = tmp_path / "z.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=2",
                    "-vf", zoom_filter(expr, 1080, 1920), "-c:v", "libx264", "-preset", "ultrafast", str(out)], check=True, timeout=120)
    info = media.probe(out)
    assert (info.width, info.height) == (1080, 1920)


def test_zoom_actually_zooms(tmp_path):
    """En el punto medio del primer plano el contenido de los bordes sale del cuadro (el centro queda igual)."""
    out = tmp_path / "z.png"
    expr = zoom_expression([(0.0, 2.0, 1.3)])
    base = tmp_path / "b.png"
    src = ["-f", "lavfi", "-i", "testsrc2=size=540x960:rate=30:duration=2"]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-ss", "1", "-frames:v", "1", str(base)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-vf", zoom_filter(expr, 540, 960), "-ss", "1", "-frames:v", "1", str(out)], check=True)
    assert base.read_bytes() != out.read_bytes()


# ----------------------------------------------------------------------------- escena y propiedades para Remotion
def _scene(specs, demo=False):
    return build_overlay_scene(None, [TimedOverlay(s, a, b) for s, a, b in specs], config.video_config(), 30.0, 2.0, demo=demo)


def test_scene_has_cta_and_demo_image(tmp_path):
    img = make_image(tmp_path / "captura.png", "blue")
    sc = _scene([
        ({"type": "cta", "title": "Tutorial completo", "text": "enlace en mi perfil", "meta": "14:22", "path": str(img)}, 3, 7),
        ({"type": "image", "mode": "fullscreen", "path": str(img), "text": "La página", "callout": [0.1, 0.1, 0.5, 0.3]}, 8, 11),
    ], demo=True)
    cta, im = sc["items"]
    assert cta["type"] == "cta" and cta["meta"] == "14:22" and cta["src"].startswith("data:image/jpeg;base64,")
    assert im["mode"] == "stage" and im["callout"] == [0.1, 0.1, 0.5, 0.3] and im["iw"] and im["src"]
    json.dumps(sc)


def test_image_is_not_drawn_by_remotion_outside_demo(tmp_path):
    img = make_image(tmp_path / "captura.png")
    sc = _scene([({"type": "image", "mode": "card", "path": str(img)}, 3, 6)])  # sin pie de foto: la compone FFmpeg
    assert sc["items"] == []


def test_props_carry_clean_captions_and_layout():
    cfg = config.video_config()
    plan = resolve_style("demo", None, cfg)
    props = remotion_layer.build_props({"hook": None, "items": [], "cards": []}, [Word(0, 0.5, "hola")], 4.0, cfg, plan,
                                       emphasis=["gratis"], names=["Claude"])
    cap = props["captions"]
    assert cap["mode"] == "clean" and cap["emphasis"] == ["gratis"] and cap["names"] == ["Claude"]
    assert props["layout"]["demo"] and props["layout"]["bg"] == cfg["style"]["demo"]["background"]
    assert remotion_layer.build_props({"hook": None, "items": [], "cards": []}, [], 4.0, cfg)["layout"] is None


# ----------------------------------------------------------------------------- de punta a punta
def _run(tmp_path, capsys, plan, material=None):
    video = make_video(tmp_path / "grabacion.mp4", duration=40)
    work, salida = tmp_path / "trabajo", tmp_path / "salida"
    args = ["--material", str(material)] if material else []
    assert cli.main(["transcribe", str(video), "--out", str(work), *args]) == 0
    capsys.readouterr()
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    code = cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"), "--plan",
                     str(work / "plan.json"), "--export", str(salida), *args])
    return code, json.loads(capsys.readouterr().out)[0], salida / "clip-1.mp4"


def _pixel(video, t, x, y):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf",
                          f"crop=8:8:{x}:{y},scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    return tuple(raw[:3])


def test_dynamic_style_with_zoom_renders_with_the_ass_engine(tmp_path, capsys):
    plan = _plan(first_segment=0, last_segment=4, ranges=[[0, 4]], style="dinamico",
                 zooms=[{"at_segment": 2, "seconds": 2.5, "scale": 1.25}],
                 overlays=[{"type": "label", "at_segment": 1, "at_word": 3, "text": "Mira esto", "seconds": 2.5}])
    code, report, out = _run(tmp_path, capsys, plan)
    assert code == 0 and report["status"] == "processed" and report["clips"][0]["qc_passed"], report
    assert media.probe(out).height == 1920


def test_demo_style_needs_remotion(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(config.video_config()["style"], "engine", "ass")
    plan = _plan(first_segment=0, last_segment=4, ranges=[[0, 4]], style="demo")
    _, report, _ = _run(tmp_path, capsys, plan)
    assert report["clips"][0]["status"] == "render_failed"  # sin Remotion el estilo demo no tiene alternativa


@pytest.mark.skipif(not remotion_layer.available(), reason="Remotion no está instalado (npm install en remotion/)")
def test_demo_style_layout_end_to_end(tmp_path, capsys):
    config.video_config()["style"]["engine"] = "remotion"
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_image(folder / "captura.png", "blue")
    plan = _plan(first_segment=0, last_segment=4, ranges=[[0, 4]], style="demo", emphasis=["mira"],
                 overlays=[{"type": "image", "at_segment": 1, "file": "captura.png", "seconds": 4, "text": "La página",
                            "callout": [0.2, 0.2, 0.4, 0.3]},
                           {"type": "cta", "at_segment": 3, "title": "Tutorial completo", "text": "enlace en mi perfil", "seconds": 4}])
    code, report, out = _run(tmp_path, capsys, plan, folder)
    assert code == 0 and report["clips"][0]["qc_passed"], report
    bg = tuple(int(config.video_config()["style"]["demo"]["background"].lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    # fondo liso en la esquina superior, y la cara (video de prueba) dentro del marco de abajo
    near = _pixel(out, 1.0, 20, 1000)
    assert len(near) == 3 and all(abs(a - b) < 10 for a, b in zip(near, bg)), (near, bg)
    face = _pixel(out, 1.0, 540, 1500)
    assert len(face) == 3 and not all(abs(a - b) < 10 for a, b in zip(face, bg)), face


# ----------------------------------------------------------------------------- capturas de páginas públicas
def test_capture_refuses_credentials_and_non_http(tmp_path, capsys):
    for url in ("https://usuario:clave@example.com", "file:///etc/passwd", "ftp://example.com/x"):
        assert cli.main(["capture", url, "--out", str(tmp_path / "x.png")]) != 0
        assert not (tmp_path / "x.png").exists()
    assert "URL_NO_PERMITIDA" in capsys.readouterr().err


def _playwright_available() -> bool:
    import shutil
    return bool(shutil.which("node")) and subprocess.run(
        ["node", "-e", "require('playwright')"], capture_output=True,
        env={**__import__("os").environ, "NODE_PATH": "/usr/local/lib/node_modules_global:/opt/node-tools/node_modules"}).returncode == 0


@pytest.mark.skipif(not _playwright_available(), reason="Playwright no está disponible")
def test_capture_saves_a_png_of_a_local_page(tmp_path, capsys, monkeypatch):
    import functools
    import http.server
    import threading

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<html><body style='background:#c00'><h1>Remates</h1></body></html>", encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path / "web"))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    try:
        out = tmp_path / "materiales" / "pagina.png"
        code = cli.main(["capture", f"http://127.0.0.1:{server.server_port}/", "--out", str(out), "--width", "800",
                         "--height", "500", "--scale", "1", "--wait", "200"])
    finally:
        server.shutdown()
    assert code == 0 and out.exists() and out.stat().st_size > 500
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x",
                           str(out)], capture_output=True, text=True).stdout.strip()
    assert size == "800x500"


# ----------------------------------------------------------------------------- gráficos que no se pisan
def test_overlays_do_not_cover_each_other():
    sc = _scene([
        ({"type": "label", "text": "Forma 1"}, 3.0, 8.0),    # dura más que lo que tarda en llegar el siguiente
        ({"type": "label", "text": "Forma 2"}, 6.0, 9.0),
        ({"type": "label", "text": "Forma 3"}, 6.3, 9.5),    # a solo 0,3 s del anterior: el anterior se descarta
    ])
    spans = [(i["text"], i["start"], i["end"]) for i in sc["items"]]
    assert spans == [("Forma 1", 3.0, 6.0), ("Forma 3", 6.3, 9.5)]
    for a, b in zip(sc["items"], sc["items"][1:]):
        assert a["end"] <= b["start"] + 0.03


def test_demo_panels_are_centered_in_the_stage():
    cfg = config.video_config()
    plan = resolve_style("demo", None, cfg)
    scene = _scene([({"type": "label", "text": "Forma 1"}, 3.0, 6.0)], demo=True)
    props = remotion_layer.build_props(scene, [], 10.0, cfg, plan)
    st = plan.layout["stage"]
    top = props["items"][0]["top"]
    assert st["y"] < top < st["y"] + st["h"] // 2  # arriba de la mitad, pero no pegado al borde
