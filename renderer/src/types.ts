import type {ChapterG, ChartG, StatG} from './Motion';

// Render props: the compiled timeline that python (director/compile.py) writes. All times are output frames.

export type Rect = {x: number; y: number; w: number; h: number};

export type Source = {src: string; width: number; height: number};

export type Ease = 'inout' | 'out' | 'spring' | 'cut';

// Camera over one source: centre (source px) and scale (output px per source px).
export type CamKey = {f: number; cx: number; cy: number; s: number; dur: number; ease?: Ease};

export type Camera = {
	source: string;
	bounds: Rect; // part of the source this camera may show (webcam rect inside an OBS capture, else the full frame)
	keys: CamKey[];
	masks?: (Rect & {color: string})[]; // source areas to paint over (the webcam overlay seen in the screen panel)
	// background blur: the subject (face track, source px, per output frame) stays sharp, the room goes soft
	blur?: {px: number; track: {f: number; x: number; y: number; w: number; h: number}[]};
};

export type LayoutName = 'face' | 'screen' | 'split' | 'pip' | 'graphic' | 'splitgraphic';

export type LayoutKey = {f: number; layout: LayoutName; dur: number; graphic?: string; faceOn?: 'top' | 'bottom'};

// One contiguous piece of source time (a cut). Every source plays from srcStart (seconds) at `from`.
export type Segment = {from: number; to: number; starts: Record<string, number>; punch: number};

// tone: key = serif italic, larger; aside = smaller and quieter (a parenthetical, a mumbled qualifier)
export type CapWord = {text: string; from: number; to: number; key?: boolean; tone?: 'aside'};
// How a beat of speech is captioned (chosen per phrase, like an editor would):
//   phrase: a few words at a time (the default rhythm)
//   word:   one word alone, big (a punch on a beat)
//   hold:   the whole line builds word by word and stays (impact: let it land)
//   stack:  text keeps piling up and fills `region` (overwhelm, lists, a rush of information); older words dim
export type CapMode = 'phrase' | 'word' | 'hold' | 'stack';
export type CapPage = {from: number; to: number; y: number; x?: number; w?: number; plate?: boolean; words: CapWord[]; mode?: CapMode; size?: number; region?: Rect; align?: 'center' | 'left'};
export type PanelSet = {content: Rect; face: Rect; faceRadius: number; contentOpacity: number; faceOpacity: number};

export type FlowNode = {id: string; label: string; at: number; icon?: string};
export type Graphic =
	| {id: string; kind: 'flow'; title?: string; direction: 'down' | 'right'; nodes: FlowNode[]; edges: {from: string; to: string; at: number; label?: string}[]}
	| {id: string; kind: 'list'; title: string; items: {text: string; at: number}[]; numbered?: boolean}
	| {id: string; kind: 'compare'; title?: string; left: {title: string; items: {text: string; at: number}[]}; right: {title: string; items: {text: string; at: number}[]}}
	| {id: string; kind: 'statement'; text: string; sub?: string; at: number}
	| {id: string; kind: 'code'; title?: string; lang?: string; lines: string[]; highlight: {line: number; at: number}[]; at: number}
	// a real site, recorded in a headless browser (src: mp4 in the media dir), shown in a browser window
	| {id: string; kind: 'browser'; url: string; title?: string; src?: string; vw?: number; vh?: number; at: number}
	// a picture, GIF or clip dropped in (a meme, a screenshot): src in the media dir
	| {id: string; kind: 'media'; src?: string; mw?: number; mh?: number; video?: boolean; caption?: string; at: number}
	| StatG
	| ChapterG
	| ChartG;

export type Overlay =
	| {kind: 'redact'; from: number; to: number; box: Rect} // SCREEN source px, blurred
	| {kind: 'spotlight'; from: number; to: number; box: Rect; label?: string; dim?: number; labelSide?: 'right' | 'left' | 'top'} // box in SCREEN source px
	| {kind: 'title'; from: number; to: number; text: string; y?: number; x?: number; w?: number}
	| {kind: 'keyword'; from: number; to: number; text: string; y: number; accent?: boolean; x?: number; w?: number}
	| {kind: 'lowerthird'; from: number; to: number; text: string; sub?: string; x: number; y: number; scale?: number}
	| {kind: 'flash'; from: number; to: number};

export type Theme = {
	accent: string; accent2: string; bg: string; text: string;
	font: string; // sans: captions, labels, graphic bodies
	fontSerif?: string; // display serif (italic for emphasis): hook, keywords, graphic titles
	captionStyle?: 'clean' | 'bold'; // clean: soft-shadowed sans + serif-italic emphasis; bold: outlined, coloured pop
	captionSize: number; captionUpper: boolean;
};

export type RenderProps = {
	fps: number;
	width: number;
	height: number;
	durationInFrames: number;
	sources: Record<string, Source>;
	screen?: Camera;
	face?: Camera;
	layouts: LayoutKey[];
	segments: Segment[];
	captions: CapPage[];
	overlays: Overlay[];
	graphics: Graphic[];
	theme: Theme;
	splitTop: number; // height of the content panel in split layouts
	format?: 'portrait' | 'landscape';
	panels?: Record<string, PanelSet>; // per layout, from the compiler (any frame size)
};
