// Uso: node render.mjs props.json salida.webm
// Dibuja la capa de gráficos y subtítulos como video VP9 con transparencia (≈1 MB por cada 8 s).
import {bundle} from '@remotion/bundler';
import {renderMedia, selectComposition} from '@remotion/renderer';
import fs from 'fs';
import os from 'os';
import path from 'path';
import {fileURLToPath} from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const [, , propsFile, out] = process.argv;
if (!propsFile || !out) {
  console.error('uso: node render.mjs props.json salida.webm');
  process.exit(2);
}
const inputProps = JSON.parse(fs.readFileSync(propsFile, 'utf8'));
// Chromium: el que se indique, el de Playwright (nube) o el que Remotion descargue por su cuenta.
const candidates = [process.env.CHROME, '/opt/pw-browsers/chromium'].filter(Boolean);
const browserExecutable = candidates.find((p) => fs.existsSync(p)) ?? null;
const opts = {browserExecutable, ...(browserExecutable ? {chromeMode: 'chrome-for-testing'} : {})};

const serveUrl = await bundle({entryPoint: path.join(here, 'src/index.ts'), publicDir: path.join(here, 'public')});
const composition = await selectComposition({serveUrl, id: 'Overlay', inputProps, ...opts});
await renderMedia({
  composition, serveUrl, inputProps, outputLocation: out, ...opts,
  codec: 'vp9', pixelFormat: 'yuva420p', imageFormat: 'png',
  concurrency: Math.max(1, Math.min(os.cpus().length, 6)), logLevel: 'error',
});
console.log(out);
