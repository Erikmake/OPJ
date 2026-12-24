# Manual de ganchos y recursos visuales

Todo video lleva **gancho** (audio + pantalla, los primeros ~2 segundos) y **gráficos** que refuercen lo que se dice.
Los directores los escriben en el plan; el programa los dibuja, los anima y los sincroniza con la voz.

## 1. Qué es un gancho
Un gancho es una **afirmación completa que se entiende sin contexto**, dicha con seguridad. Existe para que la gente
se quede pegada los primeros 2 segundos; no tiene que ser el comienzo real de la explicación.

Estructura que funciona: **lugar o sujeto + verbo en presente + cifra o consecuencia**.
- Bien: «En Chile se rematan mil propiedades al mes.» · «El 100 % de rentabilidad existe, y es legal.» ·
  «Nadie te cuenta esto de los remates.» · «¿Sabías que una pyme pierde plata vendiendo más?»
- Mal: «Ya que en Chile se están rematando…» (conector: la frase queda a medias) · «Entonces hay todo un mundo…» ·
  «Hola, mira, me tomé la molestia de…» · «Creo que como que más o menos…».

**Con qué palabras SÍ empieza:** un lugar o sujeto («En Chile…», «Cada mes…»), una cifra («250 millones…»),
un verbo de mando («Mira esto…», «Olvida…»), una pregunta directa («¿Sabías que…?») o una negación fuerte
(«Nadie te cuenta…», «No compres sin…»).
**Con cuáles NO:** conectores (ya que, entonces, y, pero, porque, o sea, así que, además, también), saludos y relleno
(hola, buenos días, bueno, eh, a ver), dudas (creo que, quizás, tal vez) y referencias a algo anterior («eso», «lo que te decía»).
El programa rechaza el plan si el gancho hablado empieza con una de estas palabras.

## 1b. Cómo elegir el mejor gancho (candidatos + lista de revisión)
Un gancho elegido sin comparar suele ser una apuesta. Antes de fijar `hook_clip`, **separa 3–5 frases candidatas** de toda la
grabación (todas dichas por la persona, nunca inventadas), de **tipos distintos**, y quédate con la que mejor cumpla la lista.
No escribas el análisis largo: deja en `reasoning` solo la elegida y por qué le ganó a las otras.

Tipos de gancho que calzan con la regla de «afirmación completa y segura»:
- **Cifra o resultado primero:** «Mil propiedades se rematan al mes en Chile.» (lo concreto va al inicio)
- **Consecuencia o costo:** «Cada mes se pierde plata por no revisar esto.»
- **Contra la creencia común:** «Rematar no es solo para abogados.»
- **Error con cifra:** «Perdí 5 millones por no mirar el estado de la propiedad.» (solo si lo dijo la persona)
- **Pregunta directa y concreta:** «¿Sabías que una pyme pierde plata vendiendo más?»
No sirven aquí los ganchos que **ocultan** la idea («te voy a contar algo…», «no vas a creer lo que pasó»): dejan la frase a medias
y la regla es que se entienda sola.

Lista de revisión (si falla una de las tres primeras, descarta la frase):
1. **Se dice en ~2 s** (lee la frase en voz alta: si se traba o pasa de ~12 palabras, recórtala con `drop_start_words`/`drop_end_words`).
2. **Parte con el resultado, la cifra o el riesgo**, no con contexto ni preámbulo.
3. **Es concreta:** tiene un sustantivo específico, una cifra o algo en juego. «Hay muchas oportunidades» no sirve.
4. Deja una pregunta que el cuerpo del video responde (por qué, cómo, cuánto).
5. **Se entiende sin sonido:** el `hook_overlay` escrito basta para saber de qué trata el video.
6. **El video cumple lo que el gancho promete** (nada de gancho que el cuerpo no paga).
7. No suena a exageración ni promete dinero fácil.
8. Es distinta de las otras candidatas (otro tipo), no una versión reescrita de la misma.

## 2. El gancho hablado (`hook_clip`, obligatorio)
El gancho es **un fragmento aparte, de ~2 s (entre 1 y 4), que se pone ANTES del video**. Se corta ahí, y después el
video **parte desde el principio de la idea, como si nada**. Más adelante en el video aparece de nuevo esa misma
idea, ahora explicada: eso es normal y es lo que mantiene a la gente viendo.

