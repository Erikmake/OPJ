import React from 'react';
import {Composition} from 'remotion';
import {Overlay} from './Overlay';
import {FPS, H, OverlayProps, W} from './types';

const defaults: OverlayProps = {total: 3, words: [], hook: null, items: [], cards: [], captions: {enabled: true}};

export const Root: React.FC = () => (
  <Composition
    id="Overlay"
    component={Overlay}
    width={W}
    height={H}
    fps={FPS}
    durationInFrames={90}
    defaultProps={defaults}
    calculateMetadata={({props}) => ({durationInFrames: Math.max(1, Math.round((props as OverlayProps).total * FPS))})}
  />
);
