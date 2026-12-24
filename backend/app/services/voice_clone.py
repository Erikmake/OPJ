"""Voz clonada de la propia persona (Qwen3-TTS, local y sin costo por uso).

Sirve para rehacer una frase mal dicha o narrar capturas: el resultado es un audio más de `materiales/`, que suena con una
imagen o tarjeta (nunca sobre la cara). El archivo queda marcado por dentro como voz de IA, y esa marca llega hasta el
revisor de cumplimiento aunque se copie o cambie de nombre.
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from app.config import REPO_ROOT, video_config
from app.services import audio_enhance, media
from app.services.transcription import Segment, Word, make_transcriber

ENV_PYTHON = REPO_ROOT / "models" / "voz-env" / "bin" / "python"
MODEL_DIR = REPO_ROOT / "models" / "voz-modelo"
MARK = "videobrain-voz-ia"
MAX_CHARS = 240            # frases sueltas, no discursos
REF_SECONDS = (5.0, 20.0)  # muestra de voz real
MIN_MATCH = 0.8            # parecido mínimo entre lo pedido y lo que se oye
ATTEMPTS = 3


class VoiceError(RuntimeError):
    pass


def available() -> bool:
    return ENV_PYTHON.exists() and MODEL_DIR.is_dir()


def synthetic_text(path: Path) -> str | None:
    """Texto aprobado si el archivo es voz de IA; None si es una grabación."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=comment,title", "-of", "json", str(path)],
                         capture_output=True, text=True)
    try:
        tags = {k.lower(): v for k, v in json.loads(out.stdout)["format"].get("tags", {}).items()}
    except (ValueError, KeyError):
        return None
    return tags.get("title", "") if tags.get("comment") == MARK else None


def in_report(report: dict | None) -> bool:
    """¿El clip tiene voz de IA? (un audio aparte o la grabación entera doblada)"""
    report = report or {}
    return bool(report.get("voz_ia")) or any(a.get("voz_ia") for a in report.get("audios") or [])


def _norm(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def with_approved_text(segments: list[Segment], text: str) -> list[Segment]:
    """Los subtítulos muestran el texto aprobado y no lo que entendió Whisper («mil», no «1 .000»), con los tiempos de Whisper."""
    right, heard = text.split(), [w for s in segments for w in s.words]
    if not right or not heard:
        return segments
    out: list[Word] = []
    ops = difflib.SequenceMatcher(None, [_norm(w.word) for w in heard], [_norm(w) for w in right], autojunk=False).get_opcodes()
    for op, h1, h2, r1, r2 in ops:
        if op == "equal":
            out += [Word(w.start, w.end, r) for w, r in zip(heard[h1:h2], right[r1:r2], strict=True)]
        elif r2 > r1:  # palabras distintas: se reparten el tiempo del hueco
            a = heard[h1].start if h2 > h1 else (heard[h1 - 1].end if h1 else heard[0].start)
            b = heard[h2 - 1].end if h2 > h1 else (heard[h1].start if h1 < len(heard) else heard[-1].end)
            step = max(0.0, b - a) / (r2 - r1)
            out += [Word(a + i * step, a + (i + 1) * step, r) for i, r in enumerate(right[r1:r2])]
    return [Segment(heard[0].start, heard[-1].end, " ".join(right), out)]


def match(expected: str, heard: str) -> float:
    return difflib.SequenceMatcher(None, _norm(expected), _norm(heard), autojunk=False).ratio()


def _reference(video: Path, segments: list[Segment], first: int, last: int, out: Path) -> str:
    if not 0 <= first <= last < len(segments):
        raise VoiceError(f"Los segmentos de la muestra deben estar entre 0 y {len(segments) - 1}")
    chosen = segments[first:last + 1]
    a, b = chosen[0].start, chosen[-1].end
    if not REF_SECONDS[0] <= b - a <= REF_SECONDS[1]:
        raise VoiceError(f"La muestra dura {b - a:.1f} s; elige segmentos seguidos que sumen entre {REF_SECONDS[0]:.0f} y "
                         f"{REF_SECONDS[1]:.0f} s")
    model = audio_enhance.rnnoise_model_path(video_config())
    clean = f"arnndn=m={Path(model).as_posix()}:mix=0.85," if model else ""
    media.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, a - 0.1):.3f}", "-to", f"{b + 0.2:.3f}", "-i", str(video),
               "-vn", "-ac", "1", "-af", f"aresample=48000,highpass=f=80,{clean}loudnorm=I=-20:TP=-2,aresample=24000",
               str(out)], timeout=300)
    return " ".join(s.text.strip() for s in chosen)


def _speak(job: dict) -> None:
    proc = subprocess.run([str(ENV_PYTHON), str(REPO_ROOT / "scripts" / "voz.py")], input=json.dumps(job),
                          capture_output=True, text=True, timeout=1200)
    if proc.returncode != 0:
        raise VoiceError(f"No se pudo generar la voz: {proc.stderr[-600:]}")


def generate(text: str, video: Path, segments: list[Segment], first: int, last: int, out: Path) -> dict:
    """Dice `text` con la voz de los segmentos `first`–`last` de `video` y lo deja en `out` (.wav), ya marcado."""
    text = " ".join(text.split())
    if not text or len(text) > MAX_CHARS:
        raise VoiceError(f"El texto debe tener entre 1 y {MAX_CHARS} caracteres (tiene {len(text)}); divídelo en frases")
    if out.suffix.lower() != ".wav":
        raise VoiceError("La salida debe ser un archivo .wav")
    if out.exists() and synthetic_text(out) is None:
        raise VoiceError(f"{out.name} ya existe y es una grabación: usa otro nombre")
    if not available():
        raise VoiceError("Falta instalar la voz: bash scripts/setup_voz.sh (~6 GB)")
    transcriber = make_transcriber()
    if transcriber.name == "fake":
        raise VoiceError("Hace falta la transcripción real para comprobar el audio: TRANSCRIPTION_PROVIDER=faster_whisper")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="voz-") as tmp:
        ref, raw = Path(tmp) / "ref.wav", Path(tmp) / "raw.wav"
        ref_text = _reference(video, segments, first, last, ref)
        heard, score = "", 0.0
        for attempt in range(1, ATTEMPTS + 1):
            _speak({"model": str(MODEL_DIR), "ref_audio": str(ref), "ref_text": ref_text, "text": text, "seed": 6 + attempt,
                    "out": str(raw)})
            heard = transcriber.transcribe(raw, 0).full_text
            score = match(text, heard)
            if score >= MIN_MATCH:
                break
        else:
            raise VoiceError(f"La voz no dijo el texto pedido tras {ATTEMPTS} intentos. Último: «{heard}». Escribe los números "
                             "con palabras o cambia la muestra")
        media.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-ar", "48000", "-metadata", f"comment={MARK}",
                   "-metadata", f"title={text}", str(out)], timeout=120)
    return {"file": str(out), "seconds": round(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                                              capture_output=True, text=True).stdout or 0), 1), "text": text,
            "heard": heard, "match": round(score, 2), "attempts": attempt}
