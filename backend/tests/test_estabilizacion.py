"""Estabilización: se aplica solo cuando hay temblor, lo reduce de verdad y no desfasa imagen ni voz."""
import subprocess

import pytest

from app.config import video_config
from app.services import media, stabilization
from app.services.video_editor import render_clip

CFG = {"min_shake": 0.4, "smooth_seconds": 0.5, "max_zoom_percent": 10}
needs_vidstab = pytest.mark.skipif(not stabilization.available(), reason="FFmpeg sin vid.stab")


def test_still_camera_and_steady_pan_are_left_alone():
    assert not stabilization.decide([[(0, 0)] * 90], 1080, 1920, 30, CFG).applied
    assert not stabilization.decide([[(6, 0)] * 90], 1080, 1920, 30, CFG).applied


def test_shake_is_corrected_with_limited_zoom():
    soft = stabilization.decide([[(0, 12 if i % 10 < 5 else -12) for i in range(90)]], 1080, 1920, 30, CFG)
    hard = stabilization.decide([[(0, 90 if i % 10 < 5 else -90) for i in range(90)]], 1080, 1920, 30, CFG)
    assert soft.applied and 2 <= soft.zoom < 10
    assert hard.zoom == 10


def test_disabled_or_missing_filter_never_breaks_the_edit(monkeypatch, tmp_path):
    chains = [("[0:v]null", tmp_path / "a.trf")]
    assert stabilization.analyze([], chains, 1080, 1920, 30, {"enabled": False}) is None
    monkeypatch.setattr(stabilization, "available", lambda: False)
    assert stabilization.analyze([], chains, 1080, 1920, 30, CFG) is None
    monkeypatch.setattr(stabilization, "available", lambda: True)
    assert stabilization.analyze(["-i", "no-existe.mp4"], chains, 1080, 1920, 30, CFG) is None


@pytest.fixture
def plain(monkeypatch):
    cfg = video_config()
    for k in ("silence", "audio", "captions"):
        monkeypatch.setitem(cfg[k], "enabled", False)
    monkeypatch.setitem(cfg["framing"], "face_tracking", False)
    monkeypatch.setitem(cfg["output"], "preset", "ultrafast")
    return cfg


def _film(path, shaky: bool, dur=8):
    """Una pared con textura filmada con pulso firme o caminando (vaivén de ~2 pasos por segundo)."""
    x = "50+9*sin(2*PI*1.1*t)+4*sin(2*PI*3.7*t)" if shaky else "50"
    y = "50+14*sin(2*PI*2.1*t)+4*sin(2*PI*4.3*t)" if shaky else "50"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"nullsrc=s=80x130:r=30:d={dur},geq=lum='40+170*mod(floor(X/3)*7+floor(Y/3)*13+floor(X/3)*floor(Y/3)\\,11)/11':cb=128:cr=128,"
                    f"scale=640:1040,crop=540:960:x='{x}':y='{y}'",
                    "-f", "lavfi", "-i", f"sine=300:d={dur}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True, timeout=120)


def _shake(path, tmp_path):
    trf = tmp_path / f"{path.stem}.check.trf"
    media.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", stabilization.detect_filter(trf), "-f", "null", "-"])
    return stabilization.decide([stabilization.read_motion(trf)], 1080, 1920, 30, CFG).shake


@needs_vidstab
def test_shaky_video_comes_out_steadier(plain, monkeypatch, tmp_path):
    src = tmp_path / "s.mp4"
    _film(src, True)
    probe, spans = media.probe(src), [(0.5, 3.5), (4.0, 7.5)]
    after = render_clip(src, probe, 0, 8, [], tmp_path / "w", "si", spans=spans, opener=(6.0, 7.5))
    monkeypatch.setitem(plain["stabilization"], "enabled", False)
    before = render_clip(src, probe, 0, 8, [], tmp_path / "w", "no", spans=spans, opener=(6.0, 7.5))
    assert after.stabilization["applied"] and before.stabilization == {}
    a, b = _shake(after.output, tmp_path), _shake(before.output, tmp_path)
    assert a < b * 0.5, (a, b)
    assert media.probe(after.output).duration == pytest.approx(media.probe(before.output).duration, abs=0.04)


@needs_vidstab
def test_steady_video_is_not_touched(plain, tmp_path):
    src = tmp_path / "s.mp4"
    _film(src, False)
    res = render_clip(src, media.probe(src), 0, 8, [], tmp_path / "w", "c")
    assert res.stabilization == {"shake": 0.0, "applied": False, "zoom_percent": 0.0}