- Sale de **cualquier parte de la grabación**, no tiene por qué ser del tramo con el que empieza el cuerpo.
  Busca la frase más fuerte de todo lo que se dijo: la cifra más grande, la afirmación más llamativa, la pregunta.
- `hook_clip: {"segment": N, "drop_start_words": a, "drop_end_words": b}`. Con `drop_start_words` quitas las palabras
  del inicio del segmento («Ya que» = 2) y con `drop_end_words` las del final, para quedarte justo con la
  afirmación limpia. Cuenta las palabras tal como aparecen en la transcripción numerada.
- Reglas: la frase debe estar completa (empieza con una afirmación y termina donde cierra la idea), durar 1–4 s,
  y **no puede ser el mismo inicio del cuerpo** (se repetiría pegada). Es una frase **dicha por la persona**: no inventes ni
  cambies palabras.
- El cuerpo del video (`ranges`) parte donde la idea empieza de verdad, en el orden original. Puede empezar con un saludo corto
  o con «Mira…» porque el gancho ya hizo el trabajo, pero nunca con un conector («Ya que…», «Entonces…», «Y…»).
- Si no hay una frase suelta que sirva, el cuerpo mismo debe partir con la afirmación fuerte (recórtale lo que sobre con
  `drop_start_words` en el primer tramo `[a, b, quitar_inicio, quitar_final]`) y no usas `hook_clip`. En ese caso el inicio del cuerpo
  es el gancho y se aplican las reglas estrictas de arriba (ni saludos).
- Escribe en `hook` la frase literal del gancho hablado.

## 2b. El gancho en pantalla (`hook_overlay`, obligatorio)
- Aparece desde el primer cuadro y dura lo que dura el gancho hablado (~2 s). Una tarjeta con texto grande.
- `text`: máximo ~7 palabras. **Debe decir lo mismo que el gancho hablado**: la misma afirmación, leída y escrita.
  Mejor: «1.000 propiedades se rematan cada mes», «El error que más cuesta a una pyme», «¿Por qué casi nadie gana en remates?».
- `highlight`: la cifra o palabra clave del texto (se pinta de color). `kicker`: el tema en 2–3 palabras (opcional).
- Nunca inventes: la cifra o la idea debe estar en lo que la persona dijo dentro de los tramos elegidos.
- Redacta el texto como afirmación (sujeto + verbo + cifra), nunca con conectores («Ya que…», «Entonces…»).

## 2d. Audios grabados aparte (`audios`)
La persona puede subir audios sueltos (con su propia voz) para el gancho o para tramos donde su cara no sale.
- **Gancho en audio:** `{"file": "gancho.m4a", "at_segment": null, "card": {"image": "mapa.jpg"}}`. Abre el video: se oye el audio
  mientras se ve la imagen (o un fondo oscuro) con el texto del `hook_overlay` a pantalla completa. Reemplaza a `hook_clip`.
  Mismas reglas de inicio: afirmación completa, nunca con conectores, saludos ni dudas; dura entre 1 y 6 s (ideal 2–3 s).
- **Audio en el cuerpo:** `{"file": "parte1.m4a", "at_segment": N, "card": {"kicker": "…", "text": "…", "image": "…"}}` suena justo
  antes del tramo de `ranges` que empieza en el segmento N. Úsalo para una cifra corregida, una frase que no se grabó con cámara o
  cuando conviene mostrar un mapa, una lista o un gráfico en vez de la cara.
- **Regla de oro:** si el audio no es el original del video, **la cara no sale**: siempre hay `card.text` y/o `card.image`.
- **Doblaje (su cara con su voz clonada):** si la persona pide su mismo video con la voz clonada, es esto y no un video narrado. Se generan con `voz`
  las mismas frases que dijo en cámara (sin muletillas) y se unen con `doblar`; después se edita `doblado.mp4` como una grabación normal.
