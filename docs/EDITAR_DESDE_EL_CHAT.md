# Editar videos desde el chat de Claude Code (sin API)

Subes el video al chat y el agente de Claude Code hace de **equipo editorial**: lee las instrucciones de los
directores, elige los fragmentos y escribe los textos. El programa transcribe, corta y edita. Se usa tu **plan de
Claude**, no hay clave de API ni costo por token.

## Cómo pedirlo
1. Abre un chat de Claude Code en este repositorio.
2. Adjunta el video (o pega un enlace público de Google Drive / Dropbox si el archivo es muy grande para el chat).
3. Escribe: **«/editar-video»** o simplemente «edita este video».

El agente sigue `.claude/skills/editar-video/SKILL.md` y te entrega `clip-1.mp4`, `clip-2.mp4`… y `textos.md`
(títulos, descripciones y hashtags para TikTok e Instagram). Publicas tú desde la app (modo asistido).
Si quieres otro corte u otro título, pídelo en el mismo chat: no se vuelve a transcribir.

## Qué hace la edición (un solo video, listo para publicar)
1. **Une los mejores tramos** de la grabación, en el orden original, en un único video de ≤ 60 s.
2. **Gancho de ~2 s** (una afirmación fuerte sacada de cualquier parte de la grabación, dicha y escrita en pantalla),
   que se corta y da paso al video «como si nada», más **gráficos animados** (cifras, barras, listas, etiquetas)
   sincronizados con lo que se dice. Los escribe el agente en `plan.json` (`hook_clip`, `hook_overlay`, `overlays`); el manual
   está en `instructions/manual_ganchos_y_graficos.md`. El programa rechaza un gancho que empiece con conectores
   («ya que», «entonces»), saludos o dudas, y permite recortar palabra por palabra para dejarlo limpio.
3. **Audios grabados aparte (opcional):** puedes subir audios sueltos con tu voz (el gancho, frases para tramos sin cara) y
   imágenes. Se transcriben solos, se limpian con la misma cadena de voz y el plan los coloca (`audios`) con una tarjeta o imagen
   a pantalla completa: mientras suenan no sale tu cara, así no hay labios desincronizados. El agente puede escribirte antes
   un **libreto** (`libreto.md`) con las frases exactas que debes grabar. Se usan con `--material trabajo/<nombre>/materiales`.
   **Voz clonada (opcional):** si una frase salió mal, puedo decirla con tu voz clonada (Qwen3-TTS, gratis y sin enviar tu voz a otro
   servicio) a partir de unos segundos del mismo video. Tú apruebas el texto y escuchas el audio antes; suena con una tarjeta o imagen. Al
   publicar hay que activar la etiqueta de contenido generado con IA. Solo en el chat: no cabe en el trabajador de la nube.
4. **Imágenes sueltas y animaciones:** si subes imágenes (con o sin audios), el plan las usa como `image`: a pantalla
   completa (tapan la cara y sigue tu audio) o en un marco arriba, con zoom o paneo suave y pie de foto. Además el programa
   anima cifras que suben (`counter`), compara dos valores (`compare`), barras, listas y etiquetas. Todo es opcional.
5. **Voz limpia:** filtro de viento, reducción de ruido (RNNoise con respaldo FFT), ecualización de claridad,
   nivelación adaptativa y volumen exacto de −14 LUFS en dos pasadas, aunque se grabe muy bajo.
6. **Ritmo parejo:** mide las palabras por minuto reales y acelera hasta ~185 (tope 1,25×); si habla rápido no toca nada.
7. Recorta silencios, encuadra 9:16, subtitula con palabra resaltada y revisa la calidad.

Los parámetros (objetivo de palabras por minuto, tope de velocidad, limpieza, colores del gancho) están en
`config/video.yaml`, secciones `audio`, `speed` y `overlays`.

## Preparación automática
`scripts/setup_editor.sh` deja la máquina lista (FFmpeg, dependencias, modelo de ruido en `models/`, Whisper,
migraciones) y `python -m app.cli doctor` lo verifica. En las sesiones de la nube lo ejecuta solo el hook
`.claude/hooks/session-start.sh` (solo cuando `CLAUDE_CODE_REMOTE=true`); la primera vez tarda ~30 s y luego ~6 s.
Para que quede en la imagen del entorno, también puedes pegar `bash scripts/setup_editor.sh --quiet` como script de
preparación del entorno en la configuración de Claude Code.

## Estilo visual: Remotion (gráficos y subtítulos animados)
Subtítulos palabra por palabra, gancho con la cifra marcada y gráficos (cifra, conteo, barras, lista, etiqueta,
comparación, proceso, línea de tiempo, porcentaje, ícono, mapa de Chile, tarjetas) los dibuja **Remotion** (`remotion/`, React + Chromium) como cuadros PNG transparentes
que FFmpeg pega sobre el video. Tipografía Montserrat. `config/video.yaml → style.engine`: `remotion` (por defecto) o
`ass` (el sencillo de siempre, sin Node). Si Remotion no está instalado o falla, se usa `ass` solo. Costo: ~4 s de
render por cada segundo de video (un video de 45 s ≈ 3 min). Licencia de Remotion: revisar https://www.remotion.dev/license
antes de uso comercial. Vista previa de todos los gráficos: `cd remotion && node render.mjs props.json carpeta_cuadros`.

