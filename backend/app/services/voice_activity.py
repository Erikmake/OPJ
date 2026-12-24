"""Dónde hay voz de verdad en una grabación: pausas y límites reales de cada palabra.

Whisper marca las palabras con un error de hasta ~0,3 s (sobre todo después de una pausa). Aquí se mide la energía de la
voz para (1) encontrar las pausas con un umbral que se adapta al ruido y al volumen de cada grabación y (2) mover los
límites de las palabras a los valles de energía, para que los cortes no se coman sílabas ni dejen restos.
"""
from __future__ import annotations

import array
import logging
import math
import subprocess
from functools import lru_cache
from pathlib import Path

from app.services.transcription import Segment, Word

log = logging.getLogger(__name__)

RATE = 8000
HOP = 0.01  # segundos por valor de la envolvente
MIN_RANGE_DB = 12.0  # con menos diferencia entre voz y fondo no se distinguen las pausas
FLOOR_DB = -75.0


class VoiceMap:
    """Envolvente de energía (dB) cada 10 ms, en la banda de la voz."""

    def __init__(self, levels: list[float]):
        self.levels = levels
        ordered = sorted(levels)
        n = len(ordered)
        self.noise = ordered[int(n * 0.03)] if n else FLOOR_DB
        self.speech = ordered[min(n - 1, int(n * 0.90))] if n else FLOOR_DB
        span = self.speech - self.noise
        self.threshold = self.noise + min(0.45 * span, max(0.0, span - 8.0)) if span >= MIN_RANGE_DB else None

    def _i(self, t: float) -> int:
        return min(max(0, round(t / HOP)), len(self.levels))

    def loud(self, i: int) -> bool:
        return 0 <= i < len(self.levels) and (self.threshold is None or self.levels[i] > self.threshold)

    def silences(self, start: float, end: float, min_silence: float, blip: float = 0.04) -> list[tuple[float, float]]:
        """Pausas de al menos `min_silence` en [start, end]. Un chasquido de menos de `blip` no interrumpe la pausa."""
        if self.threshold is None:
            return []
        i, stop, out = self._i(start), self._i(end), []
        need = max(1, round(blip / HOP))
        begin = i
        run = 0
        for k in range(i, stop):
            run = run + 1 if self.loud(k) else 0
            if run == need:
                onset = k - need + 1
                if (onset - begin) * HOP >= min_silence:
                    out.append((max(start, begin * HOP), onset * HOP))
            if run >= need:
                begin = k + 1
        if (stop - begin) * HOP >= min_silence:
            out.append((max(start, begin * HOP), end))
        return out

    def valley(self, a: float, b: float, prefer: float) -> float:
        """Punto más silencioso entre `a` y `b`; a igual energía, el más cercano a `prefer`."""
        lo, hi = self._i(a), self._i(b)
        if hi <= lo:
            return prefer
        def cost(k: int) -> float:
            win = self.levels[max(0, k - 1):k + 2]
            return sum(win) / len(win) + 12.0 * abs(k * HOP - prefer)
        return min(range(lo, hi), key=cost) * HOP

    def onset(self, a: float, b: float) -> float | None:
        """Primer instante con voz sostenida (40 ms) en [a, b]."""
        run = 0
        for k in range(self._i(a), self._i(b)):
            run = run + 1 if self.loud(k) else 0
            if run == 4:
                return (k - 3) * HOP
        return None

    def offset(self, a: float, b: float) -> float | None:
        """Último instante con voz en [a, b]."""
        for k in range(self._i(b) - 1, self._i(a) - 1, -1):
            if self.loud(k) and self.loud(k - 1):
                return (k + 1) * HOP
        return None


@lru_cache(maxsize=16)
def _load(path: str, mtime: float, size: int) -> VoiceMap:
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-af", "highpass=f=120,lowpass=f=3800", "-ac", "1",
                           "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True, timeout=600)
    data = array.array("h")
    data.frombytes(proc.stdout[:len(proc.stdout) // 2 * 2])
    hop = int(RATE * HOP)
    power = []
    for i in range(0, len(data) - hop + 1, hop):
        power.append(sum(x * x for x in data[i:i + hop]) / hop)
    levels = []
    for i in range(len(power)):  # ventana de 30 ms
        win = power[max(0, i - 1):i + 2]
        levels.append(max(FLOOR_DB, 10 * math.log10(sum(win) / len(win) / 32768.0 ** 2 + 1e-12)))
    return VoiceMap(levels)


def voice_map(path: Path) -> VoiceMap:
    st = Path(path).stat()
    return _load(str(path), st.st_mtime, st.st_size)


def align_words(segments: list[Segment], vm: VoiceMap) -> list[Segment]:
    """Mismos segmentos y palabras, con los límites corregidos según la voz. No cambia textos ni cantidades."""
    if vm.threshold is None:
        return segments
    flat = [w for s in segments for w in s.words]
    out: list[Word] = []
    carry: float | None = None  # inicio obligado de la palabra actual cuando la anterior se alargó
    for i, w in enumerate(flat):
        nxt = flat[i + 1] if i + 1 < len(flat) else None
        start = w.start if carry is None else max(carry, w.start)
        prev_end = out[-1].end if out else 0.0
        start = max(start, prev_end)
        moved = carry is not None and carry > w.start + 0.08
        carry = None
        if not vm.loud(vm._i(start)) or not vm.loud(vm._i(start) + 2):
            on = vm.onset(start, min(w.end + 0.35, start + 1.6))
            if on is not None and on > start + 0.05:
                moved, start = True, on
        end = w.end
        letters = sum(c.isalnum() for c in w.word)
        # un golpe de voz corto y luego una pausa: es el final de la palabra anterior («dos mil tre-ce»), no esta
        if out and start - prev_end < 0.25:
            gap = next(iter(vm.silences(start, end + 0.1, 0.25)), None)
            if gap and 0.03 < gap[0] - start < min(0.3, 0.045 * letters) and gap[1] < end + 0.09:
                out[-1].end = round(gap[0] + 0.03, 3)
                moved, start = True, gap[1]
        adjacent = nxt is not None and nxt.start - w.end < 0.12
        if moved:
            # la palabra empezó más tarde de lo que creía Whisper: su final también se corre al siguiente valle
            lo = max(end - 0.08, start + min(0.045 * letters, 0.4))
            end = vm.valley(lo, lo + 0.22, max(lo, end))
        elif adjacent:
            end = vm.valley(max(start + 0.05, end - 0.07), end + 0.07, end)
        off = vm.offset(start, end)
        if off is not None and end - off > 0.06:  # la marca llegaba hasta dentro de la pausa
            end = max(start + 0.05, off + 0.03)
        end = max(end, start + 0.05)
        if nxt is not None and adjacent and end > nxt.start + 0.01:
            carry = end
        out.append(Word(round(start, 3), round(end, 3), w.word))
    result, k = [], 0
    for s in segments:
        words = out[k:k + len(s.words)]
        k += len(s.words)
        result.append(Segment(words[0].start, words[-1].end, s.text, words) if words else s)
    return result


def align_to_audio(segments: list[Segment], path: Path) -> list[Segment]:
    """Como `align_words`, pero nunca interrumpe la edición: si algo falla se usan las marcas originales."""
    try:
        return align_words(segments, voice_map(path))
    except Exception as exc:  # noqa: BLE001
        log.warning("No se pudieron ajustar las marcas de palabra: %s", exc)
        return segments
