import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import {YELLOW} from './theme';
import {FPS} from './types';

/** Un gráfico a pantalla completa ocupa el centro, sin panel; en la franja va dentro de su tarjeta. */
export const FullCtx = React.createContext(false);

const WIPE = 9; // cuadros que tarda la transición

const TONES = ["#1d2342 0%, #0d1022 55%, #080914", "#3a1d4d 0%, #1a0f28 55%, #0c0813", "#0f3d47 0%, #0a1e27 55%, #060e13"];

/** Fondo opaco que tapa la cara. Entra y sale con un barrido diagonal de borde amarillo. */
export const Backdrop: React.FC<{start: number; end: number; total: number; tone?: number}> = ({start, end, total, tone = 0}) => {
  const f = useCurrentFrame();
  const a = Math.round(start * FPS);
  const b = Math.round(end * FPS);
  if (f < a || f >= b) return null;
  const ease = (k: number) => 1 - Math.pow(1 - k, 3);
  const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
  const kIn = a <= 0 ? 1 : ease(interpolate(f, [a - 1, a + WIPE], [0, 1], clamp));
  const kOut = end >= total - 0.05 ? 0 : ease(interpolate(f, [b - WIPE, b], [0, 1], clamp));
  const edge = (k: number) => -30 + 160 * k; // % del ancho, con margen para la inclinación
  const left = edge(kOut);
  const right = edge(kIn);
  const poly = (l: number, r: number) => `polygon(${l + 14}% 0, ${r + 14}% 0, ${r - 14}% 100%, ${l - 14}% 100%)`;
  const drift = (f - a) * 0.6;
  return (
    <>
      <AbsoluteFill style={{background: YELLOW, clipPath: poly(left - (kOut > 0 ? 5 : 40), right + 5)}} />
      <AbsoluteFill style={{clipPath: poly(kOut > 0 ? left : -60, right), opacity: 0.996, // un cuadro 100 % opaco saldría como PNG sin alfa
        background: `radial-gradient(ellipse at 50% 38%, ${TONES[tone % TONES.length]} 100%)`}}>
        <AbsoluteFill style={{opacity: 0.16, backgroundImage: 'radial-gradient(rgba(255,255,255,.55) 2px, transparent 2.5px)', backgroundSize: '54px 54px',
          backgroundPosition: `${drift}px ${drift}px`}} />
      </AbsoluteFill>
    </>
  );
};
