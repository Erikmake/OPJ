"""Control técnico (FFprobe) y visual (fotogramas representativos) posterior al render."""
from __future__ import annotations

from pathlib import Path

from app.config import video_config
from app.services import media


def inspect_video(path: Path) -> dict:
    cfg = video_config()
    out, qc = cfg["output"], cfg["qc"]
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str, blocking: bool = True) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail, "blocking": blocking})

    try:
        p = media.probe(path)
    except media.MediaError as exc:
        return {"passed": False, "checks": [{"check": "probe", "ok": False, "detail": str(exc), "blocking": True}]}

    width = int(out.get("draft_width") or out["width"])  # borrador: más chico, misma proporción
    height = round(out["height"] * width / out["width"] / 2) * 2
    check("resolucion", (p.width, p.height) == (width, height), f"{p.width}x{p.height}")
    check("fps", p.fps is not None and abs(p.fps - out["fps"]) < 0.5, f"{p.fps}")
    check("codec_video", p.video_codec == "h264", str(p.video_codec))
    check("codec_audio", p.audio_codec == "aac", str(p.audio_codec))
    check("pix_fmt", p.pix_fmt == "yuv420p", str(p.pix_fmt))
    check("duracion", qc["min_duration"] <= p.duration <= qc["max_duration"], f"{p.duration:.2f}s")
    fmt = p.raw.get("format", {}).get("format_name", "")
    check("contenedor_mp4", "mp4" in fmt, fmt)

    frames = []
    for frac in (0.1, 0.5, 0.9):
        t = p.duration * frac
        try:
            mean, std = media.gray_frame_stats(path, t)
            frames.append({"t": round(t, 2), "luma": round(mean, 1), "std": round(std, 1)})
        except media.MediaError as exc:
            check(f"fotograma_{frac}", False, str(exc))
    if frames:
        black = [f for f in frames if f["luma"] < qc["black_frame_luma"]]
        check("sin_fotogramas_negros", len(black) == 0, f"{frames}")
        flat = [f for f in frames if f["std"] < qc["frozen_std"]]
        check("imagen_con_contenido", len(flat) < len(frames), f"{len(flat)} fotogramas planos de {len(frames)}")

    lufs = media.measure_loudness(path)
    target = out.get("loudness_target_lufs", -14)
    check("loudness", lufs is not None and abs(lufs - target) <= qc["loudness_tolerance"],
          f"{lufs} LUFS (objetivo {target})", blocking=False)

    passed = all(c["ok"] for c in checks if c["blocking"])
    return {"passed": passed, "checks": checks, "frames": frames, "duration": p.duration}
