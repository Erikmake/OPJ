import React from 'react';
import {continueRender, delayRender, staticFile} from 'remotion';

export const YELLOW = '#FFD60A';
export const INK = '#0B0B12';
export const FONT = 'Montserrat, Inter, DejaVu Sans, sans-serif';
export const SERIF = "'Playfair Display', Georgia, 'DejaVu Serif', serif";

export const strokeText = (px: number): React.CSSProperties => ({
  WebkitTextStroke: `${px}px ${INK}`,
  paintOrder: 'stroke fill',
  textShadow: '0 6px 0 rgba(0,0,0,.35), 0 10px 28px rgba(0,0,0,.45)',
});

export const panelStyle: React.CSSProperties = {
  position: 'relative',
  borderRadius: 48,
  background: 'linear-gradient(135deg, rgba(16,20,38,.94), rgba(10,12,24,.92))',
  border: '2px solid rgba(255,255,255,.14)',
  boxShadow: '0 30px 70px rgba(0,0,0,.55), 0 0 0 6px rgba(255,214,10,.10)',
};

export const AccentBar: React.FC = () => (
  <div style={{position: 'absolute', left: 0, top: 36, bottom: 36, width: 16, borderRadius: 8, background: YELLOW}} />
);

/** Carga la tipografía antes de dibujar el primer cuadro. */
export const useFonts = () => {
  const [handle] = React.useState(() => delayRender('fuentes'));
  React.useEffect(() => {
    Promise.all([
      ...[600, 800, 900].map((w) =>
        new FontFace('Montserrat', `url(${staticFile(`fonts/montserrat-latin-${w}-normal.woff2`)})`, {weight: String(w)})
          .load()
          .then((f) => document.fonts.add(f)),
      ),
      new FontFace('Playfair Display', `url(${staticFile('fonts/playfair-display-latin-600-italic.woff2')})`, {weight: '600', style: 'italic'})
        .load()
        .then((f) => document.fonts.add(f)),
    ]).then(() => continueRender(handle));
  }, [handle]);
};

/** Tamaño de letra que cabe: elige el mayor de `sizes` cuyo texto entra en `lines` líneas de `maxW` px. */
export const fitSize = (text: string, maxW: number, sizes: number[], lines = 1, charW = 0.62): number => {
  for (const s of sizes) {
    if (text.length * s * charW <= maxW * lines) return s;
  }
  return sizes[sizes.length - 1];
};

export const fmtNumber = (v: number, decimals: number): string =>
  v.toLocaleString('es-CL', {minimumFractionDigits: decimals, maximumFractionDigits: decimals, useGrouping: true});

const normWord = (s: string) => s.toLowerCase().replace(/[.,;:¿?¡!]/g, '');

/** Posiciones de `words` que forman la secuencia exacta `highlight` (así «100 %» no marca otro «%» suelto). */
export const highlightIdx = (words: string[], highlight?: string): Set<number> => {
  const target = (highlight || '').split(/\s+/).filter(Boolean).map(normWord);
  const out = new Set<number>();
  if (!target.length) return out;
  for (let i = 0; i + target.length <= words.length; i++) {
    if (target.every((t, k) => normWord(words[i + k]) === t)) {
      target.forEach((_, k) => out.add(i + k));
      break;
    }
  }
  return out;
};

export const normWordKey = normWord;
