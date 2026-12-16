import {ease, lerp, lerpRect} from './anim';
import type {LayoutKey, LayoutName, PanelSet, Rect} from './types';

export type Panels = {
	content: Rect; // screen recording or graphic
	face: Rect;
	faceRadius: number; // px, for the pip bubble
	contentOpacity: number;
	faceOpacity: number;
	graphic?: string;
	prevGraphic?: string;
	graphicMix: number; // 0..1, crossfade from prevGraphic to graphic
	graphicAmount: number; // 0 = screen recording in the content panel, 1 = graphic
};

const W = 1080;
const H = 1920;

export function panelsFor(layout: LayoutName, splitTop: number, faceOn: 'top' | 'bottom' = 'bottom', table?: Record<string, PanelSet>): Omit<Panels, 'graphicMix' | 'graphicAmount'> {
	if (table && table[layout]) return table[layout];
	const full = {x: 0, y: 0, w: W, h: H};
	const top = {x: 0, y: 0, w: W, h: splitTop};
	const bottom = {x: 0, y: splitTop, w: W, h: H - splitTop};
	switch (layout) {
		case 'face':
			// content collapses into the top edge so the morph back reads as "pulling up"
			return {content: {x: 0, y: 0, w: W, h: 0}, face: full, faceRadius: 0, contentOpacity: 0, faceOpacity: 1};
		case 'screen':
		case 'graphic':
			return {content: full, face: {x: 0, y: H, w: W, h: 0}, faceRadius: 0, contentOpacity: 1, faceOpacity: 0};
		case 'pip': {
			const d = 330;
			return {content: full, face: {x: W - 120 - d, y: 230, w: d, h: d}, faceRadius: d / 2, contentOpacity: 1, faceOpacity: 1};
		}
		case 'split':
		case 'splitgraphic':
		default:
			if (faceOn === 'top') {
				const t = {x: 0, y: 0, w: W, h: H - splitTop};
				const b = {x: 0, y: H - splitTop, w: W, h: splitTop};
				return {content: b, face: t, faceRadius: 0, contentOpacity: 1, faceOpacity: 1};
			}
			return {content: top, face: bottom, faceRadius: 0, contentOpacity: 1, faceOpacity: 1};
	}
}

export function layoutAt(keys: LayoutKey[], f: number, fps: number, splitTop: number, table?: Record<string, PanelSet>): Panels {
	let i = 0;
	while (i + 1 < keys.length && keys[i + 1].f <= f) i++;
	const k = keys[i];
	const cur = panelsFor(k.layout, splitTop, k.faceOn, table);
	const prevK = i > 0 ? keys[i - 1] : undefined;
	const ga = (l: LayoutName) => (l === 'graphic' || l === 'splitgraphic' ? 1 : 0);
	if (!prevK || k.dur <= 0 || f >= k.f + k.dur) {
		return {...cur, graphic: k.graphic, graphicMix: 1, graphicAmount: ga(k.layout)};
	}
	const prev = panelsFor(prevK.layout, splitTop, prevK.faceOn, table);
	const t = ease('inout', (f - k.f) / k.dur, fps, k.dur);
	return {
		content: lerpRect(prev.content, cur.content, t),
		face: lerpRect(prev.face, cur.face, t),
		faceRadius: lerp(prev.faceRadius, cur.faceRadius, t),
		contentOpacity: lerp(prev.contentOpacity, cur.contentOpacity, t),
		faceOpacity: lerp(prev.faceOpacity, cur.faceOpacity, t),
		graphic: k.graphic ?? prevK.graphic,
		prevGraphic: prevK.graphic,
		graphicMix: prevK.graphic !== k.graphic ? t : 1,
		graphicAmount: k.layout === 'face' ? ga(prevK.layout) : prevK.layout === 'face' ? ga(k.layout) : lerp(ga(prevK.layout), ga(k.layout), t),
	};
}
