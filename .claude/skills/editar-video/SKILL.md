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

## 2. Preparar el entorno
En sesiones de la nube un hook de inicio (`.claude/hooks/session-start.sh`) ya lo hace solo. Si no corrió, o estás en
otro computador, ejecútalo tú (es idempotente; si todo está listo tarda ~6 s):
```bash
cd "$(git rev-parse --show-toplevel)"
bash scripts/setup_editor.sh          # FFmpeg, dependencias, modelo de ruido, Whisper, base local y verificación
export PYTHONPATH=backend TRANSCRIPTION_PROVIDER=faster_whisper
```
`python -m app.cli doctor` revisa que todo esté (marca con ✗ lo crítico). Si el computador es lento o el video dura
más de 10 min, `export WHISPER_MODEL=base` (más rápido, algo menos preciso).

## 2b. Audios grabados aparte (opcional)
Si la persona sube **audios sueltos o imágenes** (por ejemplo el gancho o frases para tramos donde no sale su cara) y/o **imágenes**:
cópialos a `trabajo/<nombre>/materiales/` (los archivos subidos al chat están en `/root/.claude/uploads/…`). Se transcriben
solos con el mismo comando de abajo (`--material`) y quedan listados en `para_el_agente.md`. Usa el nombre exacto del archivo.

**Libreto:** si te piden el libreto, escribe `trabajo/<nombre>/libreto.md` con las frases que debe grabar la persona: un
archivo por frase (nombre sugerido: `gancho.m4a`, `parte1.m4a`…), el texto exacto, dónde va (gancho o antes de qué tramo) y qué
se verá (imagen o tarjeta). El gancho: afirmación completa de 1–6 s (ideal ~2–3 s), sin «ya que», «entonces», saludos ni dudas.
Solo cifras y hechos que la persona confirmó; no inventes datos. Pídele grabar en un lugar cerrado, una frase por audio, sin correcciones.

## 2b-bis. Voz clonada de la persona (opcional, solo si la pide o la acepta)
Para rehacer una frase mal dicha o narrar capturas sin volver a grabar. Reglas:
- **Solo la voz de la propia persona**, si confirmó que es suya. Nunca la de terceros, aunque salgan en el video.
- **Muéstrale el texto exacto y espera su aprobación** antes de generar. Solo hechos y cifras que ella dijo o confirmó.
- Frases sueltas (máx. 240 caracteres). El cuerpo del video sigue siendo la grabación real; el gancho, si se puede, también.
- El audio va en `audios` como cualquier otro (paso 4): suena con tarjeta o imagen, nunca sobre la cara. **Si quiere su mismo video con su cara**, usa `doblar`:
  `python -m app.cli doblar <video> --transcript … --material … --frase voz-1.wav:4:4 --frase voz-2.wav:5:6 --out trabajo/<nombre>-doblado`
  (cada frase con los segmentos donde dice eso mismo). Después edita `doblado.mp4` con su `transcripcion.json`.
```bash
bash scripts/setup_voz.sh      # solo la primera vez en la sesión: ~6 GB
python -m app.cli voz "Texto aprobado, con los números en palabras." --video <video> --transcript trabajo/<nombre>/transcripcion.json \
  --muestra 15 16 --out trabajo/<nombre>/materiales/voz-1.wav --autorizado
```
`--muestra`: segmentos seguidos, bien transcritos y con poco ruido, que sumen 5–20 s. El programa transcribe el resultado y reintenta si no
dice lo pedido; `heard` muestra lo que se oye. Envíale el audio para que lo escuche antes de editar. El clip queda con el aviso `voz_ia`:
**recuérdale activar la etiqueta de contenido generado con IA** al publicar.

## 2c. Capturas de pantalla (estilo `demo`)
Si el video habla de algo que se puede **mostrar** (una herramienta, un sitio, una plataforma, un mapa, un documento), el estilo `demo`
pone un escenario con capturas arriba y la cara en un marco abajo. **Las capturas las consigues tú**, no se las pides a la persona
salvo que no puedas:
```bash
python -m app.cli capture <url pública> --out trabajo/<nombre>/materiales/<nombre>.png [--selector "css"] [--full] [--scroll 600]
```
- Solo páginas públicas: sin iniciar sesión, sin contraseñas ni cookies. Si dice `SIN_ACCESO`, el entorno no llega a ese sitio: no busques
  rodeos; dile a la persona qué sitio hay que permitir (o que te mande la captura) y mientras tanto usa otro estilo.
- **Mira cada captura** (herramienta de lectura de imágenes) antes de usarla: ¿se ve lo que quieres?, ¿trae datos personales de terceros?
  Con la imagen a la vista decides el `callout` (recuadro amarillo) de cada una.
