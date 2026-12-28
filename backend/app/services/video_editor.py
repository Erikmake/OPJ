"""Render del video final con FFmpeg: une tramos, recorta silencios, acelera al ritmo objetivo, vertical 1080×1920,
subtítulos, gancho y gráficos, voz limpia y volumen fijo."""
from __future__ import annotations

import copy
import logging
import random
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.config import REPO_ROOT, video_config
from app.services import audio_enhance, media, remotion_layer, stabilization
from app.services.captions import Interval, build_ass, build_timeline, map_time, remap_words
from app.services.material import AudioInsert
from app.services.framing import Crop, compute_crop
from app.services.overlays import (IMAGE_CARD_H, IMAGE_CARD_W, TimedOverlay, build_overlay_layer,
                                   build_overlay_scene, default_seconds, overlay_window)
from app.services.styles import resolve_style, zoom_expression, zoom_filter
from app.services.transcription import Segment, Word
from app.services.voice_activity import voice_map

log = logging.getLogger(__name__)


@dataclass
class RenderResult:
    output: Path
    thumbnail: Path
    duration: float
    removed_seconds: float
    crop: Crop
    cpu_seconds: float
    speed: float = 1.0
    wpm: float = 0.0
    loudness: dict = field(default_factory=dict)  # medición de la 1.ª pasada de volumen y objetivo
    overlays_drawn: int = 0
    stabilization: dict = field(default_factory=dict)  # temblor medido y si se corrigió


def keep_intervals(src: Path, start: float, end: float, cfg: dict) -> list[tuple[float, float]]:
    if not cfg.get("enabled", True):
        return [(start, end)]
    silences = voice_map(src).silences(start, end, float(cfg["min_silence"]))
    gap = float(cfg.get("keep_gap", 0.18)) / 2
    keep, cursor = [], start
    for s, e in silences:
        a, b = cursor, s + gap
        if b - a > 0.05:
            keep.append((a, min(b, end)))
        cursor = max(cursor, e - gap)
    if end - cursor > 0.05:
        keep.append((cursor, end))
    return keep or [(start, end)]


def _music_track(cfg: dict) -> Path | None:
    if not cfg.get("enabled"):
        return None
    folder = REPO_ROOT / cfg.get("directory", "music")
    tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in {".mp3", ".m4a", ".wav", ".aac"}) if folder.exists() else []
    return random.choice(tracks) if tracks else None


