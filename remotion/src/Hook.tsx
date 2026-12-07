import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FONT, INK, YELLOW, highlightIdx, strokeText} from './theme';
import {Hook as HookT} from './types';

/** Tamaño de las palabras resaltadas según el largo de toda la frase marcada: una cifra corta va enorme, una frase larga más contenida. */
const hlSize = (phrase: string) => (phrase.length <= 6 ? 138 : phrase.length <= 13 ? 104 : 88);

export const Hook: React.FC<{hook: HookT; top?: number; light?: boolean}> = ({hook, top = 150, light = false}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const end = Math.round(hook.seconds * fps);
  if (frame >= end) return null;
  const exit = interpolate(frame, [end - 8, end], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const words = hook.text.split(/\s+/).filter(Boolean);
  const hlSet = highlightIdx(words, hook.highlight);
  const hlPx = hlSize(words.filter((_, i) => hlSet.has(i)).join(' '));
  const kick = spring({frame, fps, config: {damping: 16, stiffness: 200}});
  return (
    <AbsoluteFill style={{opacity: exit}}>
      {light ? null : (
        <div style={{position: 'absolute', top: 0, left: 0, right: 0, height: 820,
          background: 'linear-gradient(to bottom, rgba(5,6,14,.78) 0%, rgba(5,6,14,.45) 55%, rgba(5,6,14,0) 100%)'}} />
      )}
      <div style={{position: 'absolute', top, left: 50, right: 50, display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {hook.kicker ? (
          <div style={{fontFamily: FONT, fontWeight: 800, fontSize: 32, letterSpacing: 5, textTransform: 'uppercase',
            background: YELLOW, color: INK, padding: '10px 26px', borderRadius: 999, marginBottom: 22,
            transform: `scale(${kick}) translateY(${(1 - kick) * -20}px)`}}>
            {hook.kicker}
          </div>
        ) : null}
        <div style={{display: 'flex', flexWrap: 'wrap', justifyContent: 'center', alignItems: 'center', gap: '0 24px'}}>
          {words.map((w, i) => {
            const s = spring({frame: frame - 4 - i * 4, fps, config: {damping: 13, stiffness: 190, mass: 0.7}});
            const isHl = hlSet.has(i);
            const mark = spring({frame: frame - 2 - i * 2, fps, config: {damping: 16, stiffness: 260}});
            return (
              <span key={i} style={{position: 'relative', display: 'inline-block', fontFamily: FONT, fontWeight: 900,
                fontSize: isHl ? hlPx : 80, lineHeight: 1.06, textTransform: 'uppercase', letterSpacing: '-2px',
                color: isHl && mark > 0.45 ? INK : (light ? INK : '#fff'), opacity: Math.min(1, s * 1.5),
                transform: `translateY(${(1 - s) * 70}px) scale(${0.85 + 0.15 * s})`,
                ...(isHl ? {padding: '0 22px', margin: '0 4px'} : (light ? {} : strokeText(12)))}}>
                {isHl && (
                  <span style={{position: 'absolute', inset: '8px 0 4px 0', background: YELLOW, borderRadius: 22, zIndex: -1,
                    transformOrigin: 'left', transform: `scaleX(${mark}) rotate(-1.5deg)`, boxShadow: '0 12px 30px rgba(0,0,0,.4)'}} />
                )}
                <span style={{position: 'relative'}}>{w}</span>
              </span>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
