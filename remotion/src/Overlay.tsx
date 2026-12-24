import React from 'react';
import {AbsoluteFill, Sequence} from 'remotion';
import {Captions} from './Captions';
import {FullCard} from './FullCard';
import {ChileMap, Flow, IconCard, Ring, Timeline} from './Graphics';
import {Hook} from './Hook';
import {Bars, Compare, Counter, Cta, ImageCaption, LabelBox, List, Stat} from './Panels';
import {Backdrop, FullCtx} from './Scene';
import {FaceFrame, StageImage} from './Stage';
import {useFonts} from './theme';
import {FPS, Item, OverlayProps} from './types';

const renderItem = (it: Item, top: number, seconds: number) => {
  switch (it.type) {
    case 'stat': return <Stat it={it} top={top} seconds={seconds} />;
    case 'counter': return <Counter it={it} top={top} seconds={seconds} />;
    case 'bars': return <Bars it={it} top={top} seconds={seconds} />;
    case 'list': return <List it={it} top={top} seconds={seconds} />;
    case 'label': return <LabelBox it={it} top={top} seconds={seconds} />;
    case 'compare': return <Compare it={it} top={top} seconds={seconds} />;
    case 'image': return <ImageCaption it={it} top={top} seconds={seconds} />;
    case 'cta': return <Cta it={it} top={top} seconds={seconds} />;
    case 'flow': return <Flow it={it} top={top} seconds={seconds} />;
    case 'timeline': return <Timeline it={it} top={top} seconds={seconds} />;
    case 'ring': return <Ring it={it} top={top} seconds={seconds} />;
    case 'icon': return <IconCard it={it} top={top} seconds={seconds} />;
    case 'map': return <ChileMap it={it} top={top} seconds={seconds} />;
    default: return null;
  }
};

export const Overlay: React.FC<OverlayProps> = ({words, hook, items, cards, captions, total, backdrops = [], zoneY = 280, layout}) => {
  useFonts();
  const demo = !!layout?.demo;
  return (
    <AbsoluteFill>
      {demo && layout ? <FaceFrame face={layout.face} bg={layout.bg} /> : null}
      {backdrops.map((b, i) => <Backdrop key={`b${i}`} {...b} total={total} />)}
      {cards.map((c, i) => (
        <Sequence key={`c${i}`} from={Math.round(c.start * FPS)} durationInFrames={Math.max(1, Math.round((c.end - c.start) * FPS))} layout="none">
          <FullCard card={c} />
        </Sequence>
      ))}
      {captions.enabled && <Captions words={words} bottom={captions.bottom} uppercase={captions.uppercase} perChunk={captions.perChunk} chunks={captions.chunks}
        mode={captions.mode} color={captions.color} emphasis={captions.emphasis} names={captions.names} />}
      {hook && <Hook hook={hook} top={demo && layout ? layout.stage.y - 10 : Math.max(100, zoneY - 130)} light={demo} />}
      {items.map((it, i) => {
        const seconds = it.end - it.start;
        return (
          <Sequence key={`i${i}`} from={Math.round(it.start * FPS)} durationInFrames={Math.max(1, Math.round(seconds * FPS))} layout="none">
            {demo && layout && it.type === 'image' && it.src
              ? <StageImage it={it} stage={layout.stage} seconds={seconds} />
              : <FullCtx.Provider value={!!it.full}>{renderItem(it, it.top ?? (demo && layout ? layout.stage.y + 8 : zoneY), seconds)}</FullCtx.Provider>}
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
