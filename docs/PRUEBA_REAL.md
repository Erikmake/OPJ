# Prueba real: cuánto gasta un video de 5 minutos

Objetivo: procesar **una grabación real** con transcripción local y decisiones de Claude, y ver los tokens, el
costo y el tiempo de cada etapa.

## Requisitos
- `ANTHROPIC_API_KEY` disponible como **variable de entorno** (clave de console.anthropic.com; no es la suscripción).
  En Claude Code en la nube: menú del entorno → *Edit* → *Environment variables*. Una sesión nueva la toma.
- El video en el repositorio de trabajo o en una carpeta accesible (no lo subas a GitHub: `*.mp4` está ignorado).

## Comandos
```bash
pip install -r requirements-worker.txt          # faster-whisper + OpenCV (descarga el modelo la primera vez)
cp .env.example .env
export PYTHONPATH=backend TRANSCRIPTION_PROVIDER=faster_whisper EDITORIAL_PROVIDER=claude
alembic upgrade head
python -m app.cli process /ruta/a/mi_video.mp4
```

La salida muestra, por grabación:
- `llm_tokens`: tokens de entrada y salida de Claude (el único costo por tokens del pipeline).
- `estimated_cost_usd`: costo estimado total (tokens + CPU + almacenamiento, con tarifas de `config/costs.yaml`).
- `stage_seconds`: segundos de transcripción, decisión editorial, render y control de calidad.
- `clips`: fragmentos generados, duración, gancho y si pasaron el control de calidad. Los videos quedan en `.storage/clips/`.

## Qué esperar (estimación previa a la prueba)
| Concepto | Estimación por grabación de 5 min |
|---|---|
| Entrada a Claude | ~3.000–4.500 tokens (instrucciones ≈1.700–2.000 + transcripción ≈1.300–1.800 + formato) |
| Salida de Claude | ~1.500–5.000 tokens (JSON + razonamiento interno, esfuerzo `medium`) |
| Costo Claude Opus 5.5 | ≈ USD 0,05–0,12 |
| Transcripción local (CPU) | 1–5 min según el computador |
| Render por clip | 0,5–2 min de CPU |

Los tokens que gasta la conversación con el agente que corre la prueba **no** son parte del costo del sistema:
el costo de producción es solo lo que reporta `llm_tokens`.