- **Video narrado (`"voice_only": true`):** no sale la cara; solo suenan los audios, uno que abre y uno por cada tramo de `ranges` (`at_segment` =
  inicio del tramo del que sale esa frase), con `card.scenes`. Sin `hook_clip`, `overlays` ni `zooms`. Solo si la persona lo pide: con su cara
  conecta más. Las frases dicen lo mismo que ella dijo, sin muletillas.
- Solo hechos y cifras que la persona confirmó. Si le escribes el libreto, cada frase debe ser algo que ella diría y respaldaría.

## 2c. Continuidad: del gancho al cuerpo
- Tras el gancho, el video **no lo menciona ni se disculpa**: sigue con la idea desde el principio, en orden original.
- El primer gráfico (`overlay`) espera un instante después de la tarjeta del gancho; no los pongas pegados (≥ 2,5 s).
- Entre el gancho y el cuerpo debe haber **un cambio visual claro** (la tarjeta desaparece y aparece el primer gráfico o un `label`
  que sitúa el tema: «Remates judiciales · Chile»).
- El cierre del video responde al gancho: si el gancho prometió una cifra, la cifra se explica antes de terminar.

## 3. Gráficos (`overlays`)
Se muestran en la franja superior, sin tapar la cara ni los subtítulos. Máximo uno cada ~5 s y no antes de 2,5 s.
`at_segment` es el segmento en cuyo inicio aparece (debe estar dentro de los tramos elegidos).

| `type` | Para qué | Campos |
|---|---|---|
| `stat` | Una cifra clave dicha en voz alta | `value` (corta: «$250 millones», «6 a 14 meses»), `label` (qué es la cifra), `seconds` ≈ 3 |
| `bars` | Comparar 2–4 valores dichos por la persona | `title`, `bars: [{label, value, display}]`, `seconds` ≈ 4 |
| `list` | Pasos o ideas enumeradas (aparecen uno a uno) | `title`, `items` (máx. 4, frases cortas), `seconds` ≈ 5 |
| `label` | Marcar de qué se habla (p. ej. «Forma 1: …») | `text` (máx. ~8 palabras), `seconds` ≈ 2,5 |
| `counter` | Una cifra que **sube animada** desde 0 (más llamativa que `stat`) | `value` numérico («1.000», «250», «2,5»), `prefix` («$»), `suffix` («millones», «%»), `label`, `seconds` ≈ 3,5 |
| `compare` | Dos valores frente a frente (antes/después, con/sin) | `title`, `left` y `right` con `value` y `label`, `seconds` ≈ 4 |
| `image` | Una **imagen del material** (foto, mapa, captura de pantalla) con movimiento suave | `file` (nombre exacto), `mode`, `motion`, `text` (pie de foto), `callout` (solo `demo`), `seconds` ≈ 3 |
| `flow` | **Proceso**: pasos unidos por flechas que se dibujan | `title`, `items` (2–4 pasos de hasta 32 letras), `icons` (uno por paso, opcional) |
| `timeline` | **Línea de tiempo**: la barra avanza de hito en hito | `title`, `points: [{value: "2013", label: "mi primera propiedad"}]` (2–4) |
| `ring` | **Porcentaje** en un anillo que se llena | `value` (0–100, solo número), `label` |
| `icon` | Un **ícono que se dibuja** con una frase corta | `icon` (nombre de la lista del encargo), `text` |
| `map` | **Mapa de Chile** que se dibuja, con ciudades si se nombraron | `full: true`, `places` (nombradas; vacío = todo el país), `value`, `label` |
| `cta` | Cierre: tarjeta «tutorial / enlace» con etiqueta de marcador | `title`, `text` («enlace en mi perfil»), `file` (miniatura, opcional), `meta` (p. ej. «14:22», solo si la persona lo dijo), `seconds` ≈ 4 |

Reglas:
- Solo cifras y datos que la persona **dijo**. No inventes porcentajes, montos ni comparaciones.
- Si una cifra es opinión o experiencia propia, dilo en el `label` («según mi experiencia», «estimación del autor»).
- Si la transcripción de una cifra es dudosa (palabras mal reconocidas), no la muestres en pantalla.
- Un video de 40–60 s suele llevar 3–6 elementos visuales. Sin cifras ni listas, usa `label` para marcar los cambios de idea.
- Cifras largas se acortan («$250 millones», no «doscientos cincuenta millones de pesos»).

