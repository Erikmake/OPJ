"""Doblaje: el mismo video de la persona, con su cara, pero con su voz clonada en lugar del audio grabado.

La voz clonada no se toca (es lo que la hace fluida): es la imagen la que se acelera o frena, palabra por palabra, para que la
boca coincida con lo que se oye. Solo sirve si cada frase clonada dice lo que la persona dijo en cámara. El resultado es una
grabación más (video + transcripción) que se edita como cualquier otra, marcada por dentro como voz de IA.
"""
from __future__ import annotations

import difflib
import subprocess
from pathlib import Path

from app.services import media
from app.services.material import AudioClip
from app.services.transcription import Segment, TranscriptResult, Word
from app.services.voice_activity import align_to_audio
from app.services.voice_clone import MARK, _norm

FPS = 30
GAP = 0.22                # respiro entre frases
STEP_COST = {0: 0.7, 1: 0.0, 2: 0.4, 3: 1.6}  # cuadros que avanza la grabación por cuadro del doblaje
CUT_COST = 20.0           # un corte solo vale la pena para saltarse una pausa o palabras que la voz no dice
SYNC_COST = 0.12          # por cuadro² de desfase entre boca y voz (hasta 1,5 cuadros no se nota)
MIN_SAID = 0.6            # parte de las palabras clonadas que deben oírse también en la grabación


class DubError(RuntimeError):
    pass


def anchors(voice: list[Word], original: list[Word]) -> list[tuple[float, float]]:
    """Pares (segundo de la voz clonada, segundo del original) de las palabras que están en las dos."""
    sm = difflib.SequenceMatcher(None, [_norm(w.word) for w in voice], [_norm(w.word) for w in original], autojunk=False)
    pairs = [(voice[a + k], original[b + k]) for a, b, n in sm.get_matching_blocks() for k in range(n)]
    if not voice or len(pairs) / len(voice) < MIN_SAID:
        raise DubError(f"La frase «{' '.join(w.word for w in voice)}» no es lo que se dice en ese tramo de la grabación: "
                       "la boca no calzaría")
    out: list[tuple[float, float]] = []
    for v, o in pairs:
        for tv, to in ((v.start, o.start), (v.end, o.end)):
            if not out or (to > out[-1][1] and (tv - out[-1][0] >= 0.1 or (tv > out[-1][0] and to - out[-1][1] > 0.35))):
                out.append((tv, to))
    return out


def frame_path(knots: list[tuple[float, float]], spoken: list[tuple[float, float]], n: int, start: float,
               limits: tuple[float, float]) -> list[int]:
    """Cuadro de la grabación (a FPS) que se muestra en cada cuadro del doblaje: el recorrido más suave que mantiene la boca
    a tiempo. Repetir, saltarse un cuadro o cortar tiene un costo; desviarse de la voz también, pero solo mientras se habla."""
    import numpy as np

    t = start + np.arange(n) / FPS
    tv, to = (np.array(x) for x in zip(*knots))
    target = np.interp(t, tv, to)
    target = np.where(t < tv[0], to[0] - (tv[0] - t), np.where(t > tv[-1], to[-1] + (t - tv[-1]), target))
    weight = np.array([any(a <= x <= b for a, b in spoken) for x in t]) * 1.0 + 0.02
    lo = max(0, int(min(limits[0], target.min()) * FPS) - 5)
    size = int(max(limits[1], target.max()) * FPS) + 10 - lo
    states = np.arange(size)
    cost, back = np.zeros(size), np.zeros((n, size), dtype=np.int32)
    for k in range(n):
        if k:
            best_from = np.minimum.accumulate(cost)  # corte: se puede saltar hacia adelante desde cualquier punto anterior
            idx = np.maximum.accumulate(np.where(cost == best_from, states, 0))
            new, frm = np.concatenate([[np.inf], best_from[:-1]]) + CUT_COST, np.concatenate([[0], idx[:-1]])
            for step, c in STEP_COST.items():
                cand = np.concatenate([np.full(step, np.inf), cost[:size - step]]) + c
                better = cand < new
                new, frm = np.where(better, cand, new), np.where(better, states - step, frm)
            cost, back[k] = new, frm
        off = np.abs(states + lo - target[k] * FPS)
        cost = cost + weight[k] * SYNC_COST * np.minimum(np.maximum(0, off - 1.5), 12) ** 2
    path = [int(np.argmin(cost))]
    for k in range(n - 1, 0, -1):
        path.append(int(back[k][path[-1]]))
    return [x + lo for x in reversed(path)]


