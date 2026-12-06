# Manual de ganchos y recursos visuales

Todo video lleva **gancho en pantalla durante los primeros 2 segundos** y **gráficos** que refuercen lo que se dice.
Los directores los escriben en el plan; el programa los dibuja, los anima y los sincroniza con la voz.

## 1. Gancho en pantalla (`hook_overlay`, obligatorio)
- Aparece desde el primer cuadro y dura 2 s. Es lo que decide si se sigue viendo o se pasa de largo.
- `text`: máximo ~7 palabras. Una cifra, una pregunta, un error o una promesa **cierta** de lo que se dice en el clip.
  Mejor: «1.000 propiedades se rematan cada mes», «El error que más cuesta a una pyme», «¿Por qué casi nadie gana en remates?».
- `highlight`: la cifra o palabra clave del texto (se pinta de color). `kicker`: el tema en 2–3 palabras (opcional).
- Nunca inventes: la cifra o la idea del gancho debe estar en lo que la persona dijo dentro de los tramos elegidos.
- El gancho de pantalla puede ser distinto de la frase hablada, pero debe decir lo mismo y no prometer más.

## 2. Gancho hablado
- El primer tramo empieza en la frase más fuerte de la idea (nunca en el saludo ni en muletillas).
- No reordenes frases para inventar un gancho: los tramos siempre van en el orden original.

## 3. Gráficos (`overlays`)
Se muestran en la franja superior, sin tapar la cara ni los subtítulos. Máximo uno cada ~5 s y no antes de 2,5 s.
`at_segment` es el segmento en cuyo inicio aparece (debe estar dentro de los tramos elegidos).

| `type` | Para qué | Campos |
|---|---|---|
| `stat` | Una cifra clave dicha en voz alta | `value` (corta: «$250 millones», «6 a 14 meses»), `label` (qué es la cifra), `seconds` ≈ 3 |
| `bars` | Comparar 2–4 valores dichos por la persona | `title`, `bars: [{label, value, display}]`, `seconds` ≈ 4 |
| `list` | Pasos o ideas enumeradas (aparecen uno a uno) | `title`, `items` (máx. 4, frases cortas), `seconds` ≈ 5 |
| `label` | Marcar de qué se habla (p. ej. «Forma 1: …») | `text` (máx. ~8 palabras), `seconds` ≈ 2,5 |

Reglas:
- Solo cifras y datos que la persona **dijo**. No inventes porcentajes, montos ni comparaciones.
- Si una cifra es opinión o experiencia propia, dilo en el `label` («según mi experiencia», «estimación del autor»).
- Si la transcripción de una cifra es dudosa (palabras mal reconocidas), no la muestres en pantalla.
- Un video de 40–60 s suele llevar 3–6 elementos visuales. Sin cifras ni listas, usa `label` para marcar los cambios de idea.
- Cifras largas se acortan («$250 millones», no «doscientos cincuenta millones de pesos»).

## 4. Lo que NO decides tú (lo hace el programa)
Limpieza de ruido y viento, volumen (−14 LUFS), velocidad (se acelera hasta ~185 palabras por minuto, máx. 1,25×),
recorte de silencios, encuadre vertical y subtítulos. Cuenta con que el video final dura el material elegido
dividido por la velocidad: con 70 s de material salen unos 55 s.
