// Uso: node scripts/capture.mjs <url> <salida.png> [--width 1280] [--height 900] [--scale 2] [--full] [--selector css]
//                                                  [--wait ms] [--scroll px] [--dark]
// Saca una captura de una página PÚBLICA para usarla como material del estilo `demo` (la guarda como PNG).
// Sin iniciar sesión, sin cookies ni contraseñas: si la página las pide, no se puede capturar.
import {createRequire} from 'module';
import path from 'path';
import fs from 'fs';

const require = createRequire(import.meta.url);
let playwright;
try {
  playwright = require('playwright');
} catch {
  console.error('FALTA_PLAYWRIGHT: instala playwright (npm i -g playwright) o usa la nube, donde ya viene');
  process.exit(3);
}

const argv = process.argv.slice(2);
const [url, out] = argv;
const opt = (name, def) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : def;
};
const flag = (name) => argv.includes(`--${name}`);
if (!url || !out) {
  console.error('uso: node scripts/capture.mjs <url> <salida.png> [opciones]');
  process.exit(2);
}
let parsed;
try {
  parsed = new URL(url);
} catch {
  console.error(`URL_INVALIDA: ${url}`);
  process.exit(2);
}
if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) {
  console.error('URL_NO_PERMITIDA: solo http(s) públicas, sin usuario ni contraseña en la dirección');
  process.exit(2);
}

const width = Number(opt('width', 1280));
const height = Number(opt('height', 900));
const scale = Number(opt('scale', 2));
const candidates = [process.env.CHROME, '/opt/pw-browsers/chromium'].filter(Boolean);
const executablePath = candidates.find((p) => fs.existsSync(p));
const browser = await playwright.chromium.launch({headless: true, ...(executablePath ? {executablePath} : {})});
try {
  const ctx = await browser.newContext({viewport: {width, height}, deviceScaleFactor: scale, locale: 'es-CL',
    colorScheme: flag('dark') ? 'dark' : 'light'});
  const page = await ctx.newPage();
  const resp = await page.goto(url, {waitUntil: 'networkidle', timeout: 45000}).catch(async () => {
    // algunas páginas nunca quedan "quietas": con que haya cargado el contenido basta
    return page.goto(url, {waitUntil: 'domcontentloaded', timeout: 45000});
  });
  if (resp && resp.status() >= 400) {
    console.error(`HTTP_${resp.status()}: la página respondió con error`);
    process.exit(4);
  }
  await page.waitForTimeout(Number(opt('wait', 1500)));
  const scroll = Number(opt('scroll', 0));
  if (scroll) await page.evaluate((y) => window.scrollTo(0, y), scroll);
  fs.mkdirSync(path.dirname(path.resolve(out)), {recursive: true});
  const selector = opt('selector', '');
  if (selector) await page.locator(selector).first().screenshot({path: out});
  else await page.screenshot({path: out, fullPage: flag('full')});
  console.log(JSON.stringify({file: out, title: await page.title(), url: page.url()}));
} catch (err) {
  const msg = String(err && err.message ? err.message : err);
  if (/ERR_NAME_NOT_RESOLVED|ERR_CONNECTION|ERR_TUNNEL|ERR_PROXY|ERR_CERT|Timeout/i.test(msg)) {
    console.error(`SIN_ACCESO: no se pudo abrir ${parsed.host} (¿el sitio está permitido en la red del entorno?): ${msg.split('\n')[0]}`);
    process.exit(5);
  }
  console.error(msg.split('\n')[0]);
  process.exit(1);
} finally {
  await browser.close();
}
