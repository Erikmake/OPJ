"""Cortes según la voz real, sincronía por cuadros, memoria del gancho, subtítulos, glosario, encuadre y HDR."""
from __future__ import annotations

import subprocess

import pytest
from app.config import video_config
from app.services import framing, glossary, media, stabilization
from app.services.captions import chunk_words
from app.services.clip_selector import validate_proposals
from app.services.editorial import ClipProposal, PlanFileError, _CorrectionModel, validate_corrections
from app.services.overlays import format_number, parse_number
from app.services.transcription import Segment, Word
from app.services.video_editor import render_clip
from app.services.voice_activity import VoiceMap, align_words


def words(text: str, start: float = 0.0, step: float = 0.3) -> list[Word]:
    return [Word(start + i * step, start + (i + 1) * step, t) for i, t in enumerate(text.split())]


def seg(text: str, start: float = 0.0, step: float = 0.3) -> Segment:
    ws = words(text, start, step)
    return Segment(ws[0].start, ws[-1].end, text, ws)


def levels(*parts: tuple[float, float]) -> VoiceMap:
    return VoiceMap([db for secs, db in parts for _ in range(round(secs * 100))])


# --- pausas y límites de palabra
@pytest.mark.parametrize("noise,voice", [(-70, -15), (-70, -45), (-32, -15)])
def test_pauses_found_with_low_voice_or_street_noise(noise, voice):
    vm = levels((2, voice), (1, noise), (2, voice))
    assert vm.silences(0, 5, 0.6) == [(pytest.approx(2, abs=0.02), pytest.approx(3, abs=0.02))]


def test_no_pauses_when_level_is_flat():
    assert levels((5, -20)).silences(0, 5, 0.6) == []


def test_late_word_moves_to_real_onset_and_valley():
    # Whisper: «Entonces» 1,0–1,5 y «hay» 1,5–1,9; en realidad «Entonces» va de 1,3 a 1,8
    vm = levels((0.8, -20), (0.5, -65), (0.5, -20), (0.04, -45), (0.6, -20), (1, -65))
    s = [Segment(0, 0.8, "hola", [Word(0, 0.8, "hola")]),
         Segment(1.0, 1.9, "Entonces hay", [Word(1.0, 1.5, "Entonces"), Word(1.5, 1.9, "hay")])]
    a, b = align_words(s, vm)[1].words
    assert a.start == pytest.approx(1.3, abs=0.03) and a.end == pytest.approx(1.82, abs=0.04)
    assert b.start == a.end and [a.word, b.word] == ["Entonces", "hay"]


def test_last_syllable_after_a_dip_belongs_to_previous_word():
    # «2013»: Whisper corta antes de «-ce»; esa sílaba y la pausa quedaban dentro de «Entonces»
    vm = levels((0.6, -20), (0.1, -62), (0.12, -22), (0.8, -65), (0.6, -20), (1, -65))
    s = [Segment(0, 0.6, "2013.", [Word(0, 0.6, "2013.")]), Segment(0.6, 1.9, "Entonces", [Word(0.6, 1.9, "Entonces")])]
    a, b = (x.words[0] for x in align_words(s, vm))
    assert a.end == pytest.approx(0.85, abs=0.04) and b.start == pytest.approx(1.62, abs=0.04)


def test_trimmed_words_leave_no_leftovers():
    s = [seg("Ya que en Chile se rematan mil propiedades"), seg("y " * 60, 2.4)]
    cut = validate_proposals([ClipProposal(0, 1, "", "", "", "", "", {}, ranges=[(0, 1)], trims=[(2, 0)])], s, 20.4)[0]
    assert cut.spans[0][0] == pytest.approx(0.55), "margen mínimo: «que» está pegado"
    assert cut.text.startswith("en Chile"), "el revisor de cumplimiento lee solo lo que se oye"