## Estilos de video (los elige el director)
No hay un estilo fijo: en el plan, `style` lo decide el agente según lo que se dice y el material que hay (manual de ganchos y
gráficos, sección 4). Todos los estilos están listos; se usa el que el contenido pide.

| `style` | Qué es | Necesita |
|---|---|---|
| `hablado` (por defecto) | Cara completa, subtítulos grandes en mayúsculas, gráficos arriba. | Nada extra. |
| `dinamico` | Cara completa, subtítulos limpios (minúsculas, 1–2 palabras, marcador amarillo y nombres en cursiva), **primeros planos** (`zooms`) y gráficos seguidos. | Remotion para los subtítulos limpios (con ASS cae a los de siempre). |
| `demo` | Escenario arriba (capturas, mapas, gráficos) y la cara en un marco redondeado abajo, fondo liso, subtítulos limpios entre ambos. | Remotion e imágenes reales (capturas con `capture` o subidas). |

Animaciones a pantalla completa (`"full": true`, máx. 4) y durante un audio aparte (`card.scenes`): manual de ganchos y gráficos,
sección 3c. Con `ass` o `--borrador` se ven como gráficos simples.

Otras piezas: `at_word` (el gráfico entra en la palabra exacta), `callout` (recuadro amarillo que resalta una zona de la captura, solo
`demo`), `cta` (cierre «tutorial / enlace en mi perfil»), `emphasis` y `names` (palabras con marcador y nombres propios en cursiva).

**Capturas de páginas públicas:** `python -m app.cli capture <url> --out trabajo/<nombre>/materiales/x.png [--selector css] [--full]`
(Playwright + Chromium, ya instalados en la nube; en otro computador `npm i -g playwright`). Solo páginas públicas, sin iniciar sesión
ni contraseñas. El contenedor solo llega a los sitios que permite la red del entorno: si un sitio no abre (`SIN_ACCESO`), hay que
agregarlo a los hosts permitidos del entorno o mandar la captura. El agente mira cada captura antes de usarla y cita la fuente.

## Qué pasa por dentro
```bash
bash scripts/setup_editor.sh
export PYTHONPATH=backend TRANSCRIPTION_PROVIDER=faster_whisper
python -m app.cli transcribe video.mp4 --out trabajo/video          # transcripción local + encargo para el agente
#   → el agente lee trabajo/video/para_el_agente.md y escribe trabajo/video/plan.json
python -m app.cli process video.mp4 --transcript trabajo/video/transcripcion.json \
    --plan trabajo/video/plan.json --export salida/video            # cortes, edición, QC y exportación
```
`plan.json` tiene el mismo formato que la respuesta de la API (proveedor `agente`), así que las dos vías producen
clips idénticos y se pueden comparar.

## Prueba hecha (voz sintética, 2,3 min, computador de la sesión)
| Etapa | Tiempo |
|---|---|
| Instalar dependencias (primera vez de la sesión) | ~1 min |
| Transcripción `small` en CPU (incluye descargar el modelo) | 28 s |
| Decisión editorial (agente) | lo que tarde el chat en leer ~9,6 mil caracteres y escribir el plan |
| Render + control de calidad de 3 clips (53 s, 37 s, 35 s) | 47 s |

Para 5 minutos, espera ~1 min de transcripción y ~1–2 min de render (el render ahora hace una pasada extra de audio, de pocos segundos). Con voz real la transcripción es mejor que
con voz sintética.

## Consumo
- **Costo de API:** cero (`llm_tokens` sale vacío en el reporte).
- **Uso del plan:** el agente lee el encargo (~3–4 mil tokens), los comandos y sus salidas, y escribe el plan. Es
  bastante más que una llamada directa a la API porque es una conversación con herramientas. Para medirlo, mira la
  página de uso de tu plan antes y después de editar un video.

## Límites de este modo
- **No es automático:** alguien tiene que abrir el chat y subir el video. El trabajador en Render no puede usar
  tu plan (la regla de no usar credenciales de Claude Code como API de producción sigue vigente).
- **Datos de la sesión:** la base y los archivos de este modo quedan en el computador temporal del chat. Descarga
  los clips que te entregue. Para que aparezcan en el panel y en el aprendizaje, configura `DATABASE_URL`
  (Supabase) y R2 como variables del entorno de Claude Code.
- **Tamaño de archivo:** si el chat no acepta el video, usa un enlace o grábalo a 1080p en vez de 4K.

## Alternativa: API de Claude (automático, pagado por uso)
Para que el trabajador procese solo, sin abrir el chat: `EDITORIAL_PROVIDER=claude` y `ANTHROPIC_API_KEY`
(console.anthropic.com). Estimación por grabación de 5 min con Opus 5.5: ~3–4,5 mil tokens de entrada,
~1,5–5 mil de salida, ≈ USD 0,05–0,12. El comando `process` sin `--plan` informa `llm_tokens` y el costo.