### Imágenes subidas (`image`)
Si la persona subió imágenes (aparecen en «Materiales subidos»), úsalas donde refuercen lo que dice: un mapa cuando habla de un
lugar, una foto del bien, una captura del dato. No siempre habrá imágenes ni audios: úsalas solo si existen.
- `mode: "fullscreen"`: la imagen **tapa todo el cuadro** (la cara no se ve) y **sigue sonando el audio original**. Úsalo para
  imágenes que necesitan verse grandes, o para esconder un corte. Dura 2–4 s.
- `mode: "card"`: la imagen va en un marco arriba y **la cara se sigue viendo**. Úsalo para apoyos pequeños.
- `motion`: `zoom_in` (por defecto), `zoom_out`, `pan` (recorre de izquierda a derecha) o `none`. Alterna para que no se repitan.
- `text`: pie de foto corto (opcional). No pongas una imagen encima del gancho: el programa la retrasa si choca.
- Nunca uses imágenes que no estén en la lista. Si hace falta una que no hay, pídesela a la persona en vez de inventarla.

### Animaciones que crea el programa (sin subir nada)
`counter` y `bars` animan la cifra o la barra; `compare` aparece en dos tiempos con «VS»; `list` muestra los puntos uno a uno;
`stat` y `label` entran con zoom. Alterna tipos para dar variedad: un video de ~50 s suele llevar 3–6 apoyos distintos.

## 3c. Cuándo usar cada animación (decisión del director)
El encargo trae «Oportunidades de animación»: pistas sacadas de lo que se dijo, segmento por segmento. Decide así:

1. **¿Se entiende igual sin verlo?** Entonces no lleva animación (o solo un `label`).
2. **¿Qué está diciendo?** Busca la fila que calza:

| Lo que dice la persona | Animación | Cuándo NO |
|---|---|---|
| Una cifra que impresiona («mil viviendas al mes») | `counter`; `stat` si trae texto («6 a 14 meses») | Cifra mal transcrita o dudosa |
| Un porcentaje solo | `ring` | Más de 100 % o un rango: usa `stat` |
| Dos cifras u opciones frente a frente | `compare`; `bars` con 3–4 valores | Si no están en la misma unidad |
| «Primero…, después…, al final…» | `flow` | Ideas sueltas que no van en orden: `list` |
| «Hay cuatro formas de…» | `list`; luego un `icon` o `label` al llegar a cada una | Más de 4 puntos |
| Años, plazos, antes y ahora | `timeline` | Una sola fecha: `stat` |
| Chile, regiones, ciudades, «en el mapa» | `map` | Lugar que no nombró. El mapa no muestra propiedades reales: para eso va una captura |
| Una idea sin cifra que abre un tema | `icon` | Si el ícono no dice nada nuevo: `label` |
| Muestra una página, un documento o un bien | `image` / estilo `demo` | Sin material real no se simula |

3. **¿Franja o pantalla completa?** Por defecto va en la franja y se ve la cara. `"full": true` tapa la cara con una transición: resérvalo
   para la idea que más cuesta explicar o el dato central. Máximo 4 por video, de 2,5 a 5 s, y nunca en el gancho ni cuando la
   persona cuenta algo personal o emotivo (ahí manda su cara).
4. **Que coincida con la voz:** usa `at_word` para que entre con la palabra clave; mejor un instante antes que después.
   Una `list` de 4 puntos es alta: si la cara está en primer plano, le tapa la frente; ponla con `full` o di la cantidad con un `stat`.
5. **Variedad:** no repitas la misma animación dos veces seguidas ni juntes dos pantallas completas sin cara entre medio.

**Audios aparte con animación (`card.scenes`):** mientras suena un audio (grabado o voz clonada) se pueden suceder animaciones a
pantalla completa en vez de un texto quieto. `at_word` es la palabra del audio en que entra cada una; la primera parte con el audio:
`"card": {"scenes": [{"type": "map", "at_word": 0, "value": "1.000", "label": "viviendas al mes"}, {"type": "icon", "at_word": 9, "icon": "computador", "text": "Hoy, por Zoom"}]}`
Cada escena necesita al menos ~2 s de voz. No se usa en el audio que abre el video (ahí va el gancho).