# --- subtítulos
def test_chunks_fit_one_line_and_do_not_dangle():
    text = "Están rematando al mes mil viviendas vender informes prerremates para ver los trámites de la propiedad"
    out = [" ".join(w.word for w in c) for c in chunk_words(words(text), 3)]
    assert " ".join(out) == text
    assert all(len(c) <= 15 for c in out)
    assert not any(c.split()[-1] in {"al", "para", "los", "de", "la"} for c in out)


def test_chunks_break_at_end_of_sentence():
    ws = words("mucho dinero son cuatro")
    ws[1].last = True
    assert [len(c) for c in chunk_words(ws, 3)] == [2, 2]


# --- glosario y correcciones
def test_glossary_replaces_and_keeps_time_and_punctuation():
    out = glossary.apply_replacements([seg("Uno, un club fondi, reunir fondos")])[0]
    assert out.text == "Uno, un crowdfunding, reunir fondos"
    assert out.words[2].start == pytest.approx(0.6) and out.words[2].end == pytest.approx(1.2)


def test_corrections_use_original_numbering():
    s = [seg("mi idea de la voz es buena")]
    out = glossary.apply_corrections(s, [{"segment": 0, "word": 1, "count": 4, "text": "idea de negocio"},
                                         {"segment": 0, "word": 6, "count": 1, "text": "excelente"}])
    assert out[0].text == "mi idea de negocio es excelente" and s[0].text == "mi idea de la voz es buena"
    with pytest.raises(PlanFileError, match="fuera de la transcripción"):
        validate_corrections([_CorrectionModel(segment=0, word=6, count=2, text="x")], s)


@pytest.mark.parametrize("text,shown", [("250.000.000", "250.000.000"), ("1,000,000", "1.000.000"), ("1.000", "1.000"), ("2,5", "2,5")])
def test_millions(text, shown):
    assert format_number(*parse_number(text)) == shown


# --- encuadre
def test_small_face_is_brought_closer(monkeypatch, tmp_path):
    monkeypatch.setattr(framing, "find_face", lambda *a: (500, 830, 210))
    c = framing.compute_crop(tmp_path, [(0, 1)], 1080, 1920, 1080, 1920, video_config()["framing"])
    assert c.zoom == 1.3 and c.face_found and c.face_y == pytest.approx(0.44, abs=0.01)
    assert c.x + c.w <= 1080 and c.y + c.h <= 1920
    monkeypatch.setattr(framing, "find_face", lambda *a: None)
    c = framing.compute_crop(tmp_path, [(0, 1)], 1080, 1920, 1080, 1920, video_config()["framing"])
    assert (c.w, c.h, c.x, c.y) == (1080, 1920, 0, 0)


# --- render real
@pytest.fixture
def plain(monkeypatch):
    cfg = video_config()
    for k in ("silence", "audio", "captions"):
        monkeypatch.setitem(cfg[k], "enabled", False)
    monkeypatch.setitem(cfg["framing"], "face_tracking", False)


