// Uso: node render.mjs props.json carpeta_salida
// Dibuja la capa de gráficos y subtítulos como cuadros PNG con transparencia (carpeta/element-*.png). FFmpeg los pega
// directo sobre el video: codificar un video transparente intermedio tardaba más que dibujarlos.
import {bundle} from '@remotion/bundler';
import {ensureBrowser, renderFrames, selectComposition} from '@remotion/renderer';
import fs from 'fs';
import os from 'os';
import path from 'path';
import {fileURLToPath} from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const [, , propsFile, out] = process.argv;
if (!propsFile || !out) {
  console.error('uso: node render.mjs props.json carpeta_salida');
  process.exit(2);
}

// Navegador: primero la versión ligera (headless shell, ~2,5 veces más rápida); si no está, el Chromium que haya.
const pick = () => {
  const env = process.env.CHROME;
  if (env && fs.existsSync(env)) {
    return {browserExecutable: env, chromeMode: path.basename(env).includes('headless') ? 'headless-shell' : 'chrome-for-testing'};
  }
  const pw = '/opt/pw-browsers';
  if (fs.existsSync(pw)) {
    for (const dir of fs.readdirSync(pw).filter((d) => d.startsWith('chromium_headless_shell-')).sort().reverse()) {
      const shell = path.join(pw, dir, 'chrome-headless-shell-linux64', 'chrome-headless-shell');
      if (fs.existsSync(shell)) return {browserExecutable: shell, chromeMode: 'headless-shell'};
    }
    if (fs.existsSync(`${pw}/chromium`)) return {browserExecutable: `${pw}/chromium`, chromeMode: 'chrome-for-testing'};
  }
  return null;
};

const inputProps = JSON.parse(fs.readFileSync(propsFile, 'utf8'));
const opts = pick() ?? {chromeMode: 'headless-shell'};
if (!opts.browserExecutable) await ensureBrowser({chromeMode: 'headless-shell', logLevel: 'error'});

const serveUrl = await bundle({entryPoint: path.join(here, 'src/index.ts'), publicDir: path.join(here, 'public')});
try {
  const composition = await selectComposition({serveUrl, id: 'Overlay', inputProps, ...opts});
  await renderFrames({
    composition, serveUrl, inputProps, outputDir: out, ...opts,
    imageFormat: 'png', concurrency: Math.max(1, Math.min(os.availableParallelism(), 6)), logLevel: 'error',
    onStart: () => undefined, onFrameUpdate: () => undefined,
  });
} finally {
  fs.rmSync(serveUrl, {recursive: true, force: true});
}
console.log(out);
