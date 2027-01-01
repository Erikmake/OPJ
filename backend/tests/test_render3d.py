"""Escenas 3D (Blender) como material: herramienta opcional, clips mudos en la biblioteca y en el video final."""
from __future__ import annotations

import subprocess

import pytest

from app import cli, config
from app.services import media, remotion_layer, render3d
from app.services.material import load_library

from .test_audios_aparte import make_image
from .test_edicion_completa import _plan
from .test_estilos import _pixel, _run

EXAMPLE = config.REPO_ROOT / "scripts" / "blender" / "ejemplo_edificio.py"


def make_clip(path, seconds=1.0, audio=False):
    """Clip que pasa de naranjo a turquesa a la mitad (colores que el video de prueba no tiene): permite comprobar que se mueve y que al final se congela."""
    half = seconds / 2
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=0xC87828:s=900x440:r=30:d={half}",
           "-f", "lavfi", "-i", f"color=0x287878:s=900x440:r=30:d={half}"]
    cmd += ["-f", "lavfi", "-i", f"sine=d={seconds}"] if audio else []
    cmd += ["-filter_complex", "[0][1]concat=n=2[v]", "-map", "[v]", *(["-map", "2:a"] if audio else []), "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, timeout=60)
    return path


def test_silent_clip_is_visual_material_and_clip_with_sound_stays_audio(tmp_path):
    make_clip(tmp_path / "escena.mp4")
    make_clip(tmp_path / "voz.mp4", audio=True)
    make_image(tmp_path / "foto.png")
    lib = load_library(tmp_path, transcribe=False)
    assert set(lib.images) == {"escena.mp4", "foto.png"} and set(lib.audios) == {"voz.mp4"}
    assert "Clip mudo de 1.0 s (se usa como `image`) `escena.mp4`" in lib.brief() and "Imagen `foto.png`" in lib.brief()


def _overlay_plan(**kw):
    return _plan(first_segment=0, last_segment=4, ranges=[[0, 4]],
                 overlays=[{"type": "image", "at_segment": 1, "file": "escena.mp4", "seconds": 4}], **kw)


def _colors_seen(out, x, y):
    """Colores dominantes que pasan por un punto durante el video, en orden y sin repetir."""
    seen = []
    for i in range(0, 60):
        px = _pixel(out, i * 0.25, x, y)
        name = next((n for n, c in (("naranjo", (200, 120, 40)), ("turquesa", (40, 120, 120)))
                     if len(px) == 3 and all(abs(a - b) < 25 for a, b in zip(px, c))), None)
        if name and (not seen or seen[-1][0] != name):
            seen.append([name, 1])
        elif name:
            seen[-1][1] += 1
    return seen


def test_clip_plays_and_then_holds_its_last_frame(tmp_path, capsys):
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_clip(folder / "escena.mp4")
    plan = _overlay_plan()
    plan["clips"][0]["overlays"][0]["mode"] = "fullscreen"
    code, report, out = _run(tmp_path, capsys, plan, folder)
    assert code == 0 and report["clips"][0]["qc_passed"], report
    seen = _colors_seen(out, 540, 250)
    assert [s[0] for s in seen] == ["naranjo", "turquesa"], seen
    assert seen[1][1] >= 10, seen  # el clip dura 1 s pero el apoyo 4 s: el último cuadro queda puesto


@pytest.mark.skipif(not remotion_layer.available(), reason="Remotion no está instalado (npm install en remotion/)")
def test_clip_plays_on_the_demo_stage(tmp_path, capsys):
    config.video_config()["style"]["engine"] = "remotion"
    folder = tmp_path / "materiales"
    folder.mkdir()
    make_clip(folder / "escena.mp4")
    code, report, out = _run(tmp_path, capsys, _overlay_plan(style="demo"), folder)
    assert code == 0 and report["clips"][0]["qc_passed"], report
    seen = _colors_seen(out, 540, 635)
    assert [s[0] for s in seen] == ["naranjo", "turquesa"] and seen[1][1] >= 10, seen


@pytest.mark.parametrize("args,message", [
    (["no_existe.py", "--out", "x.mp4"], "No existe la escena"),
    ([str(EXAMPLE), "--out", "x.gif"], "debe ser .mp4"),
    ([str(EXAMPLE), "--out", "x.mp4", "--seconds", "20"], "--seconds debe estar entre"),
])
def test_bad_requests_fail_before_installing_anything(monkeypatch, capsys, args, message):
    monkeypatch.setattr(render3d, "ensure_installed", lambda: pytest.fail("no debía instalar Blender"))
    assert cli.main(["render3d", *args]) == 1
    assert message in capsys.readouterr().err


def test_missing_blender_is_reported_without_breaking(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(render3d, "available", lambda: False)
    monkeypatch.setattr(render3d.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "No se pudo instalar Blender con apt-get"))
    assert cli.main(["render3d", str(EXAMPLE), "--out", str(tmp_path / "x.mp4")]) == 1
    assert "No se pudo instalar Blender" in capsys.readouterr().err


@pytest.mark.skipif(not render3d.available(), reason="Blender no está instalado (se instala al usar render3d)")
def test_blender_renders_a_moving_clip_and_reports_scene_errors(tmp_path):
    out = render3d.render(EXAMPLE, tmp_path / "e.mp4", seconds=0.5, fps=4, samples=1)
    info = media.probe(out)
    assert (info.width, info.height) == render3d.FORMATS["card"] and info.duration == pytest.approx(0.5, abs=0.1)
    assert load_library(tmp_path, transcribe=False).images  # queda listo como material
    bad = tmp_path / "mala.py"
    bad.write_text("def escena(e):\n    raise ValueError('pieza rota')\n", encoding="utf-8")
    with pytest.raises(render3d.Render3DError, match="pieza rota"):
        render3d.render(bad, tmp_path / "m.png")
