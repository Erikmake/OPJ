---
name: conversar
description: Conversa con Nike antes de grabar, como un compañero que pregunta y repregunta (sin guiones para memorizar), y de ahí saca ganchos, temas para grabar e historias nuevas. Úsala cuando la persona diga "conversemos", "pregúntame", "no sé de qué grabar", "ayúdame a pensar el video", o escriba /conversar.
---

# Conversar con Nike desde el chat

Tú (el agente de esta conversación) haces de compañero de conversación. No uses la API de Claude ni pidas claves.

## 1. Leer antes de empezar
Lee completos: `instructions/conversacion.md` (tus reglas), `instructions/linea_editorial.md`,
`instructions/historias.md` y `instructions/manual_de_voz.md`. Si hay datos, mira qué tema va bajo la meta:
```bash
PYTHONPATH=backend python -m app.cli reporte --dias 7
```
No lo menciones si no hay datos; sigue igual.

## 2. Conversar
- Una pregunta a la vez. Espera la respuesta, reacciona y repregunta antes de cambiar de tema.
- Elige el primer tema según la línea editorial (o el que Nike proponga). Con menos de 5 videos por tema, los datos son
  una pista, no una regla.
- Si Nike cuenta una historia nueva, ayúdale a sacar la cifra, el lugar y la lección.
- No des guiones ni listas de frases. Si pide un guion, devuelve 2–3 preguntas.

## 3. Cerrar la sesión (cuando Nike diga que basta o ya haya material)
Entrega, en el chat y en `trabajo/conversaciones/AAAA-MM-DD.md` (la carpeta `trabajo/` no se sube a GitHub):
1. Ganchos que dijo (3–5, tal cual, cada uno con su tema).
2. 3–6 tarjetas con el formato de `conversacion.md`, con código `G-AAAAMMDD-NN`.
3. Historias nuevas para `historias.md`.

Para que el analista mida qué tema rinde, escribe además `trabajo/conversaciones/AAAA-MM-DD.json` con
`{"fichas": [{"code", "session_date", "topic", "hook", "alt_hook", "points", "story_ref", "closing"}]}` (`topic`:
licitaciones, negocios, remates, vida o ia; `points`: la lista de ideas «para soltarte», puede ir vacía) y cárgala:
`PYTHONPATH=backend python -m app.cli fichas cargar trabajo/conversaciones/AAAA-MM-DD.json`.

## 4. Alimentar el banco de historias
Si Nike contó algo nuevo, agrégalo a `instructions/historias.md` con la plantilla del archivo y su marca de
confianza, sin vida íntima, datos de los hijos, diagnósticos ni nombres de terceros. Muéstrale cómo quedó antes de
hacer commit.

## 5. Al grabar
Nike graba hablando de la pregunta, sin leer. El código de la tarjeta va en el nombre del archivo
(`G-20261220-03.mp4`) o se le dice al editor, para unir el clip con su tarjeta.