## 3b. Retención: que el video no se «apague» a la mitad
- **Un cambio visual cada ~4–6 s**: un gráfico, una etiqueta, una imagen o un cambio de tipo de gráfico. Si pasan más de ~8 s
  seguidos solo con la cara y los subtítulos, agrega un apoyo (siempre que haya algo dicho que lo justifique).
- **El video debe subir, no estancarse:** ordena los tramos para que cada idea agregue algo nuevo (una cifra, un ejemplo, una
  consecuencia). A mitad del video conviene un tramo con giro («pero», «ojo con esto», un dato que cambia la lectura).
  Sin cambiar el orden original: elige qué tramos entran, no los reordenes.
- **Cierre del bucle:** termina en la idea que responde al gancho (lo que prometió). Si calza, que la última frase retome el
  tema del gancho. El cierre es **una sola invitación** (guardar, comentar o seguir), no tres.
- **Zonas seguras:** arriba (~10 %) y abajo (~20 %) y el costado derecho los usa la interfaz de TikTok/Instagram; el programa
  ya deja subtítulos y gráficos fuera de esas zonas. Los textos del gancho son de 3–7 palabras.
- Un video, una idea: si aparece una segunda idea distinta, queda para otro video.

## 4. Estilos de video (los elige el director)
No todos los videos se ven igual. Antes de escribir los gráficos, **elige el estilo** con `style` (por defecto `hablado`). No uses un
estilo por costumbre: elige el que el contenido pide. Si dudas, `hablado`.

| `style` | Se ve así | Elígelo cuando |
|---|---|---|
| `hablado` | La cara a pantalla completa, subtítulos grandes en mayúsculas, gráficos en la franja de arriba. | La persona habla a cámara con una opinión o experiencia y no hay nada que mostrar. |
| `dinamico` | Igual de cara completa, pero subtítulos limpios (minúsculas, 1–2 palabras, la palabra clave con marcador), **primeros planos** de la cara y gráficos más seguidos. | Hay muchas ideas o cifras y no hay material para mostrar; el video necesita ritmo. |
| `demo` | **Escenario arriba** (capturas, mapas, documentos, gráficos) y **la cara en un marco abajo**, subtítulos limpios entre ambos. | Lo que se dice se puede **mostrar**: una herramienta, un sitio, una plataforma, un plano, un mapa, un documento, un resultado. |

Cómo decidir: (1) ¿lo que dice se puede mostrar y tengo, o puedo conseguir, imágenes reales? → `demo`. (2) Si no, ¿hay ≥ 5 ideas o
cifras, o habla muy rápido? → `dinamico`. (3) Si no → `hablado`. Anota en `reasoning` el estilo y por qué. Si no consigues el
material que `demo` necesita, usa `dinamico`: **nunca rellenes el escenario con imágenes inventadas o que no vengan de la fuente real**.

### 4a. Estilo `demo`: el escenario
- **Cada concepto, su imagen:** la imagen cambia cada ~2–4 s, atada a la palabra que se dice (`at_word`: la palabra del segmento en que
  entra, contando desde 0 como aparecen en la transcripción; sin `at_word` entra al inicio del segmento). El escenario no debería quedar
  vacío más de ~1 s: encadena `image`, `stat`, `counter`, `list`, `compare`, `label`.
- **Resalta lo importante:** en una `image` con una captura, `callout: [x, y, ancho, alto]` (valores entre 0 y 1, medidos sobre la imagen)
  dibuja un recuadro amarillo y acerca la imagen a esa zona. Para ubicarlo, **mira la imagen** (ábrela con la herramienta de lectura)
  antes de escribir el plan. Un recuadro por imagen, sobre el dato que se está nombrando.
- **Material real, nada inventado:** solo imágenes de la carpeta de materiales: capturas que sacaste con `capture`, o archivos que subió la
  persona. Cada captura va con su fuente en `text` («Fuente: sitio X») cuando es de un tercero. No muestres datos personales de
  terceros (nombres, RUT, direcciones de personas); si la captura los trae, elige otra o recorta con `--selector`.
