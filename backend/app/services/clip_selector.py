"""Convierte propuestas del director en cortes válidos: dentro de la duración, sin solapes, sin cortar frases.

Un video puede unir varios tramos (`ranges`) del original, siempre en el orden en que se dijeron. Cada tramo puede
perder palabras al inicio o al final (p. ej. «Ya que»). Además puede llevar un gancho hablado (`hook_clip`): una frase
corta de cualquier parte de la grabación que se pone antes del video. También acepta audios grabados aparte
(`inserts`), que se cuentan en la duración.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.config import video_config
from app.services.editorial import ClipProposal, trimmed_bounds, trimmed_words
from app.services.transcription import Segment, Word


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
    opener: tuple[float, float] | None = None  # gancho hablado (segundos del original), va antes del cuerpo
    opener_segment: int | None = None
    # audios grabados aparte: [{file, before_range (None = abre el video), card}]
    inserts: list[dict] = field(default_factory=list)

    def segment_indices(self) -> list[int]:
        return [i for a, b in self.ranges for i in range(a, b + 1)]


def _segment_text(seg: Segment, ds: int, de: int) -> str:
    """Lo que de verdad se oye del segmento, sin las palabras recortadas."""
    return " ".join(w.word for w in trimmed_words(seg, ds, de)) if (ds or de) and seg.words else seg.text.strip()


def _spans(segments: list[Segment], ranges: list[tuple[int, int]], trims: list[tuple[int, int]]) -> list[tuple[float, float]]:
    out = []
    for (a, b), (ds, de) in zip(ranges, trims):
        start = trimmed_bounds(segments[a], ds, 0)[0]
        end = trimmed_bounds(segments[b], 0, de)[1]
        out.append((start, max(end, start)))
    return out


def _padded(a: float, b: float, words: list[Word], pad: float, duration: float) -> tuple[float, float]:
    """Agrega un respiro al tramo sin invadir las palabras vecinas (si no, se oiría un resto de lo que se recortó).
    Si la palabra anterior va pegada se dejan 50 ms: es peor perder el ataque de la primera sílaba."""
    before = max((w.end for w in words if w.end <= a + 0.01), default=0.0)
    after = min((w.start for w in words if w.start >= b - 0.01), default=duration)
    return max(0.0, a - min(pad, max(0.05, a - before))), min(duration, b + min(pad, max(0.0, after - b)))


def _opener(p: ClipProposal, segments: list[Segment], duration: float) -> tuple[tuple[float, float] | None, int | None]:
    hc = p.hook_clip
    if not hc or not (0 <= int(hc.get("segment", -1)) < len(segments)):
        return None, None
    idx = int(hc["segment"])
    a, b = trimmed_bounds(segments[idx], int(hc.get("drop_start_words", 0)), int(hc.get("drop_end_words", 0)))
    return _padded(a, b, [w for s in segments for w in s.words], 0.12, duration), idx


def validate_proposals(proposals: list[ClipProposal], segments: list[Segment], duration: float,
                       library=None) -> list[ClipCut]:
    cfg = video_config()
    cc = cfg["clips"]
    pad = float(cc.get("pad_seconds", 0.15))
    speed_cfg = cfg.get("speed", {})
    # la aceleración permite que entre más material del original en el máximo final
    limit = float(cc["max_duration"]) * (float(speed_cfg.get("max", 1.0)) if speed_cfg.get("enabled", True) else 1.0)
    n = len(segments)
    words = [w for s in segments for w in s.words]
    cuts: list[ClipCut] = []
    used: list[tuple[int, int]] = []
    for p in proposals:
        if n == 0:
            continue
        trims = p.range_trims()
        pairs = [((max(0, a), min(n - 1, b)), t) for (a, b), t in zip(p.segment_ranges(), trims)]
        pairs = [(r, t) for r, t in pairs if r[0] <= r[1]]
        ranges = [r for r, _ in pairs]
        trims = [t for _, t in pairs]
        opener, opener_idx = _opener(p, segments, duration)
        extra = (opener[1] - opener[0]) if opener else 0.0
        audios = [a for a in p.audios if library is not None and a.get("file") in library.audios]

        def inserts() -> list[dict]:
            """Audios aparte con su posición actual; los que pierden su tramo (recortado) se descartan."""
            out = []
            for a in audios:
                seg = a.get("at_segment")
                if seg is None:
                    out.append({"file": a["file"], "before_range": None, "card": a.get("card") or {}})
                else:
                    idx = next((i for i, (ra, _) in enumerate(ranges) if ra == seg), None)
                    if idx is not None:
                        out.append({"file": a["file"], "before_range": idx, "card": a.get("card") or {}})
            return out

        def total() -> float:
            face = 0.0 if p.voice_only else sum(b - a for a, b in _spans(segments, ranges, trims))
            return (face + extra
                    + sum(library.audios[i["file"]].duration for i in inserts()))

        # Si excede el máximo, se quitan segmentos del final (nunca se corta una frase a la mitad)
        while ranges and total() > limit:
            a, b = ranges[-1]
            if b > a:
                ranges[-1], trims[-1] = (a, b - 1), (trims[-1][0], 0)
            elif len(ranges) > 1:
                ranges.pop()
                trims.pop()
            else:
                ranges, trims = [], []
        if not ranges or total() < cc["min_duration"]:
            continue
        if any(not (rb < a or ra > b) for ra, rb in ranges for a, b in used):
            continue  # se solapa con otro clip ya aceptado
        base = _spans(segments, ranges, trims)
        spans = [_padded(a, b, words, pad, duration) for a, b in base]
        # dos tramos casi pegados no deben solaparse por el margen
        for i in range(1, len(spans)):
            if spans[i][0] < spans[i - 1][1]:
                mid = (base[i - 1][1] + base[i][0]) / 2
                spans[i - 1], spans[i] = (spans[i - 1][0], mid), (mid, spans[i][1])
        text = " ".join(_segment_text(segments[i], ds if i == a else 0, de if i == b else 0)
                        for (a, b), (ds, de) in zip(ranges, trims) for i in range(a, b + 1))
        if p.voice_only:
            text = " ".join(library.audios[i["file"]].text for i in inserts())
        cuts.append(ClipCut(p, ranges[0][0], ranges[-1][1], spans[0][0], spans[-1][1], text, ranges, spans,
                            opener, opener_idx, inserts()))
        used += ranges
        if len(cuts) >= cc["max_clips_per_recording"]:
            break
    return cuts