- Nada inventado: solo capturas reales o archivos que subió la persona. Cita la fuente en `text` si es de un tercero.
- Haz las capturas **después** de transcribir (sabrás qué mostrar) y **antes** de escribir el plan; pasa la carpeta con `--material`
  en `process` (si la creaste después de `transcribe`, vuelve a ejecutar `transcribe` con `--material` para que quede listada).

## 3. Transcribir
```bash
python -m app.cli transcribe trabajo/<nombre>/original.mp4 --out trabajo/<nombre> \
  [--material trabajo/<nombre>/materiales]
```
Genera `transcripcion.json` y `para_el_agente.md`. Avísale al usuario cuánto tardó.

## 4. Decidir (tu trabajo)
- Lee **completo** `trabajo/<nombre>/para_el_agente.md`: contiene las instrucciones del director ejecutivo, los
  especialistas, el manual de voz, el manual de edición, el formato y la transcripción numerada.
- Por defecto haces **UN solo video** por grabación: eliges los mejores tramos y los **unes en el orden original**
  con `ranges: [[a, b], [c, d], …]` (rangos de segmentos inclusivos, crecientes y sin solaparse). Solo haces varios
  videos si el usuario lo pide (y sube `clips.max_clips_per_recording` en `config/video.yaml`).
- Material: suma los tiempos de los tramos; el programa acelera hasta 1,25×, así que ~70 s de material dan ~55 s de
  video. Nunca más de ~75 s de material, mínimo 12. Cada video debe entenderse solo: gancho, desarrollo y cierre.
- **Gancho (obligatorio):** es una **afirmación completa de ~2 s** («En Chile se rematan mil propiedades al mes»), la
  frase más fuerte de TODA la grabación, que se pone **antes** del video (`hook_clip`: segmento + palabras a quitar al
  inicio/final). Se corta ahí y el video parte desde el principio de la idea como si nada; la frase vuelve a aparecer
  después, explicada. **Nunca empieza** con «ya que», «entonces», «y», «pero», «o sea», saludos, relleno ni dudas:
  recórtalo por palabra (`drop_start_words`). El programa rechaza el plan si lo incumples. Antes de escribir el plan,
  mira la primera palabra de tu gancho y la del cuerpo. Si no hay frase suelta que sirva, el cuerpo abre con la afirmación
  fuerte y no usas `hook_clip`. Tramos con recorte: `[primero, último, quitar_inicio, quitar_final]`.
- **Audios aparte (`audios`):** si hay materiales, un audio con `at_segment: null` abre el video como gancho (reemplaza a
  `hook_clip`; su tarjeta muestra el `hook_overlay` sobre la imagen `card.image` si la hay) y un audio con `at_segment: N`
  suena justo antes del tramo de `ranges` que empieza en el segmento N, con `card.text` y/o `card.image` a pantalla completa.
  Mientras suena un audio aparte **no sale la cara**. Hazlo cuando la cara no aporta (cifras, mapas, listas) o para repetir
  una frase mal dicha. Usa los nombres exactos; si falta un archivo, el programa rechaza el plan.
- **Imágenes subidas:** si la persona subió imágenes (sin audio o con él), úsalas como `overlays` de tipo `image`
  (`file`, `mode`: `fullscreen` tapa la cara y sigue su audio, `card` marco arriba con la cara visible; `motion`; `text`).
  No siempre habrá imágenes ni audios: usa solo lo que exista. Además puedes usar las animaciones del programa: `counter`
  (cifra que sube), `compare` (A contra B), `stat`, `bars`, `list`, `label`, `flow` (proceso), `timeline`, `ring` (porcentaje),
  `icon` y `map` (Chile). Elige con la tabla de la sección 3c del manual y las «Oportunidades de animación» del encargo. Alterna tipos.
- **Estilo (`style`), lo eliges tú según el contenido** (manual de ganchos y gráficos, sección 4): `hablado` (cara completa, el de siempre),
  `dinamico` (cara completa con subtítulos limpios, `zooms` y gráficos más seguidos) o `demo` (escenario con capturas + cara en un marco;
  paso 2c). Si no hay material para `demo`, usa `dinamico`. Anota estilo y motivo en `reasoning`. `at_word` hace que un gráfico entre en
  la palabra exacta que se dice; `cta` cierra con «tutorial / enlace en mi perfil» si el video lleva una invitación.
- **Gancho en pantalla y gráficos son obligatorios** (manual de ganchos y gráficos, dentro de `para_el_agente.md`):
  `hook_overlay` (~7 palabras que dicen lo mismo que el gancho hablado) y 3–6 `overlays` (`stat`, `bars`, `list`, `label`, `counter`, `compare`, `flow`, `timeline`, `ring`, `icon`, `map`, `image`, `cta`)
  con `at_segment` dentro de los tramos (en `demo` uno cada ~2–4 s, atado a la palabra con `at_word`). Solo cifras que la persona dijo; si la transcripción de una cifra es
  dudosa, no la muestres y avísale al usuario.
