---
name: editar-video
description: Edita una grabación que el usuario sube al chat (o comparte por enlace) y entrega clips verticales listos para TikTok e Instagram con sus textos. Úsala cuando el usuario adjunte un video, pida "corta/edita este video", o escriba /editar-video. El agente de esta conversación hace de equipo editorial (sin API de Claude).
---

# Editar un video desde el chat

Tú (el agente de esta conversación) eres el **equipo editorial**: decides qué fragmentos publicar y escribes los
textos. El programa hace el resto (transcripción local, cortes, silencios, encuadre 9:16, subtítulos, audio, control
de calidad). No uses la API de Claude ni pidas `ANTHROPIC_API_KEY`.

## 1. Ubicar el video
- Si el usuario adjuntó el archivo, busca su ruta en el mensaje; si no aparece, búscalo:
  `find / -xdev \( -iname '*.mp4' -o -iname '*.mov' -o -iname '*.m4v' \) -mmin -120 -size +1M 2>/dev/null | grep -v '/proc/'`
- Si mandó un enlace (Drive, Dropbox), descárgalo en `trabajo/<nombre>/original.<ext>` (para Google Drive sirve
  `pip install gdown && gdown --fuzzy <enlace> -O ...`). Si el enlace pide iniciar sesión, pide uno público.
- Usa un nombre corto sin espacios para `<nombre>` (p. ej. la fecha: `2026-12-06a`).
- Los videos nunca se suben a GitHub (`*.mp4`, `trabajo/` y `salida/` están en `.gitignore`).

## 2. Preparar el entorno (una vez por sesión, ~1–2 min)
```bash
cd "$(git rev-parse --show-toplevel)"
pip install -q -r requirements-worker.txt
export PYTHONPATH=backend TRANSCRIPTION_PROVIDER=faster_whisper
alembic upgrade head          # base local SQLite de la sesión
```
Si el computador es lento o el video dura más de 10 min, `export WHISPER_MODEL=base` (más rápido, algo menos preciso).

## 3. Transcribir
```bash
python -m app.cli transcribe trabajo/<nombre>/original.mp4 --out trabajo/<nombre>
```
Genera `transcripcion.json` y `para_el_agente.md`. Avísale al usuario cuánto tardó.

## 4. Decidir (tu trabajo)
- Lee **completo** `trabajo/<nombre>/para_el_agente.md`: contiene las instrucciones del director ejecutivo, los
  especialistas, el manual de voz, el manual de edición, el formato y la transcripción numerada.
- Elige director y hasta 3 clips como **rangos de segmentos** `[first_segment, last_segment]` (inclusivos).
  Suma las duraciones con los tiempos de cada segmento: 30–60 s ideal, nunca más de 60, mínimo 12. Sin solapes.
- Cada clip debe entenderse solo: que empiece con el gancho y termine con la idea cerrada.
- Escribe `trabajo/<nombre>/plan.json` con el formato del ejemplo (solo JSON válido). Si nada vale la pena,
  `editorial_decision: "discard"` y `clips: []`, y explícale al usuario por qué.

## 5. Cortar, editar y exportar
```bash
python -m app.cli process trabajo/<nombre>/original.mp4 \
  --transcript trabajo/<nombre>/transcripcion.json --plan trabajo/<nombre>/plan.json --export salida/<nombre>
```
- Si dice `Plan inválido`, corrige el JSON y repite.
- Revisa en la salida que cada clip tenga `qc_passed: true`. Si uno falló, lee `qc_report` y dilo con claridad.
- Para verificar el resultado tú mismo, saca un par de cuadros:
  `ffmpeg -v error -ss 5 -i salida/<nombre>/clip-1.mp4 -frames:v 1 /tmp/cuadro.jpg` y míralo.

## 6. Entregar
- Envía al usuario `salida/<nombre>/clip-N.mp4` y `salida/<nombre>/textos.md` (con la herramienta de enviar archivos
  si existe; si no, indica las rutas).
- Resume en pocas líneas: de qué trata, por qué elegiste cada clip (gancho y duración) y los títulos.
- Si el usuario pidió medir consumo: informa `stage_seconds` del reporte y dile que el consumo de tokens de esta
  conversación lo ve en la página de uso de su plan (no hay costo de API en este modo).
- **Nunca publiques nada.** Publicar lo hace el usuario desde la app (modo asistido).

## Si el usuario pide cambios
Edita `plan.json` (otro rango, otro título) y repite el paso 5 con otra carpeta `--export`. No hace falta volver a
transcribir.
