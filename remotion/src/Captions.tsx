import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FONT, INK, SERIF, YELLOW, normWordKey, strokeText} from './theme';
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

type Props = {
  words: Word[]; bottom?: number; uppercase?: boolean; perChunk?: number;
  mode?: 'karaoke' | 'clean'; color?: string; emphasis?: string[]; names?: string[];
};

const keySet = (list?: string[]) => new Set((list || []).flatMap((s) => s.split(/\s+/)).map(normWordKey).filter(Boolean));

export const Captions: React.FC<Props> = ({words, bottom = 430, uppercase = true, perChunk = 3, mode = 'karaoke', color = '#fff', emphasis, names}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  const clean = mode === 'clean';
  const chunks = React.useMemo(() => chunkWords(words, perChunk), [words, perChunk]);
  const emph = React.useMemo(() => keySet(emphasis), [emphasis]);
  const nameSet = React.useMemo(() => keySet(names), [names]);
  const idx = chunks.findIndex((c, i) => {
    const end = i + 1 < chunks.length ? chunks[i + 1][0][0] : c[c.length - 1][1] + 0.4;
    return t >= c[0][0] && t < end;
  });
  if (idx < 0) return null;
  const chunk = chunks[idx];
  const age = Math.max(0, frame - Math.round(chunk[0][0] * fps));
  const enter = spring({frame: age, fps, config: {damping: 14, stiffness: 220, mass: 0.6}});
  const wrap: React.CSSProperties = {position: 'absolute', left: 60, right: 60, bottom, display: 'flex', justifyContent: 'center', flexWrap: 'wrap',
    alignItems: 'center', opacity: Math.min(1, enter * 1.6)};
  if (clean) {
    // Modo limpio: minúsculas, pocas palabras, nombres propios en cursiva serif y la palabra clave con marcador amarillo.
    return (
      <div style={{...wrap, gap: '0px 22px', transform: `translateY(${(1 - enter) * 18}px)`}}>
        {chunk.map((w, i) => {
          const text = w[2].replace(/[,.;:¿?¡!]$/, '');
          const key = normWordKey(w[2]);
          const isName = nameSet.has(key);
          const isEmph = emph.has(key);
          const shadow = color === '#fff' ? '0 3px 14px rgba(0,0,0,.55), 0 1px 3px rgba(0,0,0,.6)' : 'none';
          if (isEmph) {
            return (
              <span key={i} style={{fontFamily: FONT, fontWeight: 800, fontSize: 70, lineHeight: 1.2, background: YELLOW, color: INK,
                borderRadius: 14, padding: '0 20px 4px', transform: `rotate(${-1.2 + (i % 2) * 2.4}deg)`}}>{text}</span>
            );
          }
          return (
            <span key={i} style={{fontFamily: isName ? SERIF : FONT, fontStyle: isName ? 'italic' : 'normal', fontWeight: isName ? 600 : 800,
              fontSize: isName ? 76 : 66, lineHeight: 1.2, color, textShadow: shadow}}>{text}</span>
          );
        })}
      </div>
    );
  }
  return (
    <div style={{...wrap, gap: '0px 40px', transform: `translateY(${(1 - enter) * 30}px) scale(${0.88 + 0.12 * enter})`}}>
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
