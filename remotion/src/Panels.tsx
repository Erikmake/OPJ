import React from 'react';
import {interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import {Icon} from './Icon';
import {FullCtx} from './Scene';
import {AccentBar, FONT, INK, YELLOW, fitSize, fmtNumber, panelStyle} from './theme';
import {Item} from './types';

/** Marco con entrada (baja con rebote) y salida (se desvanece). El cuadro 0 es el inicio del gráfico (Sequence). */
export const Panel: React.FC<{seconds: number; top: number; pad?: string; left?: number; width?: number; children: React.ReactNode}> = ({
  seconds, top, pad = '44px 56px 46px 76px', left = 90, width, children,
}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const end = Math.round(seconds * fps);
  const enter = spring({frame: f, fps, config: {damping: 15, stiffness: 150, mass: 0.8}});
  const out = interpolate(f, [end - 8, end], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  if (React.useContext(FullCtx)) {
    return (
      <div style={{position: 'absolute', top: 250, height: 1060, left: 60, right: 60, display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: out,
        transform: `translateY(${(1 - enter) * 70}px) scale(${0.92 + 0.08 * enter})`}}>
        <div style={{maxWidth: 940}}>{children}</div>
      </div>
    );
  }
  return (
    <div style={{position: 'absolute', top, left, ...(width ? {width} : {right: 90}), opacity: out,
      transform: `translateY(${(1 - enter) * -60}px) scale(${0.85 + 0.15 * enter})`}}>
      <div style={{...panelStyle, padding: pad}}>
        <AccentBar />
        {children}
      </div>
    </div>
  );
};

export const Title: React.FC<{text?: string}> = ({text}) =>
{
  const full = React.useContext(FullCtx);
  return text ? <div style={{fontFamily: FONT, fontWeight: 800, fontSize: full ? 62 : 42, color: YELLOW, marginBottom: full ? 56 : 24, lineHeight: 1.1}}>{text}</div> : null;
};

const Label: React.FC<{text?: string; delay?: number}> = ({text, delay = 14}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = spring({frame: f - delay, fps, config: {damping: 20, stiffness: 120}});
  if (!text) return null;
  return (
    <div style={{fontFamily: FONT, fontWeight: 600, fontSize: 46, lineHeight: 1.2, color: 'rgba(255,255,255,.9)', marginTop: 10,
      opacity: s, transform: `translateY(${(1 - s) * 16}px)`}}>{text}</div>
  );
};

const BigValue: React.FC<{text: string; maxW: number; base?: number}> = ({text, maxW, base = 150}) => (
  <span style={{fontFamily: FONT, fontWeight: 900, lineHeight: 1, color: YELLOW, letterSpacing: '-3px',
    fontSize: fitSize(text, maxW, [base, 130, 112, 96, 84, 72], 1, 0.66), whiteSpace: 'nowrap'}}>{text}</span>
);

/** Ícono sobre la cifra: solo a pantalla completa (en la franja no cabe). */
const TopIcon: React.FC<{name?: string}> = ({name}) => (React.useContext(FullCtx) && name
  ? <div style={{marginBottom: 36}}><Icon name={name} size={220} color="#fff" delay={3} stroke={1.8} /></div> : null);

export const Stat: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => (
  <Panel top={top} seconds={seconds}>
    <TopIcon name={it.icon} />
    <BigValue text={it.value || ''} maxW={880} />
    <Label text={it.label} />
  </Panel>
);

export const Counter: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const target = it.target ?? 0;
  const dec = it.decimals ?? 0;
  const anim = Math.min(42, Math.round(seconds * 30 * 0.5));
  const k = interpolate(f, [4, 4 + anim], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const shown = `${it.prefix || ''}${fmtNumber(Number((target * (1 - Math.pow(1 - k, 3))).toFixed(dec)), dec)}${it.suffix || ''}`;
  const full = `${it.prefix || ''}${fmtNumber(target, dec)}${it.suffix || ''}`;
  // el tamaño se calcula con el texto final para que no "salte" mientras sube
  const size = fitSize(full, 880, [150, 130, 112, 96, 84, 72], 1, 0.66);
  return (
    <Panel top={top} seconds={seconds}>
      <TopIcon name={it.icon} />
      <span style={{fontFamily: FONT, fontWeight: 900, lineHeight: 1, color: YELLOW, letterSpacing: '-3px', fontSize: size, whiteSpace: 'nowrap',
        fontVariantNumeric: 'tabular-nums'}}>{shown}</span>
      <Label text={it.label} />
    </Panel>
  );
};

export const Bars: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const rows = (it.bars || []).slice(0, 4);
  const max = Math.max(...rows.map((r) => Number(r.value) || 0), 1);
  return (
    <Panel top={top} seconds={seconds} pad="40px 56px 44px 76px">
      <Title text={it.title} />
      {rows.map((r, i) => {
        const g = spring({frame: f - 8 - i * 8, fps, config: {damping: 18, stiffness: 110}});
        const best = (Number(r.value) || 0) === max;
        return (
          <div key={i} style={{display: 'flex', alignItems: 'center', marginBottom: i < rows.length - 1 ? 22 : 0}}>
            <div style={{width: 190, fontFamily: FONT, fontWeight: 600, fontSize: 34, color: 'rgba(255,255,255,.82)'}}>{r.label}</div>
            <div style={{flex: 1, borderLeft: '3px solid rgba(255,255,255,.45)'}}>
              <div style={{height: 62, borderRadius: '0 16px 16px 0', minWidth: 8, width: `${((Number(r.value) || 0) / max) * 100 * g}%`,
                background: best ? YELLOW : 'rgba(255,255,255,.62)', display: 'flex', alignItems: 'center', justifyContent: 'flex-end'}}>
                <span style={{fontFamily: FONT, fontWeight: 900, fontSize: 38, color: INK, paddingRight: 16, opacity: g > 0.6 ? 1 : 0}}>
                  {r.display ?? String(r.value)}
                </span>
              </div>
            </div>
          </div>
        );
      })}
    </Panel>
  );
};

export const List: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const rows = (it.items || []).map(String).slice(0, 4);
  const step = Math.min(30, Math.max(9, ((seconds - 0.8) / Math.max(1, rows.length)) * fps));
  return (
    <Panel top={top} seconds={seconds} pad="40px 56px 40px 76px">
      <Title text={it.title} />
      {rows.map((r, i) => {
        const s = spring({frame: f - 10 - i * step, fps, config: {damping: 14, stiffness: 170, mass: 0.7}});
        return (
          <div key={i} style={{display: 'flex', alignItems: 'center', gap: 24, marginBottom: i < rows.length - 1 ? 22 : 0,
            opacity: Math.min(1, s * 1.5), transform: `translateX(${(1 - s) * 60}px)`}}>
            <div style={{flex: 'none', width: 62, height: 62, borderRadius: 31, background: YELLOW, color: INK, fontFamily: FONT,
              fontWeight: 900, fontSize: 36, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>{i + 1}</div>
            <div style={{fontFamily: FONT, fontWeight: 700, fontSize: fitSize(r, 760, [46, 40, 36], 1, 0.6), lineHeight: 1.15, color: '#fff'}}>{r}</div>
          </div>
        );
      })}
    </Panel>
  );
};

export const LabelBox: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => (
  <Panel top={top} seconds={seconds} pad="34px 50px 36px 76px">
    <div style={{fontFamily: FONT, fontWeight: 800, fontSize: fitSize(it.text || '', 820, [62, 54, 48], 2, 0.6), lineHeight: 1.2, color: '#fff'}}>
      {it.text}
    </div>
  </Panel>
);

export const ImageCaption: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  if (f < 4 || !it.text) return null; // la imagen entra primero
  return (
    <Panel top={top} seconds={seconds} pad="30px 50px 32px 76px">
      <div style={{fontFamily: FONT, fontWeight: 800, fontSize: fitSize(it.text, 820, [54, 48, 44], 2, 0.6), lineHeight: 1.2, color: '#fff'}}>{it.text}</div>
    </Panel>
  );
};

export const Compare: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const end = Math.round(seconds * fps);
  const out = interpolate(f, [end - 8, end], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const sides = [it.left, it.right];
  const vs = spring({frame: f - 6, fps, config: {damping: 10, stiffness: 220, mass: 0.6}});
  const titleH = it.title ? 76 : 0;
  const full = React.useContext(FullCtx);
  return (
    <div style={{position: 'absolute', top: full ? 560 : top, left: full ? 60 : 90, right: full ? 60 : 90, opacity: out}}>
      {it.title ? (
        <div style={{height: titleH, display: 'flex', justifyContent: 'center'}}>
          <div style={{fontFamily: FONT, fontWeight: 800, fontSize: 38, color: YELLOW, background: 'rgba(10,12,24,.92)', borderRadius: 999,
            padding: '6px 30px', height: 56, boxShadow: '0 10px 30px rgba(0,0,0,.4)'}}>{it.title}</div>
        </div>
      ) : null}
      <div style={{display: 'flex', gap: 48, position: 'relative'}}>
        {sides.map((sd, k) => {
          const s = spring({frame: f - k * 8, fps, config: {damping: 15, stiffness: 150, mass: 0.8}});
          const v = sd?.value || '';
          return (
            <div key={k} style={{...panelStyle, flex: 1, padding: '38px 30px 36px 44px', textAlign: 'center', borderRadius: 44,
              transform: `translateY(${(1 - s) * -60}px) scale(${0.85 + 0.15 * s})`, opacity: Math.min(1, s * 1.5)}}>
              <div style={{fontFamily: FONT, fontWeight: 900, letterSpacing: '-2px', lineHeight: 1.05, color: k === 1 ? YELLOW : '#fff',
                fontSize: fitSize(v, 330, [104, 92, 80, 70, 60, 52], 1, 0.66), whiteSpace: 'nowrap'}}>{v}</div>
              {sd?.label ? <div style={{fontFamily: FONT, fontWeight: 600, fontSize: 38, lineHeight: 1.2, marginTop: 12, color: 'rgba(255,255,255,.88)'}}>{sd.label}</div> : null}
            </div>
          );
        })}
        <div style={{position: 'absolute', left: '50%', top: '50%', width: 84, height: 84, marginLeft: -42, marginTop: -42, borderRadius: 42,
          background: YELLOW, color: INK, fontFamily: FONT, fontWeight: 900, fontSize: 38, display: 'flex', alignItems: 'center', justifyContent: 'center',
          boxShadow: '0 10px 30px rgba(0,0,0,.5)', transform: `scale(${vs})`}}>VS</div>
      </div>
    </div>
  );
};

/** Cierre: tarjeta con miniatura, botón de play, título y una etiqueta con marcador («enlace en mi perfil»). */
export const Cta: React.FC<{it: Item; top: number; seconds: number}> = ({it, top, seconds}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const end = Math.round(seconds * fps);
  const enter = spring({frame: f, fps, config: {damping: 15, stiffness: 150, mass: 0.8}});
  const pill = spring({frame: f - 12, fps, config: {damping: 12, stiffness: 200, mass: 0.6}});
  const out = interpolate(f, [end - 8, end], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <div style={{position: 'absolute', top, left: 120, right: 120, opacity: out, display: 'flex', flexDirection: 'column', alignItems: 'center',
      transform: `translateY(${(1 - enter) * -50}px) scale(${0.88 + 0.12 * enter})`}}>
      <div style={{width: '100%', borderRadius: 40, overflow: 'hidden', background: '#fff', border: `6px solid ${YELLOW}`,
        boxShadow: '0 26px 60px rgba(0,0,0,.35)', position: 'relative'}}>
        <div style={{height: 330, background: it.src ? `center / cover url(${it.src})` : 'linear-gradient(135deg, #1c2038, #0b0c18)', position: 'relative'}}>
          <div style={{position: 'absolute', left: '50%', top: '50%', width: 120, height: 120, marginLeft: -60, marginTop: -60, borderRadius: 60,
            background: YELLOW, boxShadow: '0 10px 30px rgba(0,0,0,.45)', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
            <div style={{marginLeft: 10, width: 0, height: 0, borderTop: '26px solid transparent', borderBottom: '26px solid transparent',
              borderLeft: `42px solid ${INK}`}} />
          </div>
        </div>
        {(it.title || it.meta) ? (
          <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '20px 30px', background: '#fff'}}>
            <div style={{fontFamily: FONT, fontWeight: 800, fontSize: 44, color: INK}}>{it.title}</div>
            {it.meta ? <div style={{fontFamily: FONT, fontWeight: 800, fontSize: 36, color: INK, background: '#E9E4D8', borderRadius: 12, padding: '4px 16px'}}>{it.meta}</div> : null}
          </div>
        ) : null}
      </div>
      {it.text ? (
        <div style={{marginTop: 30, fontFamily: FONT, fontWeight: 900, fontSize: 64, color: INK, background: YELLOW, borderRadius: 18, padding: '4px 34px 10px',
          transform: `scale(${pill}) rotate(-1.5deg)`, boxShadow: '0 12px 30px rgba(0,0,0,.3)'}}>{it.text}</div>
      ) : null}
    </div>
  );
};
