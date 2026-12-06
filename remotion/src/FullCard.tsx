import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FONT, INK, YELLOW, fitSize, highlightIdx, strokeText} from './theme';
import {FullCard as CardT} from './types';

/** Tarjeta a pantalla completa: texto grande centrado sobre el fondo (imagen o color) que pone FFmpeg. */
export const FullCard: React.FC<{card: CardT}> = ({card}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const len = Math.round((card.end - card.start) * fps);
  const enter = spring({frame, fps, config: {damping: 15, stiffness: 160}});
  const out = interpolate(frame, [len - 6, len], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const words = (card.text || '').split(/\s+/).filter(Boolean);
  const hl = highlightIdx(words, card.highlight);
  const size = fitSize(card.text || '', 900, [112, 96, 84, 72, 62], 4, 0.6);
  return (
    <AbsoluteFill style={{opacity: out, justifyContent: 'center', alignItems: 'center'}}>
      <div style={{position: 'absolute', inset: 0, background: 'radial-gradient(ellipse at center, rgba(5,6,14,.25), rgba(5,6,14,.7))'}} />
      <div style={{position: 'relative', width: 920, display: 'flex', flexDirection: 'column', alignItems: 'center',
        transform: `scale(${0.9 + 0.1 * enter})`, opacity: Math.min(1, enter * 1.5), marginTop: -120}}>
        {card.kicker ? (
          <div style={{fontFamily: FONT, fontWeight: 800, fontSize: 38, letterSpacing: 6, textTransform: 'uppercase', background: YELLOW,
            color: INK, padding: '12px 30px', borderRadius: 999, marginBottom: 36}}>{card.kicker}</div>
        ) : null}
        <div style={{display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: '0 22px'}}>
          {words.map((w, i) => (
            <span key={i} style={{fontFamily: FONT, fontWeight: 900, fontSize: size, lineHeight: 1.12, textTransform: 'uppercase',
              letterSpacing: '-1px', color: hl.has(i) ? YELLOW : '#fff', ...strokeText(12)}}>{w}</span>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};
