export const W = 1080;
export const H = 1920;
export const FPS = 30;

export type Word = [number, number, string]; // [inicio, fin, palabra] en segundos del video final

export type Hook = {kicker?: string; text: string; highlight?: string; seconds: number};
export type FullCard = {kicker?: string; text?: string; highlight?: string; start: number; end: number};

// Un gráfico: llega ya con su ventana de tiempo (start/end) calculada por el programa (overlays.build_overlay_scene)
export type Item = {
  type: 'stat' | 'bars' | 'list' | 'label' | 'counter' | 'compare' | 'image';
  start: number;
  end: number;
  top?: number;
  title?: string;
  text?: string;
  label?: string;
  value?: string;
  prefix?: string;
  suffix?: string;
  target?: number;
  decimals?: number;
  items?: any[];
  bars?: {label: string; value: number; display?: string}[];
  left?: {value: string; label?: string};
  right?: {value: string; label?: string};
  mode?: 'card' | 'fullscreen';
};

export type OverlayProps = {
  total: number;
  words: Word[];
  hook: Hook | null;
  items: Item[];
  cards: FullCard[];
  captions: {enabled: boolean; bottom?: number; uppercase?: boolean; perChunk?: number};
  zoneY?: number; // arriba de la franja de gráficos
  imageCardH?: number; // alto del marco de imagen (modo card)
};
