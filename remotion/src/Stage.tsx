import React from 'react';
import {Img, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {FONT, INK, YELLOW, fitSize} from './theme';
import {Item, Rect} from './types';

/** Estilo demo: una captura o imagen en el escenario (arriba), con zoom suave y un recuadro amarillo que resalta una zona. */
export const StageImage: React.FC<{it: Item; stage: Rect; seconds: number}> = ({it, stage, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const end = Math.round(seconds * fps);
  const enter = spring({frame: f, fps, config: {damping: 16, stiffness: 160, mass: 0.7}});
  const out = interpolate(f, [end - 7, end], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const src = it.frames?.length ? it.frames[Math.min(f, it.frames.length - 1)] : it.src; // clip mudo o imagen fija
  const pad = 22;
  const bw = stage.w - pad * 2;
  const bh = stage.h - pad * 2 - (it.text ? 96 : 0);
  const iw = it.iw || 1600;
  const ih = it.ih || 900;
  const sc = Math.min(bw / iw, bh / ih);
  const rw = iw * sc;
  const rh = ih * sc;
  const ox = (bw - rw) / 2;
  const oy = (bh - rh) / 2;
  const co = it.callout && it.callout.length === 4 ? it.callout : null;
  // con recuadro: la imagen se acerca a esa zona; sin él, un zoom lento y parejo
  const focus = co ? interpolate(f, [10, 10 + 26], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 0;
  const zoom = co ? 1 + 0.45 * (1 - Math.pow(1 - focus, 3)) : 1 + 0.05 * (f / Math.max(1, end));
  const originX = co ? (co[0] + co[2] / 2) * 100 : 50;
  const originY = co ? (co[1] + co[3] / 2) * 100 : 50;
  const box = spring({frame: f - 14, fps, config: {damping: 12, stiffness: 190, mass: 0.6}});
  return (
    <div style={{position: 'absolute', left: stage.x, top: stage.y, width: stage.w, height: stage.h - (it.text ? 96 : 0) + (it.text ? 0 : 0), opacity: out,
      transform: `translateY(${(1 - enter) * 40}px) scale(${0.94 + 0.06 * enter})`}}>
      <div style={{position: 'absolute', inset: 0, borderRadius: 36, background: '#fff', boxShadow: '0 24px 60px rgba(40,30,10,.28)', overflow: 'hidden'}}>
        <div style={{position: 'absolute', left: pad, top: pad, width: bw, height: bh, overflow: 'hidden', borderRadius: 18}}>
          <div style={{position: 'absolute', left: ox, top: oy, width: rw, height: rh, transform: `scale(${zoom})`, transformOrigin: `${originX}% ${originY}%`}}>
            {src ? <Img src={src} style={{width: '100%', height: '100%', display: 'block'}} /> : null}
            {co ? (
              <div style={{position: 'absolute', left: `${co[0] * 100}%`, top: `${co[1] * 100}%`, width: `${co[2] * 100}%`, height: `${co[3] * 100}%`,
                border: `${5}px solid ${YELLOW}`, borderRadius: 10, boxShadow: '0 0 0 3px rgba(0,0,0,.18)',
                opacity: Math.min(1, box * 1.4), transform: `scale(${0.9 + 0.1 * box})`}} />
            ) : null}
          </div>
        </div>
      </div>
      {it.text ? (
        <div style={{position: 'absolute', left: 0, right: 0, bottom: -86, display: 'flex', justifyContent: 'center'}}>
          <div style={{fontFamily: FONT, fontWeight: 800, fontSize: fitSize(it.text, 860, [48, 42, 38], 2, 0.6), color: INK, background: YELLOW, borderRadius: 16,
            padding: '4px 28px 8px', textAlign: 'center'}}>{it.text}</div>
        </div>
      ) : null}
    </div>
  );
};

/** Esquinas redondeadas de la cara: un anillo del color del fondo alrededor del marco (el marco queda como un hueco redondeado). */
export const FaceFrame: React.FC<{face: Rect & {radius: number}; bg: string}> = ({face, bg}) => (
  <div style={{position: 'absolute', left: face.x, top: face.y, width: face.w, height: face.h, borderRadius: face.radius,
    boxShadow: `0 0 0 ${face.radius + 6}px ${bg}, 0 18px 40px rgba(40,30,10,.18)`, pointerEvents: 'none'}} />
);
