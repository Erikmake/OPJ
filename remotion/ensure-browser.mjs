// Descarga el navegador ligero que usa Remotion (se ejecuta al construir la imagen del trabajador).
// Remotion lo guarda según la carpeta de trabajo: hay que ejecutarlo desde remotion/, igual que render.mjs.
import {ensureBrowser} from '@remotion/renderer';
await ensureBrowser({chromeMode: 'headless-shell', logLevel: 'error'});
