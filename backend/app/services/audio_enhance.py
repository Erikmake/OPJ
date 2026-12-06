"""Mejora de voz y normalización de ritmo, para que todos los videos suenen igual sin importar cómo se grabaron.

Cadena de audio (se aplica sobre el audio ya cortado y unido):
  1. filtro pasa-altos (viento y golpes de aire)  →  2. reducción de ruido (red neuronal RNNoise si el modelo
  está descargado; si no, FFT)  →  3. ecualización de claridad  →  4. aceleración de la voz (`atempo`)
  →  5. nivelador adaptativo + limitador (parejan la voz, sea que hable bajo o alto)  →  6. `loudnorm` en dos pasadas
  (volumen exacto, p. ej. −14 LUFS).

Ritmo: se mide cuántas palabras por minuto se dicen **mientras se habla** (sin pausas) y se acelera hasta un
ritmo objetivo común, con un tope para que no suene artificial.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from app.config import REPO_ROOT
from app.services.transcription import Word


# ----------------------------------------------------------------------------- ritmo de habla
def speech_rate_wpm(words: list[Word], speech_seconds: float) -> float:
    """Palabras por minuto dichas durante el tiempo con voz (las pausas ya recortadas no cuentan)."""
    if speech_seconds <= 0 or not words:
        return 0.0
    return len(words) / speech_seconds * 60.0


def choose_speed(wpm: float, cfg: dict, total_seconds: float = 0.0, max_duration: float | None = None) -> float:
    """Factor de aceleración para llegar al ritmo objetivo, limitado a [min, max].

    Si el video quedaría más largo que `max_duration`, se acelera más (dentro del tope) para que quepa.
    """
    sp = cfg.get("speed", {})
    if not sp.get("enabled", True):
        return 1.0
    lo, hi = float(sp.get("min", 1.0)), float(sp.get("max", 1.25))
    factor = float(sp.get("target_wpm", 180)) / wpm if wpm > 0 else 1.0
    factor = min(max(factor, lo), hi)
    if max_duration and total_seconds / factor > max_duration:
        factor = min(hi, total_seconds / max_duration)
    return round(factor, 3)


def atempo_chain(factor: float) -> str:
    """`atempo` acepta 0,5–2,0 por filtro; se encadena si hiciera falta."""
    if abs(factor - 1.0) < 0.005:
        return ""
    parts = []
    while factor > 2.0:
        parts.append("atempo=2.0")
        factor /= 2.0
    while factor < 0.5:
        parts.append("atempo=0.5")
        factor /= 0.5
    parts.append(f"atempo={factor:.4f}")
    return ",".join(parts)


# ----------------------------------------------------------------------------- cadena de filtros
def rnnoise_model_path(cfg: dict) -> Path | None:
    rel = cfg.get("audio", {}).get("denoise", {}).get("rnnoise_model")
    if not rel:
        return None
    path = Path(rel)
    path = path if path.is_absolute() else REPO_ROOT / path
    return path if path.exists() else None


def ffmpeg_has_filter(name: str) -> bool:
    if shutil.which("ffmpeg") is None:
        return False
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return re.search(rf"\s{name}\s", out) is not None


def cleaning_chain(cfg: dict) -> str:
    """Viento + ruido + claridad. Vacío si la mejora de audio está desactivada."""
    a = cfg.get("audio", {})
    if not a.get("enabled", True):
        return ""
    f = [f"aresample={int(cfg['output'].get('audio_rate', 48000))}"]
    if a.get("highpass_hz"):
        f.append(f"highpass=f={int(a['highpass_hz'])}")
    dn = a.get("denoise", {})
    model = rnnoise_model_path(cfg)
    if model is not None and ffmpeg_has_filter("arnndn"):
        f.append(f"arnndn=m={model.as_posix()}:mix={float(dn.get('rnnoise_mix', 1.0))}")
    if dn.get("fft_reduction_db"):
        f.append(f"afftdn=nr={float(dn['fft_reduction_db'])}:nf={float(dn.get('fft_noise_floor_db', -50))}:tn=1")
    if a.get("presence_eq", True):
        f.append("equalizer=f=250:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1:g=2.5")
    return ",".join(f)


def leveling_chain(cfg: dict) -> str:
    """Nivelador adaptativo + limitador, previos a `loudnorm`.

    `dynaudnorm` sube las partes bajas y baja las altas según la voz de cada momento: funciona igual si se grabó
    muy bajo (−40 LUFS) o fuerte. El limitador deja margen de picos para poder llegar al volumen objetivo.
    """
    a = cfg.get("audio", {})
    if not a.get("enabled", True):
        return ""
    lv = a.get("leveler", {})
    pre = 10 ** (float(a.get("pre_limit_db", -9)) / 20)
    return (f"dynaudnorm=f={int(lv.get('frame_ms', 250))}:g={int(lv.get('gauss', 15))}:p={float(lv.get('peak', 0.9))}"
            f":m={float(lv.get('max_gain_db', 30))}:s={float(lv.get('compress', 10))},"
            f"alimiter=limit={pre:.4f}:level=disabled")


def loudnorm_filter(cfg: dict, measured: dict | None = None) -> str:
    target = float(cfg["output"].get("loudness_target_lufs", -14))
    a = cfg.get("audio", {})
    tp, lra = float(a.get("true_peak_db", -1.5)), float(a.get("lra", 9))
    base = f"loudnorm=I={target}:TP={tp}:LRA={lra}"
    if measured is None:
        return base + ":print_format=json"
    return (base + f":measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
            f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
            f":offset={measured['target_offset']}:linear=true")


def parse_loudnorm_json(stderr: str) -> dict | None:
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if any(str(data.get(k, "")).strip() in ("", "-inf", "inf", "nan") for k in
           ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")):
        return None
    return data


def voice_chain(cfg: dict, speed: float, measured: dict | None, *, final_limit: bool = True) -> str:
    """Cadena completa desde el audio concatenado hasta el volumen final.

    `measured` None => primera pasada (mide); con los valores medidos => segunda pasada (aplica).
    """
    parts = [p for p in (cleaning_chain(cfg), atempo_chain(speed), leveling_chain(cfg)) if p]
    parts.append(loudnorm_filter(cfg, measured))
    if final_limit and cfg.get("audio", {}).get("enabled", True):
        tp = 10 ** (float(cfg.get("audio", {}).get("true_peak_db", -1.5)) / 20)
        parts.append(f"alimiter=limit={tp:.4f}:level=disabled")
    parts.append(f"aresample={int(cfg['output'].get('audio_rate', 48000))}")
    return ",".join(parts)
