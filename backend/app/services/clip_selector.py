"""Convierte propuestas del director en cortes válidos: dentro de la duración, sin solapes, sin cortar frases.

Un video puede unir varios tramos (`ranges`) del original, siempre en el orden en que se dijeron.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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
    ranges: list[tuple[int, int]] = field(default_factory=list)  # tramos en índices de segmento
    spans: list[tuple[float, float]] = field(default_factory=list)  # los mismos tramos, en segundos del original

    def segment_indices(self) -> list[int]:
        return [i for a, b in self.ranges for i in range(a, b + 1)]


def _total(segments: list[Segment], ranges: list[tuple[int, int]]) -> float:
    return sum(segments[b].end - segments[a].start for a, b in ranges)


def validate_proposals(proposals: list[ClipProposal], segments: list[Segment], duration: float) -> list[ClipCut]:
    cfg = video_config()
    cc = cfg["clips"]
    pad = float(cc.get("pad_seconds", 0.15))
    speed_cfg = cfg.get("speed", {})
    # la aceleración permite que entre más material del original en el máximo final
    limit = float(cc["max_duration"]) * (float(speed_cfg.get("max", 1.0)) if speed_cfg.get("enabled", True) else 1.0)
    n = len(segments)
    cuts: list[ClipCut] = []
    used: list[tuple[int, int]] = []
    for p in proposals:
        if n == 0:
            continue
        ranges = [(max(0, a), min(n - 1, b)) for a, b in p.segment_ranges()]
        ranges = [(a, b) for a, b in ranges if a <= b]
        # Si excede el máximo, se quitan segmentos del final (nunca se corta una frase a la mitad)
        while ranges and _total(segments, ranges) > limit:
            a, b = ranges[-1]
            if b > a:
                ranges[-1] = (a, b - 1)
            elif len(ranges) > 1:
                ranges.pop()
            else:
                ranges = []
        if not ranges or _total(segments, ranges) < cc["min_duration"]:
            continue
        if any(not (rb < a or ra > b) for ra, rb in ranges for a, b in used):
            continue  # se solapa con otro clip ya aceptado
        spans = [(max(0.0, segments[a].start - pad), min(duration, segments[b].end + pad)) for a, b in ranges]
        # dos tramos casi pegados no deben solaparse por el margen
        for i in range(1, len(spans)):
            if spans[i][0] < spans[i - 1][1]:
                mid = (segments[ranges[i - 1][1]].end + segments[ranges[i][0]].start) / 2
                spans[i - 1], spans[i] = (spans[i - 1][0], mid), (mid, spans[i][1])
        text = " ".join(s.text.strip() for a, b in ranges for s in segments[a:b + 1])
        cuts.append(ClipCut(p, ranges[0][0], ranges[-1][1], spans[0][0], spans[-1][1], text, ranges, spans))
        used += ranges
        if len(cuts) >= cc["max_clips_per_recording"]:
            break
    return cuts