def _make(path, dur, extra=()):
    """Un destello y un pitido juntos cada 2 s."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=black:s=270x480:r=30:d={dur},drawbox=c=white:t=fill:enable='between(mod(t,2),1,1.1)'",
                    "-f", "lavfi", "-i", f"aevalsrc=0.5*sin(2*PI*1000*t)*between(mod(t\\,2)\\,1\\,1.1):s=48000:d={dur}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "pcm_s16le", *extra, str(path)], check=True, timeout=60)


def _onsets(raw: bytes, width: int, rate: float, level: int, gap: int, signed: bool) -> list[float]:
    vals = [abs(int.from_bytes(raw[i:i + width], "little", signed=signed)) for i in range(0, len(raw), width)]
    out, last = [], -gap
    for i, v in enumerate(vals):
        if v > level:
            if i - last >= gap:
                out.append(i / rate)
            last = i
    return out


@pytest.mark.parametrize("steady", [False, True])
def test_many_cuts_keep_picture_sound_and_captions_together(plain, tmp_path, monkeypatch, steady):
    if steady:  # se fuerza la estabilización: no debe correr ni un cuadro
        if not stabilization.available():
            pytest.skip("FFmpeg sin vid.stab")
        monkeypatch.setitem(video_config()["stabilization"], "min_shake", -1)
    src = tmp_path / "s.mov"
    _make(src, 62)
    spans = [(2 * k + .537 + .0013 * k, 2 * k + 1.8 + .0031 * k) for k in range(30)]
    res = render_clip(src, media.probe(src), 0, 62, [], tmp_path / "w", "c", spans=spans)
    assert res.stabilization.get("applied", False) is steady
    out = res.output
    pic = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf", "scale=1:1", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    snd = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    v, a = _onsets(pic, 1, 30, 128, 10, False), _onsets(snd, 2, 8000, 4000, 4000, True)
    expected, t = [], 0.0
    for k, (x, y) in enumerate(spans):
        expected.append(t + 2 * k + 1 - x)
        t += round((y - x) * 30) / 30
    assert len(v) == len(a) == 30
    assert max(abs(x - e) for x, e in zip(v, expected)) < 0.04
    assert max(abs(x - e) for x, e in zip(a, expected)) < 0.025


_MEMORY = """
import resource, sys
sys.path.insert(0, "backend")
from pathlib import Path
from app.config import video_config
from app.services import media, stabilization
from app.services.video_editor import render_clip
c = video_config(); c["output"]["preset"] = "ultrafast"
for k in ("silence", "audio", "captions"): c[k]["enabled"] = False
c["framing"]["face_tracking"] = False
p = Path(sys.argv[1])
render_clip(p, media.probe(p), 0, 8, [], p.parent / "m", "c", spans=[(0, 8)], opener=(58, 60))
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024)
"""


def test_hook_from_the_end_does_not_fill_memory(tmp_path):
    import sys

    from app.config import REPO_ROOT

    src = tmp_path / "s.mov"
    _make(src, 62)
    out = subprocess.run([sys.executable, "-c", _MEMORY, str(src)], cwd=REPO_ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    assert int(out.stdout.split()[-1]) < 1200, "MB: el gancho lejano no debe acumular cuadros"


def test_voice_filters_run_apart_from_the_image(plain, tmp_path, monkeypatch):
    """Juntos, FFmpeg acumulaba la capa de gráficos en memoria y el trabajador de 2 GB moría."""
    src, graphs, run = tmp_path / "s.mov", [], media.run
    _make(src, 6)

    def spy(cmd, *a, **k):
        if "-filter_complex" in cmd and "vidstabdetect" not in cmd[cmd.index("-filter_complex") + 1]:
            graphs.append((cmd[cmd.index("-filter_complex") + 1], cmd))
        return run(cmd, *a, **k)

    monkeypatch.setattr(media, "run", spy)
    render_clip(src, media.probe(src), 0, 6, [], tmp_path / "w", "c")
    (voice, _), (final, cmd) = graphs
    assert "loudnorm" in voice and "loudnorm" not in final and "libx264" in cmd


def test_hdr_becomes_standard_colour(plain, tmp_path):
    src = tmp_path / "h.mov"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=270x480:r=30:d=6", "-f", "lavfi", "-i", "sine=300:d=6",
                    "-pix_fmt", "yuv420p10le", "-c:v", "libx265", "-preset", "ultrafast", "-x265-params", "log-level=none",
                    "-color_trc", "arib-std-b67", "-color_primaries", "bt2020", "-colorspace", "bt2020nc", "-c:a", "aac", str(src)],
                   check=True, timeout=60)
    out = render_clip(src, media.probe(src), 0, 6, [], tmp_path / "w", "c").output
    v = next(s for s in media.probe(out).raw["streams"] if s["codec_type"] == "video")
    assert (v["pix_fmt"], v.get("color_transfer"), v.get("color_space")) == ("yuv420p", "bt709", "bt709")