def _at(t: float, knots: list[tuple[float, float]]) -> float:
    if t <= knots[0][0] or t >= knots[-1][0]:
        k = knots[0] if t <= knots[0][0] else knots[-1]
        return k[1] + t - k[0]
    (t0, s0), (t1, s1) = next((a, b) for a, b in zip(knots, knots[1:]) if t <= b[0])
    return s0 + (s1 - s0) * (t - t0) / (t1 - t0)


def dub(video: Path, segments: list[Segment], phrases: list[tuple[AudioClip, int, int]], out: Path) -> tuple[TranscriptResult, dict]:
    """Une las frases en orden. Cada una es (audio clonado, primer segmento, último segmento) de la grabación."""
    import cv2

    probe = media.probe(video)
    original = align_to_audio(segments, video)
    frames: list[int] = []
    jumps, still, drift = 0, 0, []  # calidad: cortes, cuadros quietos y desfase entre boca y voz
    said: list[Segment] = []
    trims: list[tuple[Path, float, float, int]] = []  # audio, desde, hasta, cuadros que ocupa con su respiro
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or FPS
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    for clip, first, last in phrases:
        if not clip.synthetic:
            raise DubError(f"{clip.name} no es voz clonada: el doblaje solo usa audios hechos con el comando `voz`")
        if not 0 <= first <= last < len(original):
            raise DubError(f"{clip.name}: segmentos fuera de la transcripción (0–{len(original) - 1})")
        heard = align_to_audio(clip.segments, clip.path)
        words = [w for s in heard for w in s.words]
        knots = anchors(words, [w for s in original[first:last + 1] for w in s.words])
        a, b = max(0.0, words[0].start - 0.08), min(clip.duration, words[-1].end + 0.12)
        n = round((b - a + GAP) * FPS)
        base = len(frames) / FPS
        path = frame_path(knots, [(w.start, w.end) for w in words], n, a, (original[first].start - 0.2, original[last].end + 0.3))
        jumps += sum(y - x > 3 for x, y in zip(path, path[1:]))
        still += sum(x == y for x, y in zip(path, path[1:]))
        target = [_at(w.start, knots) * FPS for w in words]
        shown = [path[min(n - 1, round((w.start - a) * FPS))] for w in words]
        drift += [abs(x - y) / FPS for x, y in zip(shown, target)]
        frames += [min(count - 1, max(0, round(x / FPS * src_fps))) for x in path]
        trims.append((clip.path, a, b, n))
        moved = [Word(w.start - a + base, w.end - a + base, w.word) for w in words]
        said.append(Segment(moved[0].start, moved[-1].end, " ".join(w.word for w in words), moved))

    w, h = (v // 2 * 2 for v in probe.display_size)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-"]
    chains = []
    for i, (path, a, b, n) in enumerate(trims):
        cmd += ["-i", str(path)]
        chains.append(f"[{i + 1}:a]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS,aresample=48000,afade=t=in:d=0.02,"
                      f"apad=whole_dur={n / FPS:.5f},atrim=end={n / FPS:.5f}[a{i}]")
    graph = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(len(trims))) + f"concat=n={len(trims)}:v=0:a=1[a]"
    cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "fast", "-crf", "14",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-metadata", f"comment={MARK}",
            "-metadata", f"title={' '.join(s.text for s in said)}"[:900], str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    pos, frame = -1, None
    try:
        for want in frames:
            if want < pos or want - pos > 90:
                cap.set(cv2.CAP_PROP_POS_FRAMES, want)
                pos = want - 1
            while pos < want:
                ok, img = cap.read()
                if not ok:
                    break
                frame, pos = img, pos + 1
            if frame is None:
                raise DubError("No se pudo leer la grabación")
            proc.stdin.write((frame if frame.shape[:2] == (h, w) else cv2.resize(frame, (w, h))).tobytes())
    finally:
        cap.release()
        proc.stdin.close()
        code = proc.wait(timeout=600)
    if code != 0:
        raise DubError("FFmpeg no pudo escribir el video doblado")
    drift.sort()
    return TranscriptResult("es", said, "voz-clonada"), {
        "seconds": round(len(frames) / FPS, 1), "phrases": len(said), "cuts": jumps, "still": round(still / len(frames), 2),
        "drift_ms": {"mediana": round(drift[len(drift) // 2] * 1000), "p90": round(drift[int(len(drift) * 0.9)] * 1000)}}
