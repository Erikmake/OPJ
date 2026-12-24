export const W = 1080;
export const H = 1920;
export const FPS = 30;

export type Word = [number, number, string]; // [inicio, fin, palabra] en segundos del video final

export type Hook = {kicker?: string; text: string; highlight?: string; seconds: number};
export type FullCard = {kicker?: string; text?: string; highlight?: string; start: number; end: number};

// Un gráfico: llega ya con su ventana de tiempo (start/end) calculada por el programa (overlays.build_overlay_scene)
export type Item = {
  type: 'stat' | 'bars' | 'list' | 'label' | 'counter' | 'compare' | 'image' | 'cta' | 'flow' | 'timeline' | 'ring' | 'icon' | 'map';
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
  full?: boolean; // a pantalla completa, sobre un fondo que tapa la cara
  icon?: string;
  icons?: string[];
  points?: {value: string; label?: string}[];
  places?: {name: string; lat: number; lon: number}[];
  mode?: 'card' | 'fullscreen';
  src?: string; // imagen como data URL (estilo demo y miniatura del cierre)
  iw?: number; // ancho y alto reales de la imagen
  ih?: number;
  callout?: number[]; // [x, y, ancho, alto] entre 0 y 1: recuadro amarillo sobre la imagen
  meta?: string; // cta: dato corto (p. ej. «14:22»)
};

export type Rect = {x: number; y: number; w: number; h: number};
export type Layout = {demo: boolean; stage: Rect; face: Rect & {radius: number}; bg: string};

export type OverlayProps = {
  total: number;
  words: Word[];
  hook: Hook | null;
  items: Item[];
  cards: FullCard[];
  backdrops?: {start: number; end: number; tone?: number}[]; // ventanas de pantalla completa
  captions: {enabled: boolean; bottom?: number; uppercase?: boolean; perChunk?: number; chunks?: number[]; mode?: 'karaoke' | 'clean';
    color?: string; emphasis?: string[]; names?: string[]};
  layout?: Layout | null; // estilo demo: escenario arriba y cara en marco abajo
  zoneY?: number; // arriba de la franja de gráficos
  imageCardH?: number; // alto del marco de imagen (modo card)
};
