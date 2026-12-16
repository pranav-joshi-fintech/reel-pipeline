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
};

export type LayoutName = 'face' | 'screen' | 'split' | 'pip' | 'graphic' | 'splitgraphic';

export type LayoutKey = {f: number; layout: LayoutName; dur: number; graphic?: string; faceOn?: 'top' | 'bottom'};

// One contiguous piece of source time (a cut). Every source plays from srcStart (seconds) at `from`.
export type Segment = {from: number; to: number; starts: Record<string, number>; punch: number};

export type CapWord = {text: string; from: number; to: number; key?: boolean};
export type CapPage = {from: number; to: number; y: number; words: CapWord[]};

export type FlowNode = {id: string; label: string; at: number; icon?: string};
export type Graphic =
	| {id: string; kind: 'flow'; title?: string; direction: 'down' | 'right'; nodes: FlowNode[]; edges: {from: string; to: string; at: number; label?: string}[]}
	| {id: string; kind: 'list'; title: string; items: {text: string; at: number}[]; numbered?: boolean}
	| {id: string; kind: 'compare'; title?: string; left: {title: string; items: {text: string; at: number}[]}; right: {title: string; items: {text: string; at: number}[]}}
	| {id: string; kind: 'statement'; text: string; sub?: string; at: number}
	| {id: string; kind: 'code'; title?: string; lang?: string; lines: string[]; highlight: {line: number; at: number}[]; at: number};

export type Overlay =
	| {kind: 'redact'; from: number; to: number; box: Rect} // SCREEN source px, blurred
	| {kind: 'spotlight'; from: number; to: number; box: Rect; label?: string; dim?: number; labelSide?: 'right' | 'left' | 'top'} // box in SCREEN source px
	| {kind: 'title'; from: number; to: number; text: string; y?: number}
	| {kind: 'keyword'; from: number; to: number; text: string; y: number; accent?: boolean}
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
};
