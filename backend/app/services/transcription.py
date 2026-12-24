"""Transcripción con marcas de tiempo (por segmento y por palabra).

Proveedores:
- faster_whisper: local, sin costo por token; necesita CPU/RAM (modelo "small" ≈ 1–2 GB RAM).
- fake: para pruebas automáticas; si existe `<video>.transcript.json` lo usa, si no genera texto de relleno.
- guardada: reutiliza una transcripción ya hecha (`python -m app.cli transcribe`), para no transcribir dos veces.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.config import get_settings


@dataclass
class Word:
    start: float
    end: float
    word: str
    last: bool = False  # última palabra de su frase (corta el bloque de subtítulos)


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
            "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word} for w in self.words],
        }

    @staticmethod
    def from_dict(d: dict) -> Segment:
        return Segment(
            start=float(d["start"]),
            end=float(d["end"]),
            text=d["text"],
            words=[Word(float(w["start"]), float(w["end"]), w["word"]) for w in d.get("words", [])],
        )


@dataclass
class TranscriptResult:
    language: str
    segments: list[Segment]
    provider: str

    @property
    def full_text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()


class Transcriber(Protocol):
    name: str

    def transcribe(self, path: Path, duration: float) -> TranscriptResult: ...


def _even_words(seg_start: float, seg_end: float, text: str) -> list[Word]:
    tokens = text.split()
    if not tokens:
        return []
    step = (seg_end - seg_start) / len(tokens)
    return [Word(seg_start + i * step, seg_start + (i + 1) * step, t) for i, t in enumerate(tokens)]


FILLER = [
    "La mayoría de las pymes pierde plata porque no mide sus costos reales.",
    "Hoy les quiero contar algo que vi en una licitación de Mercado Público.",
    "El error más común es creer que vender más siempre significa ganar más.",
    "Si tu margen es bajo, cada venta adicional te puede hundir más.",
    "Por eso lo primero que hago con cualquier negocio es revisar el flujo de caja.",
    "La inteligencia artificial no te va a quitar el trabajo, te lo va a cambiar.",
    "Quien aprenda a automatizar tareas repetitivas va a tener ventaja.",
    "En resumen, mide, automatiza y decide con datos, no con intuición.",
]


class FakeTranscriber:
    name = "fake"

    def transcribe(self, path: Path, duration: float) -> TranscriptResult:
        sidecar = path.with_name(path.name + ".transcript.json")
        if sidecar.exists():
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            segs = [Segment.from_dict(s) for s in data["segments"]]
            for s in segs:
                if not s.words:
                    s.words = _even_words(s.start, s.end, s.text)
            return TranscriptResult(data.get("language", "es"), segs, self.name)
        segs: list[Segment] = []
        t, i = 0.0, 0
        while t + 1.0 < duration:
            end = min(duration, t + 5.0)
            text = FILLER[i % len(FILLER)]
            segs.append(Segment(t, end, text, _even_words(t, end, text)))
            t, i = end, i + 1
        return TranscriptResult("es", segs, self.name)


def _decode_audio(path: Path, rate: int = 16000):  # pragma: no cover - solo con faster-whisper
    """Audio mono 16 kHz con volumen parejo (se entiende mejor una voz grabada baja), con FFmpeg: evita depender de la versión de PyAV que trae faster-whisper."""
    import subprocess

    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn",
                          "-af", "highpass=f=90,dynaudnorm=f=250:g=15:m=30", "-ac", "1", "-ar", str(rate),
                          "-f", "s16le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


class FasterWhisperTranscriber:
    name = "faster_whisper"

    def __init__(self, model: str, device: str, compute_type: str):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:  # pragma: no cover - depende del entorno
            raise RuntimeError("Instala faster-whisper: pip install -r requirements-worker.txt") from exc
        self.model = WhisperModel(model, device=device, compute_type=compute_type)

    def transcribe(self, path: Path, duration: float) -> TranscriptResult:  # pragma: no cover - modelo real
        from app.services import glossary

        segments, info = self.model.transcribe(
            _decode_audio(path), language="es", word_timestamps=True, vad_filter=True, beam_size=5,
            initial_prompt=glossary.prompt()
        )
        out = []
        for s in segments:
            words = [Word(w.start, w.end, w.word.strip()) for w in (s.words or []) if w.word.strip()]
            out.append(Segment(s.start, s.end, s.text.strip(), words))
        return TranscriptResult(info.language or "es", glossary.apply_replacements(out), self.name)


class SavedTranscriber:
    """Devuelve una transcripción guardada en JSON por `app.cli transcribe`."""

    def __init__(self, path: str | Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.result = TranscriptResult(data.get("language", "es"), [Segment.from_dict(x) for x in data["segments"]],
                                       data.get("provider", "guardada"))
        self.name = self.result.provider

    def transcribe(self, path: Path, duration: float) -> TranscriptResult:
        return self.result


def save_transcript(result: TranscriptResult, path: Path) -> None:
    path.write_text(json.dumps({"language": result.language, "provider": result.provider,
                                "segments": [s.to_dict() for s in result.segments]}, ensure_ascii=False, indent=1),
                    encoding="utf-8")


_transcriber: Transcriber | None = None


def set_transcriber(transcriber: Transcriber | None) -> None:
    global _transcriber
    _transcriber = transcriber


def make_transcriber() -> Transcriber:
    """Crea el transcriptor configurado, sin tocar el proveedor global (p. ej. para audios aparte)."""
    s = get_settings()
    if s.transcription_provider == "faster_whisper":
        return FasterWhisperTranscriber(s.whisper_model, s.whisper_device, s.whisper_compute_type)
    return FakeTranscriber()


def release_transcriber() -> None:
    """Suelta el modelo de Whisper de la memoria; se vuelve a cargar solo cuando haga falta."""
    global _transcriber
    if isinstance(_transcriber, FasterWhisperTranscriber):
        _transcriber = None


def get_transcriber() -> Transcriber:
    global _transcriber
    if _transcriber is None:
        _transcriber = make_transcriber()
    return _transcriber