def _image_filter(idx: int, label: str, spec: dict, start: float, end: float, W: int, H: int, fps: int,
                  zone_y: int) -> tuple[str, int, int]:
    """Cadena de FFmpeg para una imagen subida: encuadre, movimiento suave (zoom o paneo) y entrada/salida con fundido.

    Devuelve (cadena, x, y) donde x, y es la posición en el video. `fullscreen` tapa todo el cuadro (se sigue oyendo tu audio);
    `card` es un marco arriba y la cara sigue visible.
    """
    card = spec.get("mode") == "card"
    w, h = (IMAGE_CARD_W, IMAGE_CARD_H) if card else (W, H)
    n = max(1, int((end - start) * fps))
    motion = spec.get("motion", "zoom_in")
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_out":
        z, x = f"1.12-0.12*on/{n}", cx
    elif motion == "pan":
        z, x = "1.12", f"(iw-iw/zoom)*on/{n}"
    elif motion == "none":
        z, x = "1", cx
    else:
        z, x = f"1+0.12*on/{n}", cx
    border = f",pad={w + 16}:{h + 16}:8:8:color=0xFFE500" if card else ""
    fade = min(0.2, (end - start) / 4)
    chain = (f"[{idx}:v]scale={2 * w}:{2 * h}:force_original_aspect_ratio=increase,crop={2 * w}:{2 * h},"
             f"zoompan=z='{z}':x='{x}':y='{cy}':d=1:s={w}x{h}:fps={fps}{border},setsar=1,format=yuva420p,"
             f"setpts=PTS+{start:.3f}/TB,fade=t=in:st={start:.3f}:d={fade:.2f}:alpha=1,"
             f"fade=t=out:st={end - fade:.3f}:d={fade:.2f}:alpha=1[{label}]")
    px, py = ((W - (w + 16)) // 2, zone_y) if card else (0, 0)
    return chain, px, py


def render_clip(src: Path, probe: media.ProbeResult, start: float, end: float,
                segments: list[Segment], workdir: Path, name: str, *,
                spans: list[tuple[float, float]] | None = None, hook: dict | None = None,
                overlays: list[dict] | None = None, opener: tuple[float, float] | None = None,
                opener_segments: list[Segment] | None = None, inserts: list[AudioInsert] | None = None,
                style: str = "hablado", captions_mode: str | None = None, emphasis: list[str] | None = None,
                names: list[str] | None = None, zooms: list[dict] | None = None, voice_only: bool = False) -> RenderResult:
    """Renderiza un video. `spans` son los tramos del original (segundos) que se unen en orden; sin ellos se usa
    [start, end]. `segments` deben ser solo los de esos tramos. `overlays` traen `at` (segundos del original).
    `opener` es el gancho hablado: una frase corta del original (de cualquier parte) que va antes del cuerpo.
    `inserts` son audios grabados aparte: suenan con una tarjeta (imagen o texto) y no se ve la cara.
    `voice_only`: suenan solo los `inserts`, en orden, y no se usa la imagen ni el audio de la grabación.
    `style` es el estilo que eligió el director (hablado | dinamico | demo); `zooms` son primeros planos de la cara
    (`at` en segundos del original, `seconds`, `scale`); `emphasis` y `names` marcan palabras en los subtítulos limpios."""
    cfg = video_config()
    out_cfg = cfg["output"]
    W, H, fps = int(out_cfg["width"]), int(out_cfg["height"]), int(out_cfg["fps"])
    workdir.mkdir(parents=True, exist_ok=True)
    t0 = time.process_time()
    wall0 = time.time()
    spans = spans or [(start, end)]
    has_audio = bool(probe.audio_codec)

    inserts = list(inserts or [])
    if inserts and not has_audio:
        raise ValueError("Los audios aparte necesitan un video con audio")
    sil_cfg = cfg.get("silence", {})

    splan = resolve_style(style, captions_mode, cfg)
    use_remotion = cfg.get("style", {}).get("engine", "remotion") == "remotion" and remotion_layer.available()
    if splan.demo and not use_remotion:
        raise remotion_layer.RemotionError("El estilo `demo` necesita Remotion (Node + `npm install` en remotion/); "
                                           "elige otro estilo o ejecuta scripts/setup_editor.sh")

    # 1. Piezas del video final, en orden: audios que abren el video, gancho hablado, y el cuerpo con sus audios aparte.
    #    Cada pieza es: "face" (tu cara con tu audio), "opener" (gancho hablado) o "card" (audio aparte con tarjeta).
    pieces: list[dict] = []

    def add_cards(before: int | None) -> None:
        for ins in inserts:
            if ins.before_range == before:
                # los audios grabados aparte se aprietan un poco más: sin aire al inicio ni al final
                ks = keep_intervals(ins.clip.path, 0.0, ins.clip.duration, {**sil_cfg, "min_silence": 0.35})
                pieces.append({"kind": "card", "ins": ins, "keep": ks, "len": sum(y - x for x, y in ks)})

    add_cards(None)
    if opener:
        pieces.append({"kind": "opener", "span": opener, "a": opener[0], "b": opener[1], "len": opener[1] - opener[0]})
    for i, (a, b) in enumerate(spans):
        add_cards(i)
        if voice_only:
            continue
        for ka, kb in (keep_intervals(src, a, b, sil_cfg) if has_audio else [(a, b)]):
            pieces.append({"kind": "face", "span": (a, b), "a": ka, "b": kb, "len": kb - ka})
    for pc in pieces:  # cada pieza dura un número exacto de cuadros: imagen, voz y subtítulos no se desfasan
        pc["n"] = max(1, round(pc["len"] * fps))
        pc["len"] = pc["n"] / fps
        if pc["kind"] != "card":
            pc["b"] = pc["a"] + pc["len"]
    t = 0.0
    timeline = []  # solo el cuerpo (tramos con tu audio original): sirve para ubicar subtítulos y gráficos
    for pc in pieces:
        pc["out"] = t
        if pc["kind"] == "face":
            timeline.append(Interval(pc["a"], pc["b"], t))
        t += pc["len"]
    total = t
    open_len = next((pc["len"] for pc in pieces if pc["kind"] == "opener"), 0.0)

    # el recorte por palabra deja fuera palabras de los segmentos (p. ej. «Ya que»): no deben salir en los subtítulos
    def _inside(w, spans_):
        mid = (w.start + w.end) / 2
        return any(x <= mid <= y for x, y in spans_)

    body_segments = [Segment(s.start, s.end, s.text, [w for w in s.words if _inside(w, spans)]) for s in segments]
    open_words = []
    if opener:
        oa, ob = opener
        open_words = [w for s in (opener_segments or []) for w in s.words if oa <= (w.start + w.end) / 2 <= ob]
    card_words = {id(pc): remap_words(pc["ins"].clip.segments, build_timeline(pc["keep"], offset=pc["out"]), 1.0)
                  for pc in pieces if pc["kind"] == "card"}

    # 2. Ritmo de habla -> velocidad (igual para todos los videos, hable lento o rápido)
    words_all = ([w for seg in body_segments for w in seg.words] + open_words
                 + [w for pc in pieces if pc["kind"] == "card" for w in pc["ins"].clip.words])
    wpm = audio_enhance.speech_rate_wpm(words_all, total) if has_audio else 0.0
    speed = audio_enhance.choose_speed(wpm, cfg, total, float(cfg["clips"]["max_duration"])) if has_audio else 1.0
    final_total = total / speed

    # 3. Encuadre vertical
    src_w, src_h = probe.display_size
    fw, fh = (splan.layout["face"]["w"], splan.layout["face"]["h"]) if splan.demo else (W, H)
    crop = compute_crop(src, spans, src_w, src_h, fw, fh,
                        {**cfg["framing"], **({"max_zoom": 1.0} if splan.demo else {})})

    # 4. Subtítulos + gancho + gráficos + tarjetas (tiempos del video final, ya acelerado)
    ass_path = workdir / f"{name}.ass"
    drawn = 0
    layer_path: Path | None = None  # capa transparente de Remotion (si se usa)
    timed = []
    for o in overlays or []:
        at = map_time(float(o["at"]), timeline)
        if at is not None:
            ts = at / speed
            timed.append(TimedOverlay(o, ts, ts + default_seconds(o)))
    ov_cfg = cfg.get("overlays", {})
    hook_card = any(pc["kind"] == "card" and pc["ins"].before_range is None for pc in pieces) and bool(hook)
    hook_secs = (min(3.0, max(1.5, open_len / speed)) if opener else float(ov_cfg.get("hook_seconds", 2.0)))
    hook_end = 0.0 if (not hook or hook_card or not ov_cfg.get("enabled", True)) else min(hook_secs, final_total)
    image_wins = []  # imágenes subidas: se componen con FFmpeg en la misma ventana de tiempo que su pie de foto
    for o in timed:
        if o.spec.get("type") == "image" and o.spec.get("path") and not splan.demo:
            win = overlay_window(o, hook_end, float(ov_cfg.get("gap_after_hook", 0.25)), final_total)
            if win:
                image_wins.append((o.spec, *win))
    if cfg["captions"].get("enabled", True):
        words: list[Word] = []
        for pc in pieces:
            if pc["kind"] == "opener":
                words += [Word((pc["out"] + w.start - opener[0]) / speed, (pc["out"] + w.end - opener[0]) / speed, w.word)
                          for w in open_words]
            elif pc["kind"] == "card":
                words += [Word(w.start / speed, w.end / speed, w.word) for w in card_words[id(pc)]]
        words += remap_words(body_segments, timeline, speed)
        words.sort(key=lambda w: w.start)
        extra_style, extra_events = "", []
        cards = []
        for pc in pieces:
            if pc["kind"] != "card":
                continue
            card = dict(pc["ins"].card or {})
            if card.get("scenes"):  # animaciones atadas a las palabras del audio aparte
                spoken, tl = pc["ins"].clip.words, build_timeline(pc["keep"], offset=pc["out"])
                marks = [(sc, map_time(spoken[min(int(sc.get("at_word", 0)), len(spoken) - 1)].start, tl) if spoken else pc["out"])
                         for sc in card["scenes"]]
                card["timed_scenes"] = [(sc, at / speed) for sc, at in marks if at is not None]
            if pc["ins"].before_range is None and hook:  # el audio que abre el video muestra el gancho en pantalla
                hook_card = True
                card = {**{k: v for k, v in hook.items() if k in ("kicker", "text", "highlight")},
                        **{k: v for k, v in card.items() if v}}
            cards.append((card, pc["out"] / speed, (pc["out"] + pc["len"]) / speed))
        shown_hook = None if hook_card else hook
        if use_remotion:
            # motor nuevo: subtítulos, gancho y gráficos animados como un video transparente
            try:
                scene = build_overlay_scene(shown_hook, timed, cfg, final_total, hook_secs, cards=cards, demo=splan.demo)
                if voice_only and not any(pc["ins"].image for pc in pieces):  # un fondo por audio, con barrido entre ellos
                    scene["backdrops"] = [{"start": round(a, 3), "end": round(final_total, 3), "tone": i} for i, (_, a, _b) in enumerate(cards)]
                layer_path = remotion_layer.render_layer(scene, words, final_total, workdir / f"{name}_capa", cfg,
                                                         plan=splan, emphasis=emphasis, names=names)
                drawn = len(scene["items"]) + len(scene["cards"]) + (1 if scene["hook"] else 0)
            except remotion_layer.RemotionError as exc:
                if splan.demo:
                    raise  # el estilo demo no tiene alternativa en ASS
                log.warning("Remotion falló, se usan los gráficos ASS: %s", exc)
                layer_path = None
        if layer_path is None:
            if hook or timed or cards:
                extra_style, extra_events = build_overlay_layer(
                    shown_hook, timed, cfg, W, final_total,
                    hook_secs,  # con gancho hablado, la tarjeta dura lo que dura esa frase (entre 1,5 y 3 s)
                    cards=cards, height=H)
                drawn = len(extra_events)
            ass_path.write_text(build_ass(words, cfg["captions"], W, H, extra_style, extra_events), encoding="utf-8")

    # 5. Grafo de filtros. Entrada con búsqueda rápida al inicio; los tramos se expresan relativos a `start`.
    #    El gancho lleva su propia entrada: si compartiera la del cuerpo, FFmpeg tendría que guardar en memoria todos los
    #    cuadros anteriores a él (~0,1 GB por segundo de distancia).
    inputs: list[str] = []
    n_in = 0
    for kind in ("face", "opener"):
        group = [pc for pc in pieces if pc["kind"] == kind]
        if not group:
            continue
        t_in = max(0.0, min(pc["a"] for pc in group))
        inputs += ["-ss", f"{t_in:.3f}", "-t", f"{max(pc['b'] for pc in group) - t_in + 0.2:.3f}", "-i", str(src)]
        for pc in group:
            pc["src_idx"], pc["t_in"] = n_in, t_in
        n_in += 1
    for pc in pieces:
        if pc["kind"] != "card":
            continue
        pc["a_idx"] = n_in
        inputs += ["-i", str(pc["ins"].clip.path)]
        n_in += 1
        if pc["ins"].image:
            pc["i_idx"] = n_in
            inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{pc['len']:.3f}", "-i", str(pc["ins"].image)]
            n_in += 1
    src_inputs = list(inputs)  # lo que necesita la voz, sin imágenes ni capa de gráficos
    vfit = (f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y},scale={fw}:{fh}:flags=lanczos{media.sdr_filter(probe)},"
            "setsar=1,format=yuv420p")
    # Estabilización: se mide por tramo continuo, ya encuadrado (mismos cuadros al medir y al corregir)
    takes: dict[tuple, dict] = {}
    for pc in pieces:
        if pc["kind"] != "card":
            takes.setdefault((pc["src_idx"], pc["span"]), {"pieces": []})["pieces"].append(pc)
    for k, ((si, _), take) in enumerate(takes.items()):
        ra = min(pc["a"] for pc in take["pieces"]) - take["pieces"][0]["t_in"]
        rb = max(pc["b"] for pc in take["pieces"]) - take["pieces"][0]["t_in"]
        take["chain"] = f"[{si}:v]trim=start={ra:.4f}:end={rb:.4f},{vfit}"
        take["trf"] = workdir / f"{name}_mov{k}.trf"
    stab = stabilization.analyze(src_inputs, [(t["chain"], t["trf"]) for t in takes.values()], fw, fh,
                                 probe.fps or fps, cfg.get("stabilization", {}))
    stabilized = stab is not None and stab.applied
    vpad = ""
    if splan.demo:  # la cara va en un marco sobre un fondo liso; Remotion redondea las esquinas
        bg = splan.layout["bg"].lstrip("#")
        vpad = f",pad={W}:{H}:{splan.layout['face']['x']}:{splan.layout['face']['y']}:color=0x{bg}"
    afit = f"aresample={int(out_cfg['audio_rate'])},aformat=sample_fmts=fltp:channel_layouts=stereo"

    def exact_audio(pc: dict) -> str:
        """Mismo largo que la imagen, con un fundido mínimo para que el corte no haga «clic»."""
        samples = round(pc["n"] * int(out_cfg["audio_rate"]) / fps)
        return (f"apad=whole_len={samples},atrim=end_sample={samples},afade=t=in:d=0.006,"
                f"afade=t=out:st={max(0.0, pc['len'] - 0.006):.4f}:d=0.006")

    parts, labels, a_parts, a_labels = [], [], [], []
    if stabilized:
        for k, take in enumerate(takes.values()):
            for m, pc in enumerate(take["pieces"]):
                pc["steady"] = f"[st{k}_{m}]"
            parts.append(f"{take['chain']},{stab.transform.format(trf=take['trf'].as_posix())},format=yuv420p,"
                         f"split={len(take['pieces'])}{''.join(pc['steady'] for pc in take['pieces'])}")
    for j, pc in enumerate(pieces):
        if pc["kind"] == "card":
            L = pc["len"]
            if pc.get("i_idx") is not None:
                parts.append(f"[{pc['i_idx']}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                             f"eq=brightness=-0.3:saturation=0.9,setsar=1,fps={fps},format=yuv420p,"
                             f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={pc['n']},setpts=PTS-STARTPTS[v{j}]")
            else:
                parts.append(f"color=c=0x14121C:s={W}x{H}:r={fps},trim=end_frame={pc['n']},format=yuv420p,setsar=1[v{j}]")
            subs = []
            for m, (ka, kb) in enumerate(pc["keep"]):
                a_parts.append(f"[{pc['a_idx']}:a]atrim=start={ka:.3f}:end={kb:.3f},asetpts=PTS-STARTPTS,{afit}[a{j}_{m}]")
                subs.append(f"[a{j}_{m}]")
            join = f"{''.join(subs)}concat=n={len(subs)}:v=0:a=1," if len(subs) > 1 else subs[0]
            a_parts.append(f"{join}{exact_audio(pc)}[a{j}]")
            labels.append(f"[v{j}]")
            a_labels.append(f"[a{j}]")
            continue
        ra, rb, si = pc["a"] - pc["t_in"], pc["b"] - pc["t_in"], pc["src_idx"]
        fit = f"null{vpad}" if stabilized else f"{vfit}{vpad}"  # estabilizado: el tramo ya viene encuadrado
        parts.append(f"{pc.get('steady') or f'[{si}:v]'}trim=start={ra:.4f}:end={rb:.4f},setpts=PTS-{ra:.4f}/TB,fps={fps}:start_time=0,"
                     f"tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={pc['n']},{fit}[v{j}]")
        labels.append(f"[v{j}]")
        if has_audio:
            a_parts.append(f"[{si}:a]atrim=start={ra:.4f}:end={rb:.4f},asetpts=PTS-STARTPTS,{afit},{exact_audio(pc)}[a{j}]")
            a_labels.append(f"[a{j}]")
    n = len(pieces)
    parts.append(f"{''.join(labels)}concat=n={n}:v=1:a=0[vc0]")
    if has_audio:
        a_parts.append(f"{''.join(a_labels)}concat=n={n}:v=0:a=1[ac]")
    else:
        inputs += ["-f", "lavfi", "-t", f"{final_total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        parts.append(f"[{n_in}:a]anull[ac]")
        n_in += 1

    speed_v = f",setpts=PTS/{speed}" if speed != 1.0 else ""
    parts.append(f"[vc0]null{speed_v},fps={fps}[vs]")
    last = "vs"
    zoom_spans = []  # primeros planos de la cara: (inicio, fin, escala) en segundos del video final
    for z in zooms or []:
        at = map_time(float(z["at"]), timeline)
        if at is not None and not splan.demo:
            ts = at / speed
            zoom_spans.append((ts, min(final_total, ts + float(z.get("seconds", 2.5))), float(z.get("scale", 1.18))))
    zoom_spans.sort()
    zoom_spans = [z for i, z in enumerate(zoom_spans) if i == 0 or z[0] >= zoom_spans[i - 1][1]]  # sin solaparse
    if zoom_spans:
        parts.append(f"[{last}]{zoom_filter(zoom_expression(zoom_spans), W, H, crop.face_x, crop.face_y)}[vzoom]")
        last = "vzoom"
    for k, (spec, w_start, w_end) in enumerate(image_wins):  # imágenes subidas, antes de los textos
        inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{w_end - w_start + 0.5:.3f}", "-i", str(spec["path"])]
        chain, px, py = _image_filter(n_in, f"img{k}", spec, w_start, w_end, W, H, fps, int(ov_cfg.get("zone_y", 300)))
        n_in += 1
        parts.append(chain)
        parts.append(f"[{last}][img{k}]overlay={px}:{py}:eof_action=pass:enable='between(t,{w_start:.3f},{w_end:.3f})'[vi{k}]")
        last = f"vi{k}"
    if layer_path is not None:
        inputs += ["-framerate", str(fps), "-start_number", "0", "-i", str(layer_path)]
        parts.append(f"[{last}][{n_in}:v]overlay=format=auto:eof_action=pass[vfull]")
        n_in += 1
    else:
        parts.append(f"[{last}]" + (f"ass={ass_path.as_posix()}" if cfg["captions"].get("enabled", True) else "null") + "[vfull]")
    # borrador: mismo montaje, exportado en tamaño reducido
    pw = int(out_cfg.get("draft_width") or W)
    parts.append(f"[vfull]scale={pw}:{round(H * pw / W / 2) * 2}[vout]" if pw != W else "[vfull]null[vout]")

    # 6. Voz: limpieza + ritmo + nivelación; volumen exacto con loudnorm en dos pasadas
    loudness: dict = {}
    if has_audio:
        acfg, measured = cfg, None
        if cfg.get("audio", {}).get("enabled", True):
            def measure(c: dict) -> dict | None:
                graph = ";".join(a_parts + [f"[ac]{audio_enhance.voice_chain(c, speed, None, final_limit=False)}[m]"])
                proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *src_inputs, "-filter_complex", graph,
                                       "-map", "[m]", "-f", "null", "-"], capture_output=True, text=True, timeout=1800)
                return audio_enhance.parse_loudnorm_json(proc.stderr)

            denoise = "rnnoise" if audio_enhance.rnnoise_model_path(cfg) else "fft"
            measured = measure(cfg)
            if measured is None or float(measured["input_i"]) < -55:
                # la limpieza dejó el audio vacío (solo ruido/música/silencio): se repite sin reducción de ruido
                plain = copy.deepcopy(cfg)
                plain["audio"]["denoise"] = {}
                again = measure(plain)
                if again is not None:
                    acfg, measured, denoise = plain, again, "ninguna (la limpieza borraba la señal)"
            loudness = {"measured_input_lufs": float(measured["input_i"]) if measured else None,
                        "target_lufs": out_cfg.get("loudness_target_lufs", -14), "denoise": denoise}
        # La voz se procesa aparte y se une al final: sus filtros miran varios segundos adelante y, en un solo paso,
        # FFmpeg acumulaba mientras tanto los cuadros de la capa de gráficos (2,2 GB; así, 0,8 GB).
        voice = workdir / f"{name}_voz.wav"
        graph = ";".join(a_parts + [f"[ac]{audio_enhance.voice_chain(acfg, speed, measured)}[voice]"])
        media.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *src_inputs, "-filter_complex", graph,
                   "-map", "[voice]", "-c:a", "pcm_s16le", str(voice)], timeout=1800)
        inputs += ["-i", str(voice)]
        parts.append(f"[{n_in}:a]anull[voice]")
        n_in += 1
    else:
        parts.append("[ac]anull[voice]")
    music = _music_track(cfg.get("music", {}))
    if music:
        idx = n_in
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        vol = float(cfg["music"].get("volume", 0.08))
        parts.append(f"[{idx}:a]volume={vol},aresample={out_cfg['audio_rate']}[bg]")
        parts.append("[voice][bg]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        parts.append("[voice]anull[aout]")

    output = workdir / f"{name}.mp4"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
        "-c:v", out_cfg.get("video_codec", "libx264"), "-preset", out_cfg.get("preset", "medium"),
        "-crf", str(out_cfg.get("crf", 20)),
        *(["-maxrate", str(out_cfg["maxrate"]), "-bufsize", str(out_cfg.get("bufsize", out_cfg["maxrate"]))]
          if out_cfg.get("maxrate") else []), "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", out_cfg.get("audio_codec", "aac"), "-b:a", out_cfg.get("audio_bitrate", "160k"), "-ac", "2",
        "-t", f"{final_total:.3f}", "-movflags", "+faststart", "-map_metadata", "-1", str(output),
    ]
    media.run(cmd, timeout=3600)

    if layer_path is not None:
        shutil.rmtree(layer_path.parent, ignore_errors=True)  # cuadros que ya no se usan

    thumb = workdir / f"{name}.jpg"
    media.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, final_total / 2):.2f}", "-i", str(output),
               "-frames:v", "1", "-q:v", "3", str(thumb)], timeout=120)
    # ffmpeg corre como proceso hijo: el costo de CPU se aproxima por tiempo de reloj
    cpu = max(time.process_time() - t0, time.time() - wall0)
    covered = total if voice_only else sum(b - a for a, b in spans) + open_len
    return RenderResult(output, thumb, final_total, covered - total, crop, cpu, speed=speed, wpm=round(wpm, 1),
                        loudness=loudness, overlays_drawn=drawn, stabilization=stab.report() if stab else {})
