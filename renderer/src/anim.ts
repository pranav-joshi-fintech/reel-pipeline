import {Easing, interpolate, spring} from 'remotion';
import type {CamKey, Ease, Rect} from './types';

export const easeInOut = Easing.bezier(0.65, 0, 0.35, 1);
export const easeOut = Easing.bezier(0.16, 1, 0.3, 1); // the "screen studio" curve
export const easeIn = Easing.bezier(0.5, 0, 0.75, 0);

export function ease(kind: Ease | undefined, p: number, fps: number, durFrames: number): number {
	if (p <= 0) return 0;
	if (p >= 1 || kind === 'cut') return 1;
	if (kind === 'out') return easeOut(p);
	if (kind === 'spring') {
		// critically damped: no overshoot on the camera
		return spring({frame: p * durFrames, fps, config: {damping: 200, stiffness: 120, mass: 1}, durationInFrames: durFrames});
	}
	return easeInOut(p);
}

export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

export function lerpRect(a: Rect, b: Rect, t: number): Rect {
	return {x: lerp(a.x, b.x, t), y: lerp(a.y, b.y, t), w: lerp(a.w, b.w, t), h: lerp(a.h, b.h, t)};
}

/** Camera state at frame f: each key starts a move at k.f from wherever the camera was, lasting k.dur frames. */
export function cameraAt(keys: CamKey[], f: number, fps: number): {cx: number; cy: number; s: number} {
	if (!keys.length) return {cx: 0, cy: 0, s: 1};
	// a move that starts before the previous one finished starts from where the camera really is
	let start = {cx: keys[0].cx, cy: keys[0].cy, s: keys[0].s};
	let i = 0;
	while (i + 1 < keys.length && keys[i + 1].f <= f) {
		start = step(start, keys[i], keys[i + 1].f, fps);
		i++;
	}
	return keys[i].f > f ? start : step(start, keys[i], f, fps);
}

function step(from: {cx: number; cy: number; s: number}, k: CamKey, f: number, fps: number) {
	const dur = Math.max(1, k.dur);
	const t = k.dur <= 0 ? 1 : ease(k.ease, (f - k.f) / dur, fps, dur);
	if (t >= 1) return {cx: k.cx, cy: k.cy, s: k.s};
	// zoom in log space so the apparent speed is even
	return {cx: lerp(from.cx, k.cx, t), cy: lerp(from.cy, k.cy, t), s: Math.exp(lerp(Math.log(from.s), Math.log(k.s), t))};
}

export const fadeInOut = (f: number, from: number, to: number, inF = 6, outF = 5) =>
	interpolate(f, [from, from + inF, to - outF, to], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