- **Título:** el `hook_overlay` se dibuja arriba del escenario; el `kicker` nombra la herramienta o el tema.
- No uses `zooms`: la cara va en un marco fijo.

### 4b. Cómo conseguir las capturas (lo haces tú, antes de escribir el plan)
```bash
python -m app.cli capture https://sitio.publico/pagina --out trabajo/<nombre>/materiales/pagina.png \
  [--selector "css"] [--full] [--scroll 600] [--width 1280 --height 900] [--wait 1500] [--dark]
```
- Solo páginas **públicas**: sin iniciar sesión, sin contraseñas ni cookies de la persona. Si la página pide entrar, no se captura.
- Si responde `SIN_ACCESO`, el entorno no deja llegar a ese sitio: no insistas ni busques rodeos; dile a la persona qué sitio hace falta
  permitir (o pídele la captura) y mientras tanto usa `dinamico`. Si es una plataforma de la propia persona, pide la dirección pública.
- Después de capturar, **mira cada imagen** (¿se ve lo que quieres mostrar?, ¿hay datos personales?). Usa `--selector` para acotar.
- Ponles nombres claros (`mapa.png`, `tabla-puertas.png`) y pasa la carpeta con `--material` en `transcribe` y en `process`.

### 4c. Primeros planos y subtítulos (`dinamico`)
- `zooms`: `[{"at_segment": N, "at_word": k, "seconds": 2–3, "scale": 1.15–1.25}]`. Acercan la cara para marcar una frase fuerte: una
  cada ~4–6 s, al comienzo de una frase con una afirmación o cifra, alternando con planos normales. Máximo 8, sin solaparse.
- `emphasis`: 1–3 palabras clave que se pintan con marcador amarillo en los subtítulos («gratis», «tutorial»). `names`: nombres propios
  y de marcas en cursiva serif («Claude», «AutoCAD»). Solo palabras que se dicen en el video.
- `captions`: déjalo vacío (cada estilo trae el suyo). Usa `"karaoke"` o `"clean"` solo si quieres forzar el otro formato.

### 4d. Cierre (`cta`)
Si el video lleva una invitación (ver tutorial, enlace, perfil), ciérralo con un `cta` en los últimos ~4 s: `title` («Tutorial completo»),
`text` («enlace en mi perfil») y, si hay, `file` con una miniatura. **Una sola invitación** y alineada con lo que el video entregó. No
inventes duración ni enlaces.

### 4e. Dirección de arte: qué se muestra y qué se deja fuera
Antes de escribir el plan en `demo` (y en `dinamico` si llevas varias `image`), decide **tres cosas** y déjalas en `reasoning` en una línea cada una:
- **Foco:** qué debe mirar quien ve el video en cada momento (un dato, una zona de la captura, una cifra). Una imagen, un foco; si hay dos, el
  `callout` marca el que se está nombrando.
- **Tono:** que gráficos, capturas y textos suenen igual que el tema (sobrio para inversiones y empresas, cercano para estilo de vida). El estilo
  visual lo fija el programa (`theme`): no pidas colores, fuentes ni efectos que no estén en esta lista.
- **Exclusiones:** lo que **no** debe verse: datos personales de terceros, marcas o logos que la persona no nombró, menús o avisos que distraen, cifras
  que no dijo. Si una captura trae algo excluido, acótala con `--selector` o elige otra.
Cada imagen se justifica con una palabra que se dice (`at_word`); lo que no apoya lo dicho, sobra. Si tras **dos intentos** una captura no muestra lo
que hace falta, no insistas: cambia de enfoque (otra página pública, `dinamico`) y anótalo en `reasoning`.

## 5. Lo que NO decides tú (lo hace el programa)
Limpieza de ruido y viento, volumen (−14 LUFS), velocidad (se acelera hasta ~185 palabras por minuto, máx. 1,25×),
recorte de silencios, encuadre vertical y subtítulos. Cuenta con que el video final dura el material elegido
dividido por la velocidad: con 70 s de material salen unos 55 s.
