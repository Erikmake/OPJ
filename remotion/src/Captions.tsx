import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FONT, YELLOW, strokeText} from './theme';
import {Word} from './types';

// Grupos de hasta `per` palabras; se corta en pausas y signos de puntuación.
const chunkWords = (words: Word[], per: number) => {
  const out: Word[][] = [];
  let cur: Word[] = [];
  words.forEach((w, i) => {
    cur.push(w);
    const gap = i + 1 < words.length ? words[i + 1][0] - w[1] : 9;
    if (cur.length >= per || /[.,;:?!]$/.test(w[2]) || gap > 0.3) {
      out.push(cur);
      cur = [];
    }
  });
  if (cur.length) out.push(cur);
  return out;
};

export const Captions: React.FC<{words: Word[]; bottom?: number; uppercase?: boolean; perChunk?: number}> = ({
  words, bottom = 430, uppercase = true, perChunk = 3,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const chunks = React.useMemo(() => chunkWords(words, perChunk), [words, perChunk]);
  const idx = chunks.findIndex((c, i) => {
    const end = i + 1 < chunks.length ? chunks[i + 1][0][0] : c[c.length - 1][1] + 0.4;
    return t >= c[0][0] && t < end;
  });
  if (idx < 0) return null;
  const chunk = chunks[idx];
  const age = Math.max(0, frame - Math.round(chunk[0][0] * fps));
  const enter = spring({frame: age, fps, config: {damping: 14, stiffness: 220, mass: 0.6}});
  return (
    <div style={{position: 'absolute', left: 60, right: 60, bottom, display: 'flex', justifyContent: 'center', flexWrap: 'wrap',
      gap: '0px 40px', transform: `translateY(${(1 - enter) * 30}px) scale(${0.88 + 0.12 * enter})`, opacity: Math.min(1, enter * 1.6)}}>
      {chunk.map((w, i) => {
        const active = t >= w[0] && t < w[1] + 0.02;
        const pop = active ? spring({frame: frame - Math.round(w[0] * fps), fps, config: {damping: 10, stiffness: 260, mass: 0.5}}) : 1;
        const text = w[2].replace(/[,.;:]$/, '');
        return (
          <span key={i} style={{fontFamily: FONT, fontWeight: 900, fontSize: 86, lineHeight: 1.12, display: 'inline-block',
            textTransform: uppercase ? 'uppercase' : 'none', letterSpacing: '-0.5px', color: active ? YELLOW : '#fff',
            transform: `scale(${active ? 1 + 0.08 * pop : 1})`, ...strokeText(14)}}>
            {text}
          </span>
        );
      })}
    </div>
  );
};
