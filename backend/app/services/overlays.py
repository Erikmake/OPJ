"""Gancho de los primeros segundos y gráficos animados (cifras, barras, listas, etiquetas), dibujados con ASS.

Todo se quema en el video junto con los subtítulos, sin imágenes externas. Los tiempos que llegan aquí ya están
en el tiempo del video final (después de recortar silencios y acelerar).

Distribución vertical (1080×1920): arriba queda libre la interfaz de TikTok/Instagram, los gráficos van en una
franja superior (`zone_y`, por defecto 300 px) y los subtítulos abajo, así no se tapan entre sí ni con la cara.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services import animations
from app.services.captions import _clean, _ts
from app.services.styles import image_data

OVERLAY_TYPES = ("stat", "bars", "list", "label", "counter", "compare", "image")
MAX_ITEMS = 4

CARD_STYLE = "Card"


@dataclass
class TimedOverlay:
    spec: dict
    start: float
    end: float


@dataclass
class _Palette:
    accent: str
    text: str
    outline: str
    card: str
    card_alpha: str
    bar_bg: str


def _palette(cfg: dict, ov_cfg: dict) -> _Palette:
    def bgr(code: str) -> str:  # "&H00BBGGRR" -> "&HBBGGRR&"
        return "&H" + code.replace("&H", "")[-6:] + "&"

    return _Palette(
        accent=bgr(ov_cfg.get("accent_color", cfg.get("captions", {}).get("highlight_color", "&H0000E5FF"))),
        text=bgr(ov_cfg.get("text_color", "&H00FFFFFF")),
        outline=bgr(ov_cfg.get("outline_color", "&H00000000")),
        card=bgr(ov_cfg.get("card_color", "&H00281C14")),
        card_alpha=str(ov_cfg.get("card_alpha", "&H30&")),
        bar_bg=bgr(ov_cfg.get("bar_bg_color", "&H00604A3A")),
    )


# ----------------------------------------------------------------------------- utilidades de texto
def _greedy(text: str, max_chars: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > max_chars:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def wrap(text: str, max_chars: int) -> list[str]:
    """Reparte el texto en líneas de hasta `max_chars` sin cortar palabras y sin dejar una palabra suelta:
    con el mismo número de líneas que el reparto simple, las deja lo más parejas posible."""
    words = text.split()
    n = len(_greedy(text, max_chars))
    if n < 2 or len(words) < 2:
        return _greedy(text, max_chars)
    target = len(" ".join(words)) / n
    INF = float("inf")
    memo: dict[tuple[int, int], tuple[float, list[str]]] = {}

    def best(i: int, k: int) -> tuple[float, list[str]]:
        if (i, k) in memo:
            return memo[(i, k)]
        if k == 1:
            line = " ".join(words[i:])
            res = ((len(line) - target) ** 2, [line]) if len(line) <= max_chars else (INF, [])
        else:
            res = (INF, [])
            for j in range(i + 1, len(words) - k + 2):
                line = " ".join(words[i:j])
                if len(line) > max_chars:
                    break
                rest_cost, rest = best(j, k - 1)
                cost = (len(line) - target) ** 2 + rest_cost
                if cost < res[0]:
                    res = (cost, [line] + rest)
        memo[(i, k)] = res
        return res

    cost, lines = best(0, n)
    return lines if cost < INF else _greedy(text, max_chars)


def fit_text(text: str, width_px: int, sizes: list[int], max_lines: int, min_single_size: int = 0) -> tuple[list[str], int]:
    """Mayor tamaño de letra con el que el texto cabe en `max_lines` líneas (ancho medio de DejaVu Bold ≈ 0,64 em).

    `min_single_size`: si cabe en una línea con ese tamaño o más, se prefiere una sola línea (tarjetas más bajas)."""
    best = (wrap(text, 8), sizes[-1])
    if min_single_size:
        for size in sizes:
            if size >= min_single_size and len(_greedy(text, max(4, int(width_px / (0.64 * size))))) == 1:
                return [text], size
    for size in sizes:
        lines = wrap(text, max(4, int(width_px / (0.64 * size))))
        if len(lines) <= max_lines:
            return lines, size
        best = (lines, size)
    return best[0][:max_lines], best[1]


# ----------------------------------------------------------------------------- primitivas ASS
def _rect(x: float, y: float, w: float, h: float, color: str, start: float, end: float, *, alpha: str = "&H00&",
          layer: int = 1, fade_in: int = 120, fade_out: int = 150, grow_ms: int = 0) -> str:
    grow = f"\\fscx1\\t(0,{grow_ms},\\fscx100)" if grow_ms else ""
    tags = (f"{{\\an7\\pos({x:.0f},{y:.0f})\\bord0\\shad0\\1c{color}\\1a{alpha}\\fad({fade_in},{fade_out}){grow}\\p1}}"
            f"m 0 0 l {w:.0f} 0 {w:.0f} {h:.0f} 0 {h:.0f}{{\\p0}}")
    return f"Dialogue: {layer},{_ts(start)},{_ts(end)},{CARD_STYLE},,0,0,0,,{tags}"


def _text(x: float, y: float, text: str, size: int, color: str, start: float, end: float, p: _Palette, *,
          anchor: int = 7, bold: bool = True, outline: int = 0, layer: int = 2, pop: bool = False,
          fade_in: int = 120, fade_out: int = 150, spacing: int = 0) -> str:
    anim = "\\fscx70\\fscy70\\t(0,220,\\fscx100\\fscy100)" if pop else ""
    tags = (f"{{\\an{anchor}\\pos({x:.0f},{y:.0f})\\fs{size}\\b{1 if bold else 0}\\1c{color}\\3c{p.outline}"
            f"\\bord{outline}\\shad0\\fsp{spacing}\\fad({fade_in},{fade_out}){anim}}}")
    return f"Dialogue: {layer},{_ts(start)},{_ts(end)},{CARD_STYLE},,0,0,0,,{tags}{_clean(text)}"


def _highlight(line: str, word: str | None, p: _Palette) -> str:
    """Pinta de color de acento la palabra o cifra destacada (coincidencia sin distinguir mayúsculas)."""
    if not word:
        return _clean(line)
    clean, w = _clean(line), _clean(word)
    i = clean.lower().find(w.lower())
    if i < 0:
        return clean
    return clean[:i] + f"{{\\1c{p.accent}}}" + clean[i:i + len(w)] + f"{{\\1c{p.text}}}" + clean[i + len(w):]


# ----------------------------------------------------------------------------- gancho (primeros segundos)
def hook_events(hook: dict, cfg: dict, width: int, p: _Palette, end: float) -> list[str]:
    ov = cfg.get("overlays", {})
    text = (hook.get("text") or "").strip()
    if not text:
        return []
    zone_y = int(ov.get("zone_y", 300))
    lines, size = fit_text(text, width - 160, [112, 100, 90, 80, 70, 62], 3)
    kicker = (hook.get("kicker") or "").strip().upper()
    line_h = int(size * 1.12)
    pad = 36
    kicker_h = 62 if kicker else 0
    height = pad + kicker_h + line_h * len(lines) + pad
    ev = [
        _rect(0, zone_y, width, height, p.card, 0.0, end, alpha=p.card_alpha, layer=1, fade_in=0, fade_out=200),
        _rect(0, zone_y, width, 10, p.accent, 0.0, end, layer=2, fade_in=0, fade_out=200),
        _rect(0, zone_y + height - 10, width, 10, p.accent, 0.0, end, layer=2, fade_in=0, fade_out=200),
    ]
    y = zone_y + pad
    if kicker:
        ev.append(_text(width / 2, y, kicker, 40, p.accent, 0.0, end, p, anchor=8, outline=0, spacing=4,
                        fade_in=0, fade_out=200))
        y += kicker_h
    for line in lines:
        body = _highlight(line, hook.get("highlight"), p)
        tags = (f"{{\\an8\\pos({width / 2:.0f},{y:.0f})\\fs{size}\\b1\\1c{p.text}\\3c{p.outline}\\bord8\\shad0"
                f"\\fad(0,200)\\fscx80\\fscy80\\t(0,200,\\fscx100\\fscy100)}}")
        ev.append(f"Dialogue: 3,{_ts(0.0)},{_ts(end)},{CARD_STYLE},,0,0,0,,{tags}{body}")
        y += line_h
    return ev


# ----------------------------------------------------------------------------- tarjeta a pantalla completa
def card_events(card: dict, cfg: dict, width: int, height: int, p: _Palette, start: float, end: float) -> list[str]:
    """Texto grande centrado, para los tramos con audio aparte (no sale la cara). El fondo (imagen o color) lo pone FFmpeg."""
    text = (card.get("text") or "").strip()
    kicker = (card.get("kicker") or "").strip().upper()
    if not text and not kicker:
        return []
    lines, size = fit_text(text, width - 180, [120, 108, 96, 84, 72, 64], 5) if text else ([], 0)
    line_h = int(size * 1.14)
    kicker_h = 72 if kicker else 0
    block = kicker_h + line_h * len(lines)
    pad = 56
    top = (height - block) / 2 - 80 - pad
    ev = [
        _rect(0, top, width, block + 2 * pad, p.card, start, end, alpha=p.card_alpha, layer=1, fade_in=120, fade_out=150),
        _rect(0, top, width, 10, p.accent, start, end, layer=2, fade_in=120, fade_out=150),
        _rect(0, top + block + 2 * pad - 10, width, 10, p.accent, start, end, layer=2, fade_in=120, fade_out=150),
    ]
    y = top + pad
    if kicker:
        ev.append(_text(width / 2, y, kicker, 44, p.accent, start, end, p, anchor=8, spacing=4))
        y += kicker_h
    for line in lines:
        body = _highlight(line, card.get("highlight"), p)
        tags = (f"{{\\an8\\pos({width / 2:.0f},{y:.0f})\\fs{size}\\b1\\1c{p.text}\\3c{p.outline}\\bord8\\shad0"
                f"\\fad(120,150)\\fscx80\\fscy80\\t(0,200,\\fscx100\\fscy100)}}")
        ev.append(f"Dialogue: 3,{_ts(start)},{_ts(end)},{CARD_STYLE},,0,0,0,,{tags}{body}")
        y += line_h
    return ev


# ----------------------------------------------------------------------------- gráficos
def _card_box(x: int, y: int, w: int, h: int, p: _Palette, start: float, end: float) -> list[str]:
    return [
        _rect(x, y, w, h, p.card, start, end, alpha=p.card_alpha, layer=1),
        _rect(x, y, 12, h, p.accent, start, end, layer=2),
    ]


def stat_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    value, label = str(o.spec.get("value", "")), str(o.spec.get("label", ""))
    vlines, vsize = fit_text(value, w - 80, [150, 130, 110, 96, 84, 72], 2, min_single_size=80)
    llines, lsize = fit_text(label, w - 80, [54, 48, 42], 2) if label else ([], 0)
    h = 40 + len(vlines) * int(vsize * 1.1) + (len(llines) * int(lsize * 1.2) + 20 if llines else 0) + 30
    ev = _card_box(x, zone_y, w, h, p, o.start, o.end)
    y = zone_y + 30
    for line in vlines:
        ev.append(_text(x + w / 2 + 6, y, line, vsize, p.accent, o.start, o.end, p, anchor=8, outline=4, pop=True))
        y += int(vsize * 1.1)
    y += 10
    for line in llines:
        ev.append(_text(x + w / 2 + 6, y, line, lsize, p.text, o.start, o.end, p, anchor=8, outline=3))
        y += int(lsize * 1.2)
    return ev


def bars_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    items = [i for i in (o.spec.get("bars") or o.spec.get("items") or []) if isinstance(i, dict)][:MAX_ITEMS]
    title = str(o.spec.get("title", "")).strip()
    if not items:
        return []
    values = [max(0.0, float(i.get("value", 0) or 0)) for i in items]
    top = max(values) or 1.0
    row_h, title_h = 96, (70 if title else 0)
    h = 30 + title_h + row_h * len(items) + 14
    ev = _card_box(x, zone_y, w, h, p, o.start, o.end)
    y = zone_y + 24
    if title:
        ev.append(_text(x + 40, y, title, 44, p.accent, o.start, o.end, p, outline=0))
        y += title_h
    bar_w = w - 80
    for k, (item, val) in enumerate(zip(items, values)):
        t0 = o.start + 0.25 * k
        shown = str(item.get("display") or item.get("value", ""))
        ev.append(_text(x + 40, y, f"{item.get('label', '')}", 38, p.text, t0, o.end, p, outline=0))
        ev.append(_text(x + w - 40, y, shown, 38, p.accent, t0, o.end, p, anchor=9, outline=0))
        ev.append(_rect(x + 40, y + 50, bar_w, 24, p.bar_bg, t0, o.end, layer=2))
        ev.append(_rect(x + 40, y + 50, max(8.0, bar_w * val / top), 24, p.accent, t0, o.end, layer=3, grow_ms=600))
        y += row_h
    return ev


def list_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    items = [str(i) for i in (o.spec.get("items") or [])][:MAX_ITEMS]
    title = str(o.spec.get("title", "")).strip()
    if not items:
        return []
    size, line_h = 46, 86
    h = 28 + (66 if title else 0) + line_h * len(items) + 12
    ev = _card_box(x, zone_y, w, h, p, o.start, o.end)
    y = zone_y + 24
    if title:
        ev.append(_text(x + 40, y, title, 44, p.accent, o.start, o.end, p, outline=0))
        y += 66
    step = min(1.0, max(0.3, (o.end - o.start - 0.8) / max(1, len(items))))
    for k, item in enumerate(items):
        t0 = o.start + 0.4 + step * k
        lines, fs = fit_text(item, w - 150, [size, 40, 36], 1)
        ev.append(_text(x + 40, y, f"{k + 1}", 50, p.accent, t0, o.end, p, outline=0, pop=True))
        ev.append(_text(x + 100, y + 2, lines[0], fs, p.text, t0, o.end, p, outline=0))
        y += line_h
    return ev


def label_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    lines, size = fit_text(str(o.spec.get("text", "")), w - 90, [64, 56, 48], 2)
    if not lines or not lines[0]:
        return []
    h = 40 + len(lines) * int(size * 1.2) + 10
    ev = _card_box(x, zone_y, w, h, p, o.start, o.end)
    y = zone_y + 28
    for line in lines:
        ev.append(_text(x + 50, y, line, size, p.text, o.start, o.end, p, outline=0))
        y += int(size * 1.2)
    return ev


# ----------------------------------------------------------------------------- cifra que sube (animada)
def parse_number(text: str) -> tuple[float, int] | None:
    """«1.000» -> (1000, 0); «2,5» -> (2.5, 1); «250» -> (250, 0). None si no es un número."""
    t = "".join(ch for ch in str(text).strip() if ch.isdigit() or ch in ".,")
    if not t or not any(ch.isdigit() for ch in t):
        return None
    if re.fullmatch(r"\d{1,3}([.,])\d{3}(\1\d{3})+", t):  # «250.000.000»: varios separadores iguales son siempre miles
        return float(re.sub(r"[.,]", "", t)), 0
    if "." in t and "," in t:  # «1.234,5»: el punto separa miles y la coma los decimales
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        head, _, tail = t.rpartition(",")
        t = (head + tail) if len(tail) == 3 and head else f"{head}.{tail}"
    elif "." in t:
        head, _, tail = t.rpartition(".")
        t = (head + tail) if len(tail) == 3 and head else f"{head}.{tail}"
    try:
        value = float(t)
    except ValueError:
        return None
    return value, (len(t.split(".")[1]) if "." in t else 0)


def format_number(value: float, decimals: int) -> str:
    """Formato chileno: punto para miles y coma para decimales."""
    s = f"{value:,.{decimals}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def counter_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    parsed = parse_number(o.spec.get("value", ""))
    if parsed is None:
        return []
    target, dec = parsed
    prefix, suffix = str(o.spec.get("prefix", "")), str(o.spec.get("suffix", ""))
    label = str(o.spec.get("label", "")).strip()
    full = f"{prefix}{format_number(target, dec)}{suffix}"
    vlines, vsize = fit_text(full, w - 80, [150, 130, 110, 96, 84, 72], 1, min_single_size=72)
    llines, lsize = fit_text(label, w - 80, [54, 48, 42], 2) if label else ([], 0)
    h = 40 + int(vsize * 1.1) + (len(llines) * int(lsize * 1.2) + 20 if llines else 0) + 30
    ev = _card_box(x, zone_y, w, h, p, o.start, o.end)
    # la cifra sube desde 0 con frenado al final (≈14 cuadros por segundo de animación)
    anim = min(1.4, 0.5 * (o.end - o.start))
    n = max(2, int(anim * 14))
    y = zone_y + 30
    for k in range(n + 1):
        t0 = o.start + anim * k / n
        t1 = o.start + anim * (k + 1) / n if k < n else o.end
        frac = 1 - (1 - k / n) ** 3
        shown = f"{prefix}{format_number(round(target * frac, dec), dec)}{suffix}"
        ev.append(_text(x + w / 2 + 6, y, shown, vsize, p.accent, t0, t1, p, anchor=8, outline=4,
                        fade_in=120 if k == 0 else 0, fade_out=150 if k == n else 0))
    y += int(vsize * 1.1) + 10
    for line in llines:
        ev.append(_text(x + w / 2 + 6, y, line, lsize, p.text, o.start, o.end, p, anchor=8, outline=3))
        y += int(lsize * 1.2)
    return ev


# ----------------------------------------------------------------------------- comparación A contra B
def compare_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    sides = [o.spec.get("left") or {}, o.spec.get("right") or {}]
    if not all(str(sd.get("value", "")).strip() for sd in sides):
        return []
    title = str(o.spec.get("title", "")).strip()
    gap = 24
    pw = (w - gap) // 2
    sizes = [fit_text(str(sd.get("value", "")), pw - 40, [110, 96, 84, 72, 62, 54], 1, min_single_size=54) for sd in sides]
    vsize = min(sz for _, sz in sizes)
    labels = [fit_text(str(sd.get("label", "")), pw - 40, [44, 40, 36], 2) if sd.get("label") else ([], 0) for sd in sides]
    lsize = min((sz for _, sz in labels if sz), default=40)
    nlab = max(len(ls) for ls, _ in labels)
    title_h = 64 if title else 0
    h = 24 + title_h + int(vsize * 1.1) + (nlab * int(lsize * 1.2) + 14 if nlab else 0) + 28
    ev = []
    top = zone_y + title_h
    if title:
        ev.append(_text(x + w / 2, zone_y, title, 44, p.accent, o.start, o.end, p, anchor=8, outline=3))
    for k, sd in enumerate(sides):
        px = x + k * (pw + gap)
        t0 = o.start + 0.3 * k
        ev += _card_box(int(px), top, pw, h, p, t0, o.end)
        cx, y = px + pw / 2 + 6, top + 24
        ev.append(_text(cx, y, sizes[k][0][0], vsize, p.accent if k == 1 else p.text, t0, o.end, p, anchor=8, outline=4, pop=True))
        y += int(vsize * 1.1) + 8
        for line in labels[k][0]:
            ev.append(_text(cx, y, line, lsize, p.text, t0, o.end, p, anchor=8, outline=3))
            y += int(lsize * 1.2)
    ev.append(_text(x + w / 2, top + h / 2 - 30, "VS", 56, p.accent, o.start + 0.15, o.end, p, anchor=8, outline=6, pop=True,
                    layer=4))
    return ev


# ----------------------------------------------------------------------------- imágenes subidas por la persona
IMAGE_CARD_W, IMAGE_CARD_H = 900, 440  # modo «card»: marco con la imagen arriba, la cara sigue visible


def image_events(o: TimedOverlay, cfg: dict, width: int, p: _Palette) -> list[str]:
    """Solo el pie de foto (la imagen misma la compone FFmpeg: ver `video_editor._image_filters`)."""
    text = str(o.spec.get("text", "")).strip()
    if not text:
        return []
    zone_y, x, w = int(cfg.get("overlays", {}).get("zone_y", 300)), 90, width - 180
    lines, size = fit_text(text, w - 90, [56, 50, 44], 2)
    h = 36 + len(lines) * int(size * 1.2) + 8
    y0 = zone_y + (IMAGE_CARD_H + 46 if o.spec.get("mode") == "card" else 0)
    ev = _card_box(x, y0, w, h, p, o.start + 0.15, o.end)
    y = y0 + 24
    for line in lines:
        ev.append(_text(x + 50, y, line, size, p.text, o.start + 0.15, o.end, p, outline=0))
        y += int(size * 1.2)
    return ev


SCENE_ONLY = ("cta",)  # solo existen con Remotion (el motor ASS los ignora)
_BUILDERS = {"stat": stat_events, "bars": bars_events, "list": list_events, "label": label_events,
             "counter": counter_events, "compare": compare_events, "image": image_events}


# ----------------------------------------------------------------------------- API
def default_seconds(spec: dict) -> float:
    kind = spec.get("type")
    if float(spec.get("seconds") or 0) > 0:
        return float(spec["seconds"])
    if kind in ("flow", "timeline"):
        return 2.0 + 1.1 * len(spec.get("items") or spec.get("points") or [])
    if kind in ("ring", "map"):
        return 4.0
    if kind == "stat":
        return 3.2
    if kind == "bars":
        return 4.5
    if kind == "list":
        return 1.6 + 1.1 * len(spec.get("items") or [])
    if kind == "counter":
        return 3.6
    if kind == "compare":
        return 4.2
    if kind == "image":
        return 3.0
    if kind == "cta":
        return 4.0
    return 2.6


def overlay_window(o: TimedOverlay, hook_end: float, gap: float, total: float) -> tuple[float, float] | None:
    """Inicio y fin reales de un gráfico (esperan a que termine el gancho). None si queda demasiado corto."""
    start = max(o.start, hook_end + gap if hook_end else o.start)
    end = min(o.end if o.end > start else start + default_seconds(o.spec), total)
    return (start, end) if end - start >= 0.8 else None


def _windows(hook: dict | None, timed: list[TimedOverlay], ov_cfg: dict, total: float, hook_seconds: float):
    """(fin del gancho, [(especificación, inicio, fin)]) de los gráficos que sí caben. Lo comparten ASS y Remotion."""
    gap = float(ov_cfg.get("gap_after_hook", 0.25))
    hook_end = min(hook_seconds, total) if hook and ov_cfg.get("enabled", True) else 0.0
    wins = []
    for o in sorted(timed, key=lambda t: t.start):
        win = overlay_window(o, hook_end, gap, total)
        if win is not None and o.spec.get("type") in (*_BUILDERS, *SCENE_ONLY, *animations.NEW_TYPES):
            wins.append((o.spec, *win))
    return hook_end, wins


def build_overlay_layer(hook: dict | None, timed: list[TimedOverlay], cfg: dict, width: int, total: float,
                        hook_seconds: float, cards: list[tuple[dict, float, float]] | None = None,
                        height: int = 1920) -> tuple[str, list[str]]:
    """Devuelve (línea de estilo, eventos ASS) del gancho, los gráficos y las tarjetas de audios aparte
    (`cards`: [(tarjeta, inicio, fin)]). `total` limita el final de cada uno."""
    ov_cfg = cfg.get("overlays", {})
    p = _palette(cfg, ov_cfg)
    style = (f"Style: {CARD_STYLE},{cfg['captions'].get('font', 'DejaVu Sans')},60,&H00FFFFFF,&H00FFFFFF,&H00000000,"
             "&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1\n")
    events: list[str] = []
    for card, c_start, c_end in cards or []:
        if card.get("timed_scenes") and not str(card.get("text", "")).strip() and not card.get("image"):
            first = animations.simple_version(card["timed_scenes"][0][0])
            card = {**card, "text": " ".join(str(first.get(k) or "") for k in ("title", "value", "text", "label")).strip()}
        events += card_events(card, cfg, width, height, p, c_start, min(c_end, total))
    hook_end, wins = _windows(hook, timed, ov_cfg, total, hook_seconds)
    if hook_end:
        events += hook_events(hook, cfg, width, p, hook_end)
    for spec, w_start, w_end in wins:
        spec = animations.simple_version(spec)
        if spec["type"] in _BUILDERS:
            events += _BUILDERS[spec["type"]](TimedOverlay(spec, w_start, w_end), cfg, width, p)
    return style, events


# ----------------------------------------------------------------------------- escena para Remotion
def _scene_item(spec: dict, start: float, end: float, zone_y: int, demo: bool = False) -> dict | None:
    """Datos limpios de un gráfico para Remotion (los mismos que validan los constructores ASS). None si no sirve."""
    kind = spec.get("type")
    item: dict = {"type": kind, "start": round(start, 3), "end": round(end, 3)}
    if kind == "stat":
        if not str(spec.get("value", "")).strip():
            return None
        item.update(value=str(spec["value"]), label=str(spec.get("label", "")), icon=str(spec.get("icon", "")))
    elif kind == "counter":
        parsed = parse_number(spec.get("value", ""))
        if parsed is None:
            return None
        item.update(target=parsed[0], decimals=parsed[1], prefix=str(spec.get("prefix", "")),
                    suffix=str(spec.get("suffix", "")), label=str(spec.get("label", "")), icon=str(spec.get("icon", "")))
    elif kind == "bars":
        rows = [i for i in (spec.get("bars") or spec.get("items") or []) if isinstance(i, dict)][:MAX_ITEMS]
        if not rows:
            return None
        item.update(title=str(spec.get("title", "")), bars=[
            {"label": str(r.get("label", "")), "value": max(0.0, float(r.get("value", 0) or 0)),
             "display": str(r.get("display") or r.get("value", ""))} for r in rows])
    elif kind == "list":
        rows = [str(i) for i in (spec.get("items") or [])][:MAX_ITEMS]
        if not rows:
            return None
        item.update(title=str(spec.get("title", "")), items=rows)
    elif kind == "label":
        if not str(spec.get("text", "")).strip():
            return None
        item["text"] = str(spec["text"])
    elif kind == "compare":
        sides = [spec.get("left") or {}, spec.get("right") or {}]
        if not all(str(sd.get("value", "")).strip() for sd in sides):
            return None
        item.update(title=str(spec.get("title", "")),
                    left={"value": str(sides[0]["value"]), "label": str(sides[0].get("label", ""))},
                    right={"value": str(sides[1]["value"]), "label": str(sides[1].get("label", ""))})
    elif kind == "cta":
        if not (str(spec.get("title", "")).strip() or str(spec.get("text", "")).strip()):
            return None
        item.update(title=str(spec.get("title", "")), text=str(spec.get("text", "")), meta=str(spec.get("meta", "")))
        if spec.get("path"):
            item["src"] = image_data(str(spec["path"]), 900)[0]
    elif kind == "image" and demo and spec.get("path"):
        # estilo demo: Remotion dibuja la imagen en el escenario (con zoom y recuadro); FFmpeg no la compone
        src, iw, ih = image_data(str(spec["path"]))
        item.update(src=src, iw=iw, ih=ih, text=str(spec.get("text", "")).strip(), mode="stage",
                    callout=[float(v) for v in (spec.get("callout") or [])])
    elif kind == "image":
        if not str(spec.get("text", "")).strip():
            return None  # sin pie de foto la imagen la compone FFmpeg y Remotion no dibuja nada
        card = spec.get("mode") == "card"
        item.update(text=str(spec["text"]), mode="card" if card else "fullscreen",
                    top=zone_y + (IMAGE_CARD_H + 46 if card else 0))
    elif kind in animations.NEW_TYPES:
        data = animations.scene_data(spec)
        if data is None:
            return None
        item.update(data)
    else:
        return None
    if spec.get("full") and kind not in ("image", "cta") and not demo:
        item["full"] = True
    return item


WIPE_SECONDS = 0.27  # lo que tarda la transición (WIPE en Scene.tsx)


def _merge_windows(windows: list[tuple[float, float]]) -> list[dict]:
    """Ventanas de pantalla completa; las que casi se tocan se unen para que el fondo no parpadee."""
    out: list[dict] = []
    for a, b in sorted(windows):
        if out and a - out[-1]["end"] < 0.6:
            out[-1]["end"] = max(out[-1]["end"], round(b, 3))
        else:
            out.append({"start": round(a, 3), "end": round(b, 3)})
    return out


_EST_HEIGHT = {"stat": 330, "counter": 360, "label": 230, "compare": 400, "cta": 560, "flow": 380, "timeline": 330, "ring": 360, "icon": 230}


def _estimated_height(it: dict) -> int:
    """Alto aproximado de un gráfico (px) para centrarlo en el escenario del estilo demo."""
    if it["type"] == "list":
        return 150 + 100 * len(it.get("items") or [])
    if it["type"] == "bars":
        return 150 + 84 * len(it.get("bars") or [])
    return _EST_HEIGHT.get(it["type"], 300)


def _stack_without_overlap(items: list[dict]) -> list[dict]:
    """Dos gráficos no se pisan: el anterior termina cuando empieza el siguiente (si le quedan ≥ 0,7 s; si no, se descarta)."""
    items = sorted(items, key=lambda i: i["start"])
    out: list[dict] = []
    for it in items:
        if out and out[-1]["end"] > it["start"] + 0.02:
            if it["start"] - out[-1]["start"] >= 0.7:
                out[-1]["end"] = round(it["start"], 3)
            else:
                out.pop()
        out.append(it)
    return out


def build_overlay_scene(hook: dict | None, timed: list[TimedOverlay], cfg: dict, total: float, hook_seconds: float,
                        cards: list[tuple[dict, float, float]] | None = None, demo: bool = False) -> dict:
    """Lo mismo que `build_overlay_layer` pero como datos (JSON) para dibujar con Remotion.

    Una tarjeta puede traer `timed_scenes` [(animación, inicio)]: mientras suena el audio se ven esas animaciones a pantalla
    completa, una tras otra, en lugar del texto quieto."""
    ov_cfg = cfg.get("overlays", {})
    zone_y = int(ov_cfg.get("zone_y", 300))
    hook_end, wins = _windows(hook, timed, ov_cfg, total, hook_seconds)
    scene: dict = {"hook": None, "items": [], "cards": [], "zoneY": zone_y, "imageCardH": IMAGE_CARD_H}
    if hook_end and (hook.get("text") or "").strip():
        scene["hook"] = {"kicker": (hook.get("kicker") or "").strip(), "text": hook["text"].strip(),
                         "highlight": (hook.get("highlight") or "").strip(), "seconds": round(hook_end, 3)}
    for spec, w_start, w_end in wins:
        it = _scene_item(spec, w_start, w_end, zone_y, demo)
        if it:
            scene["items"].append(it)
    # los gráficos de Remotion comparten la misma zona: no se pisan (las imágenes que compone FFmpeg fuera de demo quedan aparte)
    shared = [i for i in scene["items"] if demo or i["type"] != "image"]
    apart = [i for i in scene["items"] if i not in shared]
    scene["items"] = sorted(_stack_without_overlap(shared) + apart, key=lambda i: i["start"])
    full = [(i["start"], i["end"]) for i in scene["items"] if i.get("full")]
    for card, c_start, c_end in cards or []:
        c_end = min(c_end, total)
        marks = sorted(card.get("timed_scenes") or [], key=lambda m: m[1])
        shown = []
        for k, (spec, at) in enumerate(marks):
            until = marks[k + 1][1] if k + 1 < len(marks) else c_end
            it = _scene_item({**spec, "full": True}, c_start if k == 0 else at, until, zone_y)
            if it and it["end"] - it["start"] >= 0.7:
                shown.append(it)
        if shown:
            for i in scene["items"]:  # un gráfico anterior no se queda encima de la escena
                if i["start"] < c_start < i["end"]:
                    i["end"] = round(c_start, 3)
            scene["items"] = sorted([i for i in scene["items"] if i["end"] - i["start"] >= 0.5] + shown, key=lambda i: i["start"])
            full.append((max(0.0, c_start - WIPE_SECONDS), min(total, c_end + WIPE_SECONDS)))  # el barrido tapa y destapa la cara
            continue
        if (card.get("text") or card.get("kicker") or "").strip():
            scene["cards"].append({"kicker": (card.get("kicker") or "").strip(), "text": (card.get("text") or "").strip(),
                                   "highlight": (card.get("highlight") or "").strip(),
                                   "start": round(c_start, 3), "end": round(c_end, 3)})
    scene["backdrops"] = _merge_windows(full)
    return scene
