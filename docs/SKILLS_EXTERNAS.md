# Skills y plugins externos revisados

Se revisaron skills públicos de ganchos y guiones para videos cortos. **No se instaló ninguno**: se leyó su contenido (solo
markdown) y se llevaron a nuestros manuales las ideas que calzan con la regla de gancho de autoridad. Los números de
popularidad vienen de páginas externas y no están verificados.

| Origen | Licencia | Qué se tomó | Qué NO se tomó |
|---|---|---|---|
| `vyralcontent/content-skills` · `viral-short-form` | MIT | Varios candidatos de gancho de tipos distintos, lista de revisión (se dice en ~2 s, parte con el resultado, es concreta), texto de gancho en pantalla de 3–5 palabras, zonas seguras, cambio visual cada pocos segundos | Ganchos que ocultan la idea (choca con la regla «afirmación completa»); la promoción de una herramienta de pago que trae el skill |
| `coreyhaines31/marketingskills` · `social` | MIT | Reglas de redacción para no sonar a IA (sin «No es X, es Y», sin cebo de interacción, sin raya larga) en títulos y descripciones; subtítulos de 2 líneas con palabra clave resaltada | Calendarios, frecuencia de publicación y rutinas de comunidad (fuera de alcance) |
| `mohitagw15856/pm-claude-skills` · `hook-writer`, `short-form-script` | MIT | Una sola idea por video, ganchos de tipos distintos, cierre con una sola invitación, mini-guion con gancho · giro · cierre | Estructuras de 30–45 s con 80–120 palabras (nuestros videos son más largos y el ritmo lo fija el programa) |

Dónde quedó: `instructions/manual_ganchos_y_graficos.md` (secciones 1b y 3b), `instructions/manual_de_voz.md`,
`instructions/director_ejecutivo.md`.

Pendiente de comprobar con datos propios (no hay evidencia en este repositorio): que «guardar» o «comentar una palabra»
rinda más que «link en bio», y las cifras de aumento de retención que citan esos skills.

## Creative Architect y Motion Architect (revisión de diciembre de 2026)
Plugins públicos de Claude Code (`Hainrixz/creative-architect`, `Hainrixz/motion-architect`, ambos MIT). **No se instaló ninguno**:
solo se leyeron sus páginas públicas (README, `install.sh`, `plugin.json`, `package.json`, `SKILL.md` de Motion y el agente de Creative). No se
leyeron los skills de proveedores de Creative ni los scripts `engine/` de Motion. Popularidad y precios no verificados.

| Origen | Qué se tomó | Qué NO se tomó y por qué |
|---|---|---|
| Motion Architect | Storyboard aprobado por la persona antes de renderizar (paso 4 de `editar-video`, solo `demo`) | El estudio Remotion (duplica `remotion/`) y `install.sh` (instala con brew, registra un marketplace y crea enlaces fuera del repo) |
| Creative Architect | Foco, tono y exclusiones por imagen (`manual_ganchos_y_graficos.md`, sección 4e) | Generación con Higgsfield/Magnific/OpenAI: de pago, sube caras y voces a terceros y sus salvaguardas son solo texto del prompt; además cambia la premisa (grabaciones reales) |

Zonas seguras, `counter`, `compare` y `cta` ya existían en nuestros manuales; no se copió nada de eso.
Si algún día se prueba alguno, será en un entorno desechable, sin credenciales y con red restringida.

## Voz y animación (revisión de diciembre de 2026)
Se leyeron los README oficiales. No se instaló ningún skill.

| Origen | Decisión |
|---|---|
| `QwenLM/Qwen3-TTS` (Apache 2.0) | **Se integró** el modelo como comando `voz`: local, en español, clona con unos segundos de audio |
| `elevenlabs/skills` | No: de pago y la voz se sube a un tercero. Alternativa si la calidad local no alcanza |
| `resemble-ai/chatterbox` (MIT) | No: sin mantenimiento desde agosto de 2026 |
| `remotion-dev/skills` (oficial) | Se leyó como guía (tiempos, mapas, transiciones). Las animaciones se escribieron aquí, en `remotion/src/Graphics.tsx` y `Scene.tsx` |
| `heygen-com/hyperframes` (Apache 2.0) | No: haría lo mismo que Remotion. Se tomaron criterios de ritmo: entradas rápidas, salidas más cortas, elementos escalonados |
| Lucide (ISC) y Natural Earth (dominio público) | **Se integraron** 30 íconos y el contorno de Chile como datos (`remotion/src/LICENCIAS.md`), sin dependencias nuevas |
| Generadores de video con IA de pago | No: costo por clip, la cara se sube a terceros y muestran escenas que no ocurrieron |
