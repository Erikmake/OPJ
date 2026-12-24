import React from 'react';
import {interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import chile from './chile.json';
import {Icon} from './Icon';
import {Panel, Title} from './Panels';
import {FullCtx} from './Scene';
import {FONT, INK, YELLOW, fitSize} from './theme';
import {Item} from './types';

const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;
type P = {it: Item; top: number; seconds: number};

/** Cuadros entre un elemento y el siguiente: todos quedan visibles en el primer 60 % del tiempo. */
const useStep = (n: number, seconds: number) => Math.max(8, Math.min(26, (seconds * 0.6 * useVideoConfig().fps) / Math.max(1, n)));

/** Proceso: pasos unidos por flechas que se dibujan (vertical a pantalla completa, horizontal en la franja). */
export const Flow: React.FC<P> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const full = React.useContext(FullCtx);
  const rows = (it.items || []).map(String);
  const step = useStep(rows.length, seconds);
  const dot = full ? 150 : 104;
  return (
    <Panel top={top} seconds={seconds} pad="38px 40px 38px 56px">
      <Title text={it.title} />
      <div style={{display: 'flex', flexDirection: full ? 'column' : 'row', alignItems: full ? 'flex-start' : 'stretch', width: full ? 820 : undefined}}>
        {rows.map((r, i) => {
          const s = spring({frame: f - 6 - i * step, fps, config: {damping: 14, stiffness: 170, mass: 0.7}});
          const line = interpolate(f, [6 + (i - 0.55) * step, 6 + i * step], [0, 1], clamp);
          return (
            <React.Fragment key={i}>
              {i > 0 ? (
                <svg width={full ? dot : 54} height={full ? 74 : dot} viewBox={full ? '0 0 150 74' : '0 0 54 104'} style={{flex: 'none'}}>
                  <g fill="none" stroke={YELLOW} strokeWidth={8} strokeLinecap="round" strokeLinejoin="round" opacity={line > 0 ? 1 : 0}>
                    <path d={full ? 'M75 8 V62' : 'M6 52 H46'} pathLength={1} strokeDasharray={`${line} 1`} />
                    <path d={full ? 'M55 44 L75 64 L95 44' : 'M30 36 L48 52 L30 68'} opacity={line > 0.85 ? 1 : 0} />
                  </g>
                </svg>
              ) : null}
              <div style={{display: 'flex', flex: full ? undefined : 1, minWidth: 0, flexDirection: full ? 'row' : 'column', alignItems: 'center', gap: full ? 36 : 14,
                opacity: Math.min(1, s * 1.5), transform: `scale(${0.7 + 0.3 * s})`, transformOrigin: full ? 'left center' : 'center top'}}>
                <div style={{flex: 'none', width: dot, height: dot, borderRadius: dot / 2, background: YELLOW, display: 'flex', alignItems: 'center', justifyContent: 'center',
                  fontFamily: FONT, fontWeight: 900, fontSize: dot * 0.5, color: INK}}>
                  {it.icons?.[i] ? <Icon name={it.icons[i]} size={dot * 0.56} color={INK} delay={6 + i * step + 3} /> : i + 1}
                </div>
                <div style={{fontFamily: FONT, fontWeight: 800, color: '#fff', lineHeight: 1.12, textAlign: full ? 'left' : 'center',
                  fontSize: full ? fitSize(r, 610, [72, 62, 54], 2, 0.6) : fitSize(r, 195, [36, 32, 28], 2, 0.62)}}>{r}</div>
              </div>
            </React.Fragment>
          );
        })}
      </div>
    </Panel>
  );
};