- **Ficha del guionista:** si lo grabado corresponde a una ficha de `trabajo/guiones/` (mismo gancho o mismo tema),
  pon su código en `"card"` del clip (p. ej. `"card": "G-20261210-07"`). Así el analista sabe qué temas e historias
  traen vistas y consultas. Si no corresponde a ninguna, déjalo vacío; nunca adivines.
- **Subtítulos (`corrections`):** lee la transcripción de los tramos elegidos y corrige lo mal escrito
  (`{"segment": N, "word": k, "count": 2, "text": "…"}`). Escribe lo que se dijo, no una versión mejorada; si dudas de una cifra o
  nombre, pregunta o evita el tramo. Si el error se repite entre videos, agrégalo a `config/glosario.yaml`.
- **Muletillas:** recorta «ya», «y…» al final de los tramos con `[primero, último, quitar_inicio, quitar_final]` (puedes partir un
  tramo en dos para quitarlas del medio).
- **Storyboard (solo estilo `demo`, o gráficos y capturas numerosos):** antes de escribir `plan.json`, escribe
  `trabajo/<nombre>/storyboard.md` con una tabla breve (momento aproximado · frase o segmento · qué se ve · tipo de gráfico o archivo de
  `materiales/` · foco y qué se excluye, según la sección 4e del manual) y **muéstrasela al usuario para que la apruebe o corrija**. No renderices
  hasta que responda. Reglas: solo cifras que dijo, solo material real (nada inventado) y cada imagen atada a una palabra dicha. Si el usuario ya
  pidió «hazlo directo» o el estilo es `hablado`/`dinamico` sin imágenes, sáltalo. El storyboard no se sube a GitHub (`trabajo/` está en `.gitignore`).
- Escribe `trabajo/<nombre>/plan.json` con el formato del ejemplo (solo JSON válido). Si nada vale la pena,
  `editorial_decision: "discard"` y `clips: []`, y explícale al usuario por qué.
- La voz (ruido, viento, volumen −14 LUFS) y el ritmo (~185 palabras/min) los ajusta el programa solo; no los decidas.
- El temblor de la cámara también lo corrige solo, si lo hay (`stabilization` en el reporte: temblor medido, si se aplicó y cuánto acercó).
  Para comparar sin corregir: `stabilization.enabled: false` en `config/video.yaml`, sin subir ese cambio.

## 5. Cortar, editar y exportar
```bash
python -m app.cli process trabajo/<nombre>/original.mp4 \
  --transcript trabajo/<nombre>/transcripcion.json --plan trabajo/<nombre>/plan.json --export salida/<nombre> \
  [--material trabajo/<nombre>/materiales]
```
- Con `--borrador` sale en ~20 s una vista previa chica y con gráficos simples: úsala para revisar cortes, voz y textos antes del final
  (la versión final de ~50 s tarda ~4 min). El borrador no se publica.
- Si dice `Plan inválido`, corrige el JSON y repite.
- Revisa en la salida que el clip tenga `qc_passed: true`. Si falló, lee `qc_report` y dilo con claridad.
- Verifica el resultado tú mismo con cuadros: el gancho debe verse en el segundo 1, y el audio del gancho (`hook_clip` en `textos.md`) debe ser la afirmación limpia; los gráficos, en su momento:
  `ffmpeg -v error -ss 1 -i salida/<nombre>/clip-1.mp4 -frames:v 1 /tmp/cuadro.jpg` y míralo (repite en 6, 17, 31 s).
  No puedes oír el audio: mídelo (`ffmpeg -i clip-1.mp4 -af ebur128 -f null -`, objetivo −14 LUFS) y pide al usuario que
  lo escuche; el reporte indica velocidad aplicada y tipo de limpieza de ruido (`speed`, `audio.denoise`).

## 6. Entregar
- Envía al usuario `salida/<nombre>/clip-1.mp4` y `salida/<nombre>/textos.md` (con la herramienta de enviar archivos
  si existe; si no, indica las rutas).
- Resume en pocas líneas: de qué trata, por qué elegiste cada clip (gancho y duración) y los títulos.
- Si el usuario pidió medir consumo: informa `stage_seconds` del reporte y dile que el consumo de tokens de esta
  conversación lo ve en la página de uso de su plan (no hay costo de API en este modo).
- **Nunca publiques nada.** Publicar lo hace el usuario desde la app (modo asistido).

## Si el usuario pide cambios
Si es un gusto que vale para otros videos («menos zoom»), agrégalo a `instructions/preferencias.md`: así cada video mejora.
Edita `plan.json` (otro rango, otro título) y repite el paso 5 con otra carpeta `--export`. No hace falta volver a
transcribir.
