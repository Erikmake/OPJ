---
name: guionista
description: Prepara las fichas para la próxima sesión de grabación de Nike (gancho, 3 puntos, historia que lo respalda y cierre), con la mezcla de temas de la línea editorial. Úsala cuando la persona pida guiones, temas, ideas o fichas para grabar, escriba /guionista, o cuando cuente una historia nueva para agregarla al banco.
---

# Guionista desde el chat

Tú (el agente de esta conversación) haces de guionista. No uses la API de Claude ni pidas claves.

## 1. Leer antes de escribir
Lee completos, en este orden: `instructions/guionista.md` (tus reglas), `instructions/linea_editorial.md`,
`instructions/historias.md`, `instructions/manual_de_voz.md` y la sección del gancho de
`instructions/manual_ganchos_y_graficos.md`.

Después mira qué está funcionando (si la base de datos tiene datos; si no, sigue sin esto):
```bash
PYTHONPATH=backend python -m app.cli reporte --dias 7     # mezcla real vs meta, consultas y ventas por tema
PYTHONPATH=backend python -m app.cli fichas rendimiento   # qué fichas e historias trajeron vistas y consultas
PYTHONPATH=backend python -m app.cli learn                # patrones del analista (ganchos, duración, horario, tema)
```
Úsalo así: el tema que va **bajo la meta** recibe más fichas en esta tanda; las historias con **consultas** se
vuelven a contar desde otro ángulo; las que no movieron nada en 3 o más videos se dejan descansar. Una muestra chica
(menos de 5 videos) es una pista, no una regla: dilo así cuando lo menciones.

## 2. Preguntar lo mínimo
Si la persona no lo dijo, asume 20 fichas y todas las cuentas. Pregunta solo si falta algo que cambia el resultado
(por ejemplo, que pida un tema que no está en la línea editorial).

## 3. Entregar las fichas
- Escríbelas en `trabajo/guiones/AAAA-MM-DD.md` (la carpeta `trabajo/` no se sube a GitHub) y muéstralas también en el chat.
- Cada ficha lleva un código `G-AAAAMMDD-NN` (fecha de la grabación y número). Escribe además
  `trabajo/guiones/AAAA-MM-DD.json` con la lista `{"fichas": [{"code", "session_date", "topic", "hook", "alt_hook",
  "points", "story_ref", "closing"}]}` (`topic`: licitaciones, negocios, remates, vida o ia; `story_ref`: el título de
  la historia en `historias.md`) y cárgala:
  `PYTHONPATH=backend python -m app.cli fichas cargar trabajo/guiones/AAAA-MM-DD.json`.
  Al editar el video, el plan lleva el código en `card` (o `fichas vincular <clip> <código>`), y así el analista sabe
  qué ficha rindió.
- Si existen archivos anteriores en `trabajo/guiones/`, léelos para no repetir ganchos.
- Revisa cada gancho contra las reglas antes de entregar: ≤12 palabras, afirmación completa, sin conector ni saludo
  al inicio, sin cifra que no esté en `historias.md`.
- Termina con las 3 preguntas para alimentar el banco de historias.

## 4. Alimentar el banco de historias
Cuando la persona cuente una historia nueva (o responda tus preguntas):
1. Ordénala con la plantilla de `instructions/historias.md` y ponle su marca de confianza ([confirmado], [aprox.] o
   [por confirmar]); si dudas, pregúntale.
2. Agrégala en la sección que corresponda. Nada de vida íntima, datos de hijos, salud con diagnósticos o nombres de
   terceros (ver «Qué NO va aquí» en ese archivo).
3. Muéstrale cómo quedó y haz commit del cambio (son instrucciones, no datos de producción: se versionan solas en
   `prompt_versions` la próxima vez que corra el pipeline).
