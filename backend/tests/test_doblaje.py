"""Doblaje: la misma cara con la voz clonada; la imagen sigue a la voz."""
from __future__ import annotations

import subprocess

import pytest

from app.services import dubbing, media, voice_clone
from app.services.material import AudioClip
from app.services.transcription import Segment, Word

from .conftest import make_video


def words(text, start, step):
    return [Word(start + i * step, start + i * step + step * 0.9, w) for i, w in enumerate(text.split())]


def seg(ws):
    return Segment(ws[0].start, ws[-1].end, " ".join(w.word for w in ws), ws)


def _path(orig, voice, n):
    knots = dubbing.anchors(voice, orig)
    return knots, dubbing.frame_path(knots, [(w.start, w.end) for w in voice], n, voice[0].start, (orig[0].start - .2, orig[-1].end + .3))


def test_image_follows_a_faster_voice_without_cuts():
    orig, voice = words("hoy los remates son en forma digital", 10.0, 0.5), words("hoy los remates son en forma digital", 0.0, 0.35)
    knots, path = _path(orig, voice, 73)
    assert max(b - a for a, b in zip(path, path[1:])) <= 3 and all(b >= a for a, b in zip(path, path[1:]))
    for v, o in zip(voice, orig):
        assert path[min(72, round(v.start * 30))] / 30 == pytest.approx(o.start, abs=0.15)


def test_a_long_pause_in_the_recording_is_cut_once():
    orig = words("reunir fondos para comprar", 5.0, 0.4) + words("y vender las propiedades", 10.0, 0.4)
    _, path = _path(orig, words("reunir fondos para comprar y vender las propiedades", 0.0, 0.4), 96)
    assert sum(b - a > 3 for a, b in zip(path, path[1:])) == 1


def test_a_different_phrase_is_rejected():
    with pytest.raises(dubbing.DubError, match="la boca no calzaría"):
        dubbing.anchors(words("compra ahora mi curso secreto", 0, .4), words("hoy los remates son digitales", 0, .4))


def _voice(path, mark=True):
    tags = ["-metadata", f"comment={voice_clone.MARK}", "-metadata", "title=x"] if mark else []
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=300:duration=2", *tags, str(path)], check=True)
    return AudioClip(path.name, path, 2.0, [seg(words("hoy los remates", 0.2, 0.5))], synthetic=mark)


def test_dubbed_file_is_marked_and_in_sync(tmp_path):
    video = make_video(tmp_path / "v.mp4", 6)
    original = [seg(words("hoy los remates", 1.0, 0.6))]
    out = tmp_path / "d.mp4"
    result, info = dubbing.dub(video, original, [(_voice(tmp_path / "a.wav"), 0, 0)] * 2, out)
    p = media.probe(out)
    assert voice_clone.synthetic_text(out) is not None
    assert p.duration == pytest.approx(info["seconds"], abs=0.1) and len(result.segments) == 2
    assert voice_clone.in_report({"voz_ia": True}) and not voice_clone.in_report({"audios": [{}]}) and not voice_clone.in_report(None)
    with pytest.raises(dubbing.DubError, match="no es voz clonada"):
        dubbing.dub(video, original, [(_voice(tmp_path / "b.wav", mark=False), 0, 0)], out)
