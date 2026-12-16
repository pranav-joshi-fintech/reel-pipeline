import React from 'react';
import {AbsoluteFill, Sequence, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Video} from '@remotion/media';
import {cameraAt} from './anim';
import {layoutAt} from './layout';
import type {Camera, Rect, RenderProps} from './types';
import {Captions} from './Captions';
import {GraphicView} from './Graphics';
import {OutputOverlays, SourceOverlays} from './Overlays';

/** Clamp the camera so the panel never shows anything outside `bounds`, and never zooms out past "cover". */
export function solveCamera(cam: Camera, panel: Rect, f: number, fps: number, punch = 1) {
	const raw = cameraAt(cam.keys, f, fps);
	const b = cam.bounds;
	const cover = Math.max(panel.w / b.w, panel.h / b.h);
	const s = Math.max(raw.s * punch, cover);
	const hw = panel.w / (2 * s);
	const hh = panel.h / (2 * s);
	const cx = Math.min(Math.max(raw.cx, b.x + hw), b.x + b.w - hw);
	const cy = Math.min(Math.max(raw.cy, b.y + hh), b.y + b.h - hh);
	return {cx, cy, s};
}

/** Shallow depth of field without a segmentation model: everything but a feathered head-and-torso shape that follows
 * the face track is seen through a blur. Drawn in source pixels, so it moves and scales with the camera. */
const BackgroundBlur: React.FC<{blur: NonNullable<Camera['blur']>; frame: number; src: {width: number; height: number}}> = ({blur, frame, src}) => {
	const tr = blur.track;
	if (!tr.length) return null;
	let i = 0;
	while (i + 1 < tr.length && tr[i + 1].f <= frame) i++;
	const a = tr[i];
	const b = tr[i + 1] ?? a;
	const u = b.f > a.f ? Math.min(1, Math.max(0, (frame - a.f) / (b.f - a.f))) : 0;
	const L = (k: 'x' | 'y' | 'w' | 'h') => a[k] + (b[k] - a[k]) * u;
	const x = L('x');
	const y = L('y');
	const w = L('w');
	const h = L('h');
	const pad = blur.px * 3;
	const X = x + pad;
	const Y = y + pad;
	// hole = head (an ellipse a bit larger than the face box, hair included) + torso (a wide ellipse below it)
	const head = `radial-gradient(ellipse ${w * 0.86}px ${h * 0.95}px at ${X}px ${Y - h * 0.08}px, transparent 72%, #000 100%)`;
	const torso = `radial-gradient(ellipse ${w * 1.85}px ${h * 2.3}px at ${X}px ${Y + h * 2.35}px, transparent 74%, #000 100%)`;
	return (
		<div
			style={{
				position: 'absolute',
				left: -pad,
				top: -pad,
				width: src.width + 2 * pad,
				height: src.height + 2 * pad,
				backdropFilter: `blur(${blur.px}px) saturate(1.05)`,
				WebkitMaskImage: `${head}, ${torso}`,
				maskImage: `${head}, ${torso}`,
				WebkitMaskComposite: 'source-in',
				maskComposite: 'intersect',
			}}
		/>
	);
};

