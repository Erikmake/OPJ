"""Subtítulos ASS grandes, con contorno oscuro y resaltado de la palabra actual."""
from __future__ import annotations

from dataclasses import dataclass

from app.services.transcription import Segment, Word


@dataclass
class Interval:
    """Tramo conservado del original (tiempos absolutos) y su posición en el video final."""

    src_start: float
    src_end: float
    out_start: float

    @property
    def length(self) -> float:
        return self.src_end - self.src_start


def build_timeline(keep: list[tuple[float, float]], offset: float = 0.0) -> list[Interval]:
    """`offset`: segundos que ocupa antes el gancho hablado (el cuerpo del video empieza después)."""
    out, t = [], offset
    for a, b in keep:
        out.append(Interval(a, b, t))
        t += b - a
    return out


def map_time(t: float, timeline: list[Interval]) -> float | None:
    """Tiempo del original -> tiempo del video final. None si cae fuera de todo tramo."""
    for iv in timeline:
        if t < iv.src_start:
            return iv.out_start  # estaba en un silencio recortado: se ancla al tramo siguiente
        if t <= iv.src_end:
            return iv.out_start + (t - iv.src_start)
    return None


def remap_words(segments: list[Segment], timeline: list[Interval], speed: float = 1.0) -> list[Word]:
    """Palabras con tiempos del video final. `speed` > 1 acorta los tiempos (el video se acelera)."""
    words: list[Word] = []
    for seg in segments:
        for w in seg.words:
            s, e = map_time(w.start, timeline), map_time(w.end, timeline)
            if s is None:
                continue
            if e is None:
                last = timeline[-1]
                e = last.out_start + last.length
            if e - s < 0.05:
                e = s + 0.05
            words.append(Word(s / speed, e / speed, w.word, last=w is seg.words[-1]))
    return words


# Palabras que no deben cerrar un bloque: quedan colgando de la frase siguiente.
_DANGLING = {"a", "al", "con", "de", "del", "el", "en", "es", "la", "las", "lo", "los", "mi", "no", "o", "para", "por", "que",
             "se", "si", "su", "sus", "tu", "un", "una", "y", "e"}


def _ends_phrase(w: Word) -> bool:
    return w.last or w.word[-1:] in ".,;:?!"


def chunk_words(words: list[Word], per_chunk: int, max_chars: int = 15) -> list[list[Word]]:
    """Bloques de subtítulos que caben en una línea: se cortan en pausas, puntuación y fin de frase, y no dejan un
    artículo o preposición colgando al final."""
    chunks: list[list[Word]] = []
    cur: list[Word] = []

    def close(keep: list[Word]) -> None:
        nonlocal cur
        if cur:
            chunks.append(cur)
        cur = keep

    for i, w in enumerate(words):
        if cur and (len(cur) >= per_chunk or len(" ".join(x.word for x in [*cur, w])) > max_chars):
            tail: list[Word] = []
            while len(cur) > 1 and cur[-1].word.lower() in _DANGLING and len(tail) < max(1, per_chunk - 1) \
                    and len(" ".join(x.word for x in [cur[-1], *tail, w])) <= max_chars:
                tail.insert(0, cur.pop())
            close(tail)
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if nxt is None or _ends_phrase(w) or nxt.start - w.end > 0.3:
            close([])
            # la frase no termina en una palabra suelta si puede acompañarla la última del bloque anterior
            if len(chunks) > 1 and len(chunks[-1]) == 1 and len(chunks[-2]) > 2 and not _ends_phrase(chunks[-2][-1]) \
                    and chunks[-1][0].start - chunks[-2][-1].end <= 0.3 \
                    and chunks[-2][-2].word.lower() not in _DANGLING \
                    and len(f"{chunks[-2][-1].word} {chunks[-1][0].word}") <= max_chars:
                chunks[-1].insert(0, chunks[-2].pop())
    return chunks


def _ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t - h * 3600 - m * 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _clean(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def build_ass(words: list[Word], cfg: dict, width: int, height: int, extra_style: str = "",
              extra_events: list[str] | None = None) -> str:
    """Subtítulos (+ estilos y eventos extra, p. ej. gancho y gráficos de overlays.py)."""
    font, size = cfg.get("font", "DejaVu Sans"), int(cfg.get("font_size", 82))
    primary, hl = cfg.get("primary_color", "&H00FFFFFF"), cfg.get("highlight_color", "&H0000E5FF")
    outline_c, outline = cfg.get("outline_color", "&H00000000"), int(cfg.get("outline", 6))
    margin_v, per_chunk = int(cfg.get("margin_v", 520)), max(1, int(cfg.get("words_per_chunk", 3)))
    upper = bool(cfg.get("uppercase", False))

    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},{primary},{primary},{outline_c},&H64000000,-1,0,0,0,100,100,0,0,1,"
        f"{outline},2,2,60,60,{margin_v},1\n{extra_style}\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    chunks = chunk_words(words, per_chunk)
    for ci, chunk in enumerate(chunks):
        chunk_end = chunk[-1].end
        if ci + 1 < len(chunks):
            chunk_end = min(max(chunk_end, chunk[-1].end), chunks[ci + 1][0].start)
        tokens = [_clean(w.word.upper() if upper else w.word) for w in chunk]
        for wi, w in enumerate(chunk):
            start = w.start
            end = chunk[wi + 1].start if wi + 1 < len(chunk) else chunk_end
            if end <= start:
                end = start + 0.05
            text = " ".join(
                f"{{\\c{hl}}}{tok}{{\\c{primary}}}" if k == wi else tok for k, tok in enumerate(tokens)
            )
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Default,,0,0,0,,{text}")
    return header + "\n".join(lines + list(extra_events or [])) + "\n"
