# Arquitectura

```
 Teléfono / PC ──(panel web)──► API FastAPI (Render) ──► PostgreSQL (Supabase)
       │                            │   ▲                    ▲
       │  PUT directo con URL       │   │ cola de trabajos   │
       └──── firmada ───────► Cloudflare R2 ◄──── Trabajador (Render) ──► Claude API (decisiones editoriales)
                                    (videos)         FFmpeg + faster-whisper   TikTok / Instagram (Fase 5)
```

## Decisiones (y diferencias con la especificación original)

| Tema | Decisión | Motivo |
|---|---|---|
| Cola de trabajos | Tabla `jobs` en PostgreSQL con `FOR UPDATE SKIP LOCKED` en vez de Redis | Un servicio menos que pagar y mantener; sobra para decenas de videos diarios. Se puede migrar a Redis si el volumen lo exige. |
| Panel | HTML + JS servido por FastAPI (`/`) en vez de Next.js | Sin segundo despliegue ni compilación. Next.js puede venir después si el panel crece. |
| Scripts | Un solo CLI (`python -m app.cli …`) en vez de 7 scripts sueltos | Evita duplicar lógica: el CLI llama a los mismos servicios que la API. |
| Selección de fragmentos | El modelo elige **rangos de segmentos** de la transcripción, no tiempos libres | Garantiza que no se inventen frases y que los cortes caigan entre frases. |
| Encuadre | Mediana de la posición del rostro → recorte estático, acercado hasta 1,3× si la cara se ve chica | Estable (sin saltos). El seguimiento dinámico puede añadirse después. |
| Proveedor de IA | Interfaz intercambiable: `heuristic` (gratis, sin IA), `claude` (API) y `agente` (plan escrito por Claude Code en el chat) | El trabajador automático usa la API; desde el chat se usa el plan del usuario de forma interactiva, sin sacar credenciales. |

## Flujo de una grabación
1. `POST /api/uploads/presign` → URL firmada; el navegador sube directo a R2 (el video no pasa por la API).
2. `POST /api/uploads/complete` → registra y encola `process_recording`.
3. El trabajador (`services/pipeline.py`): sondeo FFprobe → transcripción → directores → validación de cortes →
   render (silencios, 9:16, subtítulos, loudnorm) → control de calidad → `pending_review`.
4. Panel: el usuario edita textos y aprueba cuentas/horario → `publishing_jobs` (clave de idempotencia por clip y cuenta).
5. A la hora programada: en cuentas **asistidas** el video pasa a `ready`, se avisa por Telegram y la persona publica
   desde la app oficial y confirma; en cuentas **API** el trabajador publica solo. Luego se miden 24 h / 72 h / 7 d
   (por API o anotadas a mano).
6. Una vez al día: limpieza de archivos vencidos y análisis de aprendizaje.

## Estados
- Grabación: `awaiting_upload → uploaded → processing → processed | failed | no_content`
- Clip: `rendering → pending_review | qc_failed | render_failed → approved | rejected → published`
- Publicación por API: `waiting → in_progress → submitted → published | failed | cancelled`
- Publicación asistida: `waiting → ready` (aviso enviado) `→ published` (la persona confirma) o vuelve a `waiting` si se pospone

## Pendiente conocido
- Zoom discreto en momentos de énfasis (parámetro listo, filtro no implementado).
- Integraciones por API TikTok/Instagram y conexión OAuth desde el panel (Fase 5b).
- Costo por cuenta en el panel de costos (los eventos ya admiten `account_id`).
