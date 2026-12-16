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
	const p = layoutAt(props.layouts, frame, fps, props.splitTop);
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
			{p.content.h > 4 && p.face.h > 4 && p.faceRadius === 0 ? <Seam y={Math.max(p.content.y + p.content.h, p.face.y)} theme={props.theme} /> : null}
			<OutputOverlays overlays={props.overlays} theme={props.theme} />
			<Captions pages={props.captions} theme={props.theme} />
		</AbsoluteFill>
	);
};

const Seam: React.FC<{y: number; theme: RenderProps['theme']}> = ({y}) => (
	<div style={{position: 'absolute', left: 0, top: y - 2, width: 1080, height: 4, background: 'rgba(0,0,0,0.85)'}} />
);
