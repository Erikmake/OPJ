"""Voz clonada: permiso, muestra, comprobación de lo que dice, marca de IA y aviso al publicar (sin cargar el modelo)."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from app import cli
from app.database.models import Clip
from app.services import compliance, material, voice_clone
from app.services.transcription import Segment, TranscriptResult, Word

from .conftest import make_video
from .test_audios_aparte import make_audio
from .test_edicion_completa import _plan

TEXT = "En Chile se rematan mil viviendas al mes"


def _segs(text=TEXT, seconds=4.0):
    ws = text.split()
    return [Segment(0.0, seconds, text, [Word(i * seconds / len(ws), (i + 1) * seconds / len(ws), w) for i, w in enumerate(ws)])]


class _Listener:
    name = "prueba"

    def __init__(self, *heard):
        self.heard = list(heard)

    def transcribe(self, path, duration):
        return TranscriptResult("es", _segs(self.heard.pop(0)), self.name)


@pytest.fixture
def voice(monkeypatch, tmp_path):
    jobs = []

    def speak(job):
        jobs.append({**job, "ref_seconds": material.audio_duration(job["ref_audio"])})
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=300:d=4", job["out"]], check=True)

    monkeypatch.setattr(voice_clone, "available", lambda: True)
    monkeypatch.setattr(voice_clone, "_speak", speak)
    return jobs


def _generate(tmp_path, monkeypatch, *heard, segs=None, first=0, last=1, text=TEXT, out="voz-1.wav"):
    monkeypatch.setattr(voice_clone, "make_transcriber", lambda: _Listener(*heard))
    video = tmp_path / "v.mp4"
    if not video.exists():
        make_video(video, duration=20)
    segs = segs or [Segment(0, 5, "uno dos"), Segment(5, 9, "tres cuatro"), Segment(9, 11, "cinco")]
    return voice_clone.generate(text, video, segs, first, last, tmp_path / "m" / out)


def test_result_is_marked_and_keeps_the_approved_text(voice, tmp_path, monkeypatch):
    r = _generate(tmp_path, monkeypatch, "en chile se rematan 1000 viviendas al mes")
    assert r["attempts"] == 1 and voice[0]["ref_text"] == "uno dos tres cuatro"
    assert voice[0]["ref_seconds"] == pytest.approx(9.2, abs=0.2)
    copy = tmp_path / "m" / "otro-nombre.wav"
    shutil.copy(r["file"], copy)
    assert voice_clone.synthetic_text(copy) == TEXT, "la marca viaja dentro del archivo"
    monkeypatch.setattr(material, "make_transcriber", lambda: _Listener("en chile se rematan 1000 viviendas al mes", "x"))
    lib = material.load_library(tmp_path / "m")
    clip = lib.audios["otro-nombre.wav"]
    assert clip.synthetic and clip.text == TEXT and "voz clonada con IA" in lib.brief()


def test_subtitles_use_the_approved_words_with_real_timing():
    heard = "en chile se rematan 1 .000 viviendas al mes"
    out = voice_clone.with_approved_text(_segs(heard, 9.0), TEXT)[0]
    assert [w.word for w in out.words] == TEXT.split()
    assert (out.words[4].start, out.words[4].end) == (4.0, 6.0) and out.words[5].start == 6.0


def test_retries_until_it_says_the_text_or_gives_up(voice, tmp_path, monkeypatch):
    assert _generate(tmp_path, monkeypatch, "bla", TEXT)["attempts"] == 2
    assert voice[0]["seed"] != voice[1]["seed"]
    with pytest.raises(voice_clone.VoiceError, match="no dijo el texto"):
        _generate(tmp_path, monkeypatch, "bla", "ble", "bli", out="voz-2.wav")
    assert not (tmp_path / "m" / "voz-2.wav").exists()


def test_rejects_bad_requests(voice, tmp_path, monkeypatch):
    for kw, msg in (({"first": 2, "last": 2}, "muestra dura"), ({"last": 9}, "entre 0 y 2"), ({"text": "a" * 241}, "240"),
                    ({"out": "voz.mp3"}, ".wav")):
        with pytest.raises(voice_clone.VoiceError, match=msg):
            _generate(tmp_path, monkeypatch, TEXT, **kw)
    (tmp_path / "m").mkdir(exist_ok=True)
    make_audio(tmp_path / "m" / "gancho.wav", "hola mundo")
    with pytest.raises(voice_clone.VoiceError, match="es una grabación"):
        _generate(tmp_path, monkeypatch, TEXT, out="gancho.wav")
    assert not voice


def test_command_requires_authorization(voice, tmp_path, capsys):
    args = ["voz", TEXT, "--video", "v.mp4", "--transcript", "t.json", "--muestra", "0", "1", "--out", str(tmp_path / "a.wav")]
    assert cli.main(args) == 1 and "--autorizado" in capsys.readouterr().err and not voice


def test_clip_with_cloned_voice_warns_before_publishing(db, tmp_path, capsys):
    video, work, folder, out = make_video(tmp_path / "g.mp4", duration=40), tmp_path / "t", tmp_path / "m", tmp_path / "s"
    folder.mkdir()
    make_audio(tmp_path / "base.wav", TEXT, 3.0)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp_path / "base.wav"), "-metadata", f"comment={voice_clone.MARK}",
                    "-metadata", f"title={TEXT}", str(folder / "voz.wav")], check=True)
    shutil.copy(tmp_path / "base.wav.transcript.json", folder / "voz.wav.transcript.json")
    assert cli.main(["transcribe", str(video), "--out", str(work), "--material", str(folder)]) == 0
    plan = _plan(first_segment=0, last_segment=4, ranges=[[0, 4]], hook_clip=None,
                 audios=[{"file": "voz.wav", "at_segment": None, "card": {}}])
    (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert cli.main(["process", str(video), "--transcript", str(work / "transcripcion.json"), "--plan", str(work / "plan.json"),
                     "--export", str(out), "--material", str(folder)]) == 0, capsys.readouterr().err
    texts = (out / "textos.md").read_text()
    assert "Voz clonada con IA" in texts and "activa la etiqueta" in texts
    clip = db.query(Clip).one()
    found = [f for f in compliance.check_content(db, clip) if f.rule == "voz_ia"]
    assert len(found) == 1 and found[0].severity == compliance.WARN
