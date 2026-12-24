import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import icons from './icons.json';

/** Ícono de línea (Lucide) que se dibuja solo a partir del cuadro `delay`. */
export const Icon: React.FC<{name?: string; size: number; color: string; delay?: number; stroke?: number}> = ({name, size, color, delay = 0, stroke = 2}) => {
  const f = useCurrentFrame();
  const shapes = (icons as unknown as Record<string, [string, Record<string, string>][]>)[name || ''];
  if (!shapes) return null;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round">
      {shapes.map(([tag, attrs], i) => {
        const k = interpolate(f, [delay + i * 2, delay + i * 2 + 14], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        if (k <= 0) return null; // con punta redonda, un trazo vacío dejaría un punto
        return React.createElement(tag, {key: i, ...attrs, pathLength: 1, strokeDasharray: k < 1 ? `${k} 1` : undefined});
      })}
    </svg>
  );
};
