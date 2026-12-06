# Costos

Todos los valores son **estimaciones** para 5 grabaciones diarias de 5 min (≈150 al mes, 750 min). Confírmalos con
la pestaña **Costos** del panel tras la primera semana y con las facturas reales.

| Componente | Estimación mensual | Notas |
|---|---|---|
| Render – API (Starter) | ~USD 7 | Siempre encendida |
| Render – trabajador (2 GB RAM) | ~USD 25 | faster-whisper `small` + FFmpeg. ~1–3 min de CPU por grabación (medir) |
| Claude API (Opus 5.5, esfuerzo medium) | ~USD 10–15 | ≈6 k tokens de entrada + 2–4 k de salida por grabación. Sonnet 5.5 cuesta la mitad. **USD 0** si editas desde el chat de Claude Code (usa tu plan, ver EDITAR_DESDE_EL_CHAT.md) |
| Cloudflare R2 | ~USD 0–2 | Originales ≈300–600 MB c/u retenidos 30 días; 10 GB gratis; sin costo de salida |
| Supabase | USD 0 → 25 | Free sirve para empezar; Pro para respaldos diarios |
| **Total** | **≈ USD 45–75** | Sin GPU. La suscripción de Codex/Claude Code **no** cubre estos costos |

## Cómo se registra
- `cost_events` por etapa: transcripción y render (segundos de CPU × tarifa), tokens de Claude (× precio del modelo),
  almacenamiento (GB × días × tarifa R2).
- Tarifas en `config/costs.yaml`. Actualízalas si cambian los precios.

## Formas de bajar costos
- `preset: veryfast` en `config/video.yaml` (menos CPU, archivos algo más grandes).
- Grabar ya en vertical (evita recortes y mejora la calidad).
- Comprimir los originales en el teléfono (1080p en vez de 4K).
- Usar `claude-sonnet-5-5` si la calidad editorial se mantiene.