/** Línea de tiempo: la barra avanza y cada hito aparece cuando ella llega. */
export const Timeline: React.FC<P> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const full = React.useContext(FullCtx);
  const pts = it.points || [];
  const step = useStep(pts.length, seconds);
  const grow = interpolate(f, [4, 4 + step * Math.max(1, pts.length - 1)], [0, 1], clamp);
  const cell = full ? 230 : 0;
  return (
    <Panel top={top} seconds={seconds} pad="38px 40px 40px 56px">
      <Title text={it.title} />
      <div style={{position: 'relative', display: 'flex', flexDirection: full ? 'column' : 'row', width: full ? 800 : undefined}}>
        <div style={{position: 'absolute', background: 'rgba(255,255,255,.22)', borderRadius: 6,
          ...(full ? {left: 26, top: cell / 2, width: 12, height: cell * (pts.length - 1)}
            : {top: 24, left: `${50 / pts.length}%`, height: 10, width: `${100 - 100 / pts.length}%`})}}>
          <div style={{background: YELLOW, borderRadius: 6, width: full ? '100%' : `${grow * 100}%`, height: full ? `${grow * 100}%` : '100%'}} />
        </div>
        {pts.map((p, i) => {
          const s = spring({frame: f - 4 - i * step, fps, config: {damping: 13, stiffness: 190, mass: 0.6}});
          return (
            <div key={i} style={{display: 'flex', position: 'relative', ...(full ? {height: cell, alignItems: 'center', gap: 44} : {flex: 1, minWidth: 0, flexDirection: 'column', alignItems: 'center', gap: 12})}}>
              <div style={{flex: 'none', width: full ? 64 : 58, height: full ? 64 : 58, borderRadius: 40, background: INK, border: `10px solid ${YELLOW}`, transform: `scale(${s})`}} />
              <div style={{opacity: Math.min(1, s * 1.4), transform: `translate${full ? 'X' : 'Y'}(${(1 - s) * 24}px)`, textAlign: full ? 'left' : 'center', padding: full ? 0 : '0 6px'}}>
                <div style={{fontFamily: FONT, fontWeight: 900, color: YELLOW, lineHeight: 1.05, letterSpacing: '-1px',
                  fontSize: full ? fitSize(p.value, 640, [108, 92, 76], 1, 0.66) : fitSize(p.value, 820 / pts.length, [58, 48, 40, 34], 1, 0.66), whiteSpace: 'nowrap'}}>{p.value}</div>
                <div style={{fontFamily: FONT, fontWeight: 600, color: 'rgba(255,255,255,.9)', lineHeight: 1.15, marginTop: 6, fontSize: full ? 48 : 31}}>{p.label}</div>
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
};

/** Porcentaje en un anillo que se llena. */
export const Ring: React.FC<P> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const full = React.useContext(FullCtx);
  const target = it.target ?? 0;
  const k = interpolate(f, [5, 5 + Math.min(40, seconds * 14)], [0, 1], clamp);
  const now = target * (1 - Math.pow(1 - k, 3));
  const d = full ? 620 : 280;
  const w = full ? 30 : 34;
  const r = 200 - w;
  const c = 2 * Math.PI * r;
  return (
    <Panel top={top} seconds={seconds} pad="34px 50px 34px 66px">
      {full ? <Title text={it.title} /> : null}
      <div style={{display: 'flex', flexDirection: full ? 'column' : 'row', alignItems: 'center', gap: full ? 50 : 44}}>
        <div style={{position: 'relative', width: d, height: d, flex: 'none'}}>
          <svg width={d} height={d} viewBox="0 0 400 400" style={{transform: 'rotate(-90deg)'}}>
            <circle cx={200} cy={200} r={r} fill="none" stroke="rgba(255,255,255,.16)" strokeWidth={w} />
            {now > 0 ? <circle cx={200} cy={200} r={r} fill="none" stroke={YELLOW} strokeWidth={w} strokeLinecap="round" strokeDasharray={`${(now / 100) * c} ${c}`} /> : null}
          </svg>
          <div style={{position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: FONT, fontWeight: 900,
            fontSize: d * 0.25, color: '#fff', letterSpacing: '-2px', fontVariantNumeric: 'tabular-nums'}}>{Math.round(now)}%</div>
        </div>
        <div style={{fontFamily: FONT, fontWeight: 800, color: '#fff', lineHeight: 1.15, textAlign: full ? 'center' : 'left',
          fontSize: fitSize(it.label || '', full ? 860 : 440, full ? [72, 62, 54] : [54, 46, 40], full ? 2 : 3, 0.6)}}>{it.label}</div>
      </div>
    </Panel>
  );
};

/** Ícono grande con una frase corta. */
export const IconCard: React.FC<P> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const full = React.useContext(FullCtx);
  const s = spring({frame: f, fps, config: {damping: 13, stiffness: 170, mass: 0.7}});
  const d = full ? 360 : 150;
  return (
    <Panel top={top} seconds={seconds} pad="34px 46px 34px 62px">
      <div style={{display: 'flex', flexDirection: full ? 'column' : 'row', alignItems: 'center', gap: full ? 64 : 36}}>
        <div style={{flex: 'none', width: d, height: d, borderRadius: d * 0.3, background: YELLOW, transform: `scale(${s})`, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
          <Icon name={it.icon} size={d * 0.6} color={INK} delay={5} />
        </div>
        <div style={{fontFamily: FONT, fontWeight: 900, color: '#fff', lineHeight: 1.12, textAlign: full ? 'center' : 'left',
          fontSize: fitSize(it.text || '', full ? 880 : 580, full ? [104, 88, 74] : [60, 52, 44], 2, 0.62)}}>{it.text}</div>
      </div>
    </Panel>
  );
};

const LON0 = -84.5, LAT0 = -16.6, SCALE = 25.5, COS = Math.cos((38 * Math.PI) / 180);
const xy = (lon: number, lat: number): [number, number] => [(lon - LON0) * COS * SCALE, (LAT0 - lat) * SCALE];
const toPath = (rings: number[][][]) => rings.map((r) => 'M' + r.map(([a, b]) => xy(a, b).map((v) => v.toFixed(1)).join(' ')).join('L') + 'Z').join('');
const CHILE = toPath(chile.chile), VECINOS = toPath(chile.vecinos);

/** Mapa de Chile: se dibuja el contorno, se pinta y caen los puntos. Solo a pantalla completa o en el escenario. */
export const ChileMap: React.FC<P> = ({it, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const draw = interpolate(f, [3, 26], [0, 1], clamp);
  const fill = interpolate(f, [18, 32], [0, 1], clamp);
  const out = interpolate(f, [seconds * fps - 7, seconds * fps], [1, 0], clamp);
  const side = spring({frame: f - 22, fps, config: {damping: 18, stiffness: 130}});
  const places = it.places || [];
  const step = Math.min(14, (seconds * 0.4 * fps) / Math.max(1, places.length));
  return (
    <div style={{position: 'absolute', left: 0, right: 0, top: 230, height: 1080, opacity: out}}>
      <svg width={1080} height={1080} viewBox={places.length ? '60 0 1080 1010' : '-60 0 1080 1010'}>
        <path d={VECINOS} fill="rgba(255,255,255,.05)" stroke="rgba(255,255,255,.14)" strokeWidth={2} opacity={fill} />
        <path d={CHILE} fill={YELLOW} fillOpacity={places.length ? 0.3 * fill : 0.95 * fill} stroke={YELLOW} strokeWidth={4} strokeLinejoin="round" pathLength={1}
          strokeDasharray={draw < 1 ? `${draw} 1` : undefined} />
        {places.map((p, i) => {
          const s = spring({frame: f - 26 - i * step, fps, config: {damping: 11, stiffness: 200, mass: 0.6}});
          const [x, y] = xy(p.lon, p.lat);
          const wave = ((f - 26 - i * step) % 40) / 40;
          return (
            <g key={i} opacity={Math.min(1, s * 2)}>
              {wave > 0 ? <circle cx={x} cy={y} r={14 + wave * 34} fill="none" stroke={YELLOW} strokeWidth={4} opacity={1 - wave} /> : null}
              <circle cx={x} cy={y} r={15 * s} fill="#fff" stroke={INK} strokeWidth={5} />
              <text x={x + 34} y={y + 14} fontFamily={FONT} fontWeight={800} fontSize={44} fill="#fff" stroke={INK} strokeWidth={8} paintOrder="stroke">{p.name}</text>
            </g>
          );
        })}
      </svg>
      {(it.value || it.title || it.label) ? (
        <div style={{position: 'absolute', top: 330, ...(places.length ? {left: 640} : {left: 560}), width: 440, opacity: side, transform: `translateX(${(1 - side) * 50}px)`}}>
          {it.value ? <div style={{fontFamily: FONT, fontWeight: 900, color: YELLOW, lineHeight: 1, letterSpacing: '-3px', whiteSpace: 'nowrap',
            fontSize: fitSize(it.value, 420, [170, 140, 116, 96, 80, 66], 1, 0.66)}}>{it.value}</div> : null}
          <div style={{fontFamily: FONT, fontWeight: 800, color: '#fff', lineHeight: 1.12, marginTop: 18, fontSize: 58}}>{it.label || it.title}</div>
        </div>
      ) : null}
    </div>
  );
};
