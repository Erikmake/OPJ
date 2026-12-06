"""Convierte propuestas del director en cortes válidos: dentro de la duración, sin solapes, sin cortar frases."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import video_config
from app.services.editorial import ClipProposal
from app.services.transcription import Segment


@dataclass
class ClipCut:
    proposal: ClipProposal
    first: int
    last: int
    start: float
    end: float
    text: str


def validate_proposals(proposals: list[ClipProposal], segments: list[Segment], duration: float) -> list[ClipCut]:
    cfg = video_config()["clips"]
    pad = float(cfg.get("pad_seconds", 0.15))
    n = len(segments)
    cuts: list[ClipCut] = []
    used: list[tuple[int, int]] = []
    for p in proposals:
        first, last = max(0, p.first_segment), min(n - 1, p.last_segment)
        if first > last or n == 0:
            continue
        # Si el rango excede el máximo, se quitan segmentos del final (nunca se corta una frase a la mitad)
        while last > first and segments[last].end - segments[first].start > cfg["max_duration"]:
            last -= 1
        if segments[last].end - segments[first].start > cfg["max_duration"]:
            continue  # un único segmento demasiado largo: se descarta
        if segments[last].end - segments[first].start < cfg["min_duration"]:
            continue
        if any(not (last < a or first > b) for a, b in used):
            continue  # se solapa con otro clip ya aceptado
        start = max(0.0, segments[first].start - pad)
        end = min(duration, segments[last].end + pad)
        text = " ".join(s.text.strip() for s in segments[first:last + 1])
        cuts.append(ClipCut(p, first, last, start, end, text))
        used.append((first, last))
        if len(cuts) >= cfg["max_clips_per_recording"]:
            break
    return cuts
