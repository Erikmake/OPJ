---
name: animar
description: Decide y agrega animaciones (proceso con flechas, línea de tiempo, mapa de Chile, porcentaje, íconos, cifras, pantallas completas) a un video de la persona. Úsala cuando pida "ponle animaciones", "anima esto", "que se vea más dinámico", o escriba /animar.
---

# Animar un video

1. Si el video todavía no está editado, sigue `.claude/skills/editar-video/SKILL.md`: las animaciones se eligen ahí mismo. Si ya hay
   un `trabajo/<nombre>/plan.json`, trabaja sobre él.
2. Lee la sección 3c de `instructions/manual_ganchos_y_graficos.md` (qué se dice → qué animación → cuándo no) y las «Oportunidades de
   animación» de `trabajo/<nombre>/para_el_agente.md`.
3. Edita `overlays` (y `audios[].card.scenes` si hay audios aparte). Solo cifras, fechas y lugares que la persona dijo. Anota en `reasoning`
   por qué va cada pantalla completa.
4. Renderiza con `process` (paso 5 de `editar-video`). `--borrador` sirve para revisar cortes, no animaciones: las muestra simples.
5. Mira cuadros del resultado a la mitad de cada animación: que se lea, no tape la cara cuando ella importa y coincida con la voz.
6. Entrega el video y di en una línea por animación qué muestra y por qué está ahí. Nada se publica sin aprobación.

Para inventar un tipo nuevo de animación hay que programarlo (`backend/app/services/animations.py` + `remotion/src/Graphics.tsx`): confírmalo antes.
