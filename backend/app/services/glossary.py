"""Vocabulario propio (config/glosario.yaml) y correcciones de la transcripción."""
from __future__ import annotations

from app.config import glossary_config
from app.services.transcription import Segment, Word

PUNCT = ".,;:!?¡¿…\"'()«»"


def prompt() -> str | None:
    terms = [str(t) for t in glossary_config().get("terms") or []]
    return "Vocabulario: " + ", ".join(terms) + "." if terms else None


def _key(text: str) -> str:
    return text.strip().strip(PUNCT).lower()


def replace_words(seg: Segment, first: int, count: int, text: str) -> Segment:
    """Cambia `count` palabras desde `first` por `text`, repartiendo el tiempo que ocupaban."""
    old, new = seg.words[first:first + count], text.split()
    start, end = old[0].start, old[-1].end
    total = sum(len(t) for t in new) or 1
    words, t = [], start
    for tok in new:
        d = (end - start) * len(tok) / total
        words.append(Word(t, t + d, tok))
        t += d
    out = [*seg.words[:first], *words, *seg.words[first + count:]]
    return Segment(seg.start, seg.end, " ".join(w.word for w in out), out)


def apply_replacements(segments: list[Segment]) -> list[Segment]:
    rules = [([_key(p) for p in str(k).split()], str(v)) for k, v in (glossary_config().get("replacements") or {}).items()]
    out = []
    for seg in segments:
        for pattern, text in rules:
            i = 0
            while pattern and i + len(pattern) <= len(seg.words):
                chunk = seg.words[i:i + len(pattern)]
                if [_key(w.word) for w in chunk] == pattern:
                    last = chunk[-1].word
                    tail = last[len(last.rstrip(PUNCT)):]  # conserva la puntuación
                    seg = replace_words(seg, i, len(pattern), text + tail)
                    i += len(text.split())
                else:
                    i += 1
        out.append(seg)
    return out


def apply_corrections(segments: list[Segment], corrections: list[dict]) -> list[Segment]:
    """Correcciones del plan: [{segment, word, count, text}], con la numeración original de palabras."""
    out = list(segments)
    valid = [c for c in corrections if 0 <= c["segment"] < len(out) and c["text"].strip() and c.get("count", 1) >= 1
             and 0 <= c["word"] and c["word"] + c.get("count", 1) <= len(out[c["segment"]].words)]
    for c in sorted(valid, key=lambda c: (c["segment"], c["word"]), reverse=True):  # de atrás hacia adelante
        out[c["segment"]] = replace_words(out[c["segment"]], c["word"], c.get("count", 1), c["text"])
    return out