const CameraView: React.FC<{
	props: RenderProps;
	cam: Camera;
	panel: Rect;
	radius: number;
	opacity: number;
	punch: number;
	overlays?: boolean;
}> = ({props, cam, panel, radius, opacity, punch, overlays}) => {
	const frame = useCurrentFrame();
	const {fps} = useVideoConfig();
	if (panel.w < 2 || panel.h < 2 || opacity <= 0.001) return null;
	const src = props.sources[cam.source];
	const {cx, cy, s} = solveCamera(cam, panel, frame, fps, punch);
	return (
		<div
			style={{
				position: 'absolute',
				left: panel.x,
				top: panel.y,
				width: panel.w,
				height: panel.h,
				overflow: 'hidden',
				borderRadius: radius,
				opacity,
				boxShadow: radius ? '0 12px 40px rgba(0,0,0,0.45)' : undefined,
				border: radius ? '5px solid rgba(255,255,255,0.92)' : undefined,
				background: '#000',
			}}
		>
			<div
				style={{
					position: 'absolute',
					left: 0,
					top: 0,
					width: src.width,
					height: src.height,
					transformOrigin: '0 0',
					transform: `translate(${panel.w / 2 - cx * s}px, ${panel.h / 2 - cy * s}px) scale(${s})`,
				}}
			>
				{props.segments.map((seg, i) => (
					<Sequence key={i} from={seg.from} durationInFrames={seg.to - seg.from} layout="none">
						<Video
							src={staticFile(src.src)}
							trimBefore={Math.max(0, Math.round((seg.starts[cam.source] ?? 0) * fps))}
							muted
							style={{position: 'absolute', left: 0, top: 0, width: src.width, height: src.height}}
						/>
					</Sequence>
				))}
				{cam.blur ? <BackgroundBlur blur={cam.blur} frame={frame} src={src} /> : null}
				{(cam.masks ?? []).map((m, i) => (
					<div key={i} style={{position: 'absolute', left: m.x, top: m.y, width: m.w, height: m.h, background: m.color}} />
				))}
				{overlays ? <SourceOverlays overlays={props.overlays} scale={s} theme={props.theme} /> : null}
			</div>
		</div>
	);
};

export const Reel: React.FC<RenderProps> = (props) => {
	const frame = useCurrentFrame();
	const {fps} = useVideoConfig();
	const p = layoutAt(props.layouts, frame, fps, props.splitTop, props.panels);
	const seg = props.segments.find((s) => frame >= s.from && frame < s.to) ?? props.segments[props.segments.length - 1];
	const graphics = Object.fromEntries(props.graphics.map((g) => [g.id, g]));
	const g = p.graphic ? graphics[p.graphic] : undefined;
	const pg = p.prevGraphic ? graphics[p.prevGraphic] : undefined;
	return (
		<AbsoluteFill style={{background: props.theme.bg}}>
			{props.screen ? (
				<CameraView props={props} cam={props.screen} panel={p.content} radius={0} opacity={p.contentOpacity * (1 - p.graphicAmount)} punch={1} overlays />
			) : null}
			{p.graphicAmount > 0 && p.content.h > 2 ? (
				<div style={{position: 'absolute', left: p.content.x, top: p.content.y, width: p.content.w, height: p.content.h, overflow: 'hidden', opacity: p.contentOpacity * p.graphicAmount}}>
					{pg && p.graphicMix < 1 ? <GraphicView g={pg} theme={props.theme} w={p.content.w} h={p.content.h} opacity={1 - p.graphicMix} /> : null}
					{g ? <GraphicView g={g} theme={props.theme} w={p.content.w} h={p.content.h} opacity={p.graphicMix} /> : null}
				</div>
			) : null}
			{props.face ? (
				<CameraView props={props} cam={props.face} panel={p.face} radius={p.faceRadius} opacity={p.faceOpacity} punch={seg?.punch ?? 1} />
			) : null}
			{p.content.h > 4 && p.face.h > 4 && p.content.w > 4 && p.face.w > 4 && p.faceRadius === 0 ? <Seam a={p.content} b={p.face} /> : null}
			<OutputOverlays overlays={props.overlays} theme={props.theme} />
			<Captions pages={props.captions} theme={props.theme} />
		</AbsoluteFill>
	);
};

/** The dark line where two panels meet: horizontal when stacked (portrait), vertical side by side (landscape). */
const Seam: React.FC<{a: Rect; b: Rect}> = ({a, b}) => {
	const sideBySide = Math.abs(a.y - b.y) < 2 && Math.abs(a.h - b.h) < 2;
	if (sideBySide) {
		const x = a.x < b.x ? a.x + a.w : b.x + b.w;
		return <div style={{position: 'absolute', top: Math.min(a.y, b.y), left: x - 2, height: Math.max(a.h, b.h), width: 4, background: 'rgba(0,0,0,0.85)'}} />;
	}
	const y = a.y < b.y ? a.y + a.h : b.y + b.h;
	return <div style={{position: 'absolute', left: Math.min(a.x, b.x), top: y - 2, width: Math.max(a.w, b.w), height: 4, background: 'rgba(0,0,0,0.85)'}} />;
};
