import React from 'react';
import {Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {Video} from '@remotion/media';
import {easeOut} from './anim';
import type {Graphic, Theme} from './types';

type BrowserG = Extract<Graphic, {kind: 'browser'}>;
type MediaG = Extract<Graphic, {kind: 'media'}>;

const reveal = (frame: number, at: number, dur: number) => easeOut(Math.min(1, Math.max(0, (frame - at) / dur)));

/** A real site in a browser window: the URL types itself into the address bar, then the recording plays. */
export const BrowserWindow: React.FC<{g: BrowserG; theme: Theme; w: number; h: number; top: number; bottom: number}> = ({g, theme, w, h, top, bottom}) => {
	const frame = useCurrentFrame();
	const margin = w > 1400 ? 120 : 34;
	const bar = w > 1400 ? 64 : 58;
	const vw = g.vw ?? 16;
	const vh = g.vh ?? 10;
	// as wide as the panel allows, unless that would overflow its height
	let winW = w - 2 * margin;
	const avail = h - top - bottom - 2 * margin;
	if (winW * (vh / vw) + bar > avail) winW = (avail - bar) * (vw / vh);
	const winH = winW * (vh / vw) + bar;
	const r = reveal(frame, g.at - 2, 13);
	const url = g.url.replace(/^https?:\/\//, '').replace(/\/$/, '');
	const typed = Math.max(0, Math.min(url.length, Math.floor((frame - g.at - 5) / 1.1)));
	const caret = typed < url.length || Math.floor((frame - g.at) / 15) % 2 === 0;
	const loading = interpolate(frame - g.at - 5 - url.length * 1.1, [0, 10], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
	const fs = Math.round(bar * 0.4);
	return (
		<div
			style={{
				position: 'absolute',
				left: (w - winW) / 2,
				top: top + (h - top - bottom - winH) / 2,
				width: winW,
				height: winH,
				borderRadius: 22,
				overflow: 'hidden',
				background: '#16181D',
				border: '1px solid rgba(255,255,255,0.14)',
				boxShadow: '0 30px 80px rgba(0,0,0,0.55), 0 0 0 1px rgba(0,0,0,0.4)',
				opacity: r,
				transform: `translateY(${(1 - r) * 46}px) scale(${0.94 + 0.06 * r})`,
			}}
		>
			<div style={{height: bar, display: 'flex', alignItems: 'center', gap: 14, padding: '0 20px', background: 'linear-gradient(#24272E, #1C1F25)', borderBottom: '1px solid rgba(255,255,255,0.08)'}}>
				{['#FF5F57', '#FEBC2E', '#28C840'].map((c) => (
					<div key={c} style={{width: bar * 0.24, height: bar * 0.24, borderRadius: '50%', background: c}} />
				))}
				<div
					style={{
						flex: 1,
						marginLeft: 14,
						height: bar * 0.62,
						borderRadius: bar * 0.31,
						background: 'rgba(255,255,255,0.07)',
						display: 'flex',
						alignItems: 'center',
						gap: 10,
						padding: '0 18px',
						fontFamily: 'Inter, "Segoe UI", sans-serif',
						fontSize: fs,
						color: 'rgba(255,255,255,0.88)',
						overflow: 'hidden',
						whiteSpace: 'nowrap',
					}}
				>
					<svg width={fs * 0.8} height={fs * 0.8} viewBox="0 0 16 16" style={{flex: 'none', opacity: 0.6}}>
						<rect x="3" y="7" width="10" height="7" rx="1.5" fill="#fff" />
						<path d="M5 7V5a3 3 0 0 1 6 0v2" stroke="#fff" strokeWidth="1.6" fill="none" />
					</svg>
					<span>{url.slice(0, typed)}</span>
					<span style={{width: 2, height: fs * 1.05, marginLeft: -8, background: caret && typed < url.length + 1 && loading < 1 ? '#fff' : 'transparent'}} />
				</div>
			</div>
			<div style={{position: 'relative', width: winW, height: winH - bar, background: '#fff'}}>
				<div style={{position: 'absolute', left: 0, top: 0, height: 3, width: `${loading * 100}%`, background: theme.accent2, opacity: 1 - Math.max(0, loading - 0.8) * 5, zIndex: 2}} />
				{g.src ? (
					<div style={{position: 'absolute', inset: 0, opacity: loading}}>
						<Sequence from={Math.round(g.at + 5 + url.length * 1.1)} layout="none">
							<Video src={staticFile(g.src)} muted style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
						</Sequence>
					</div>
				) : null}
			</div>
		</div>
	);
};

/** A meme / GIF / picture dropped in: pops in with a little overshoot and a slight tilt, like a hand-placed sticker. */
export const MediaCard: React.FC<{g: MediaG; theme: Theme; w: number; h: number; top: number; bottom: number}> = ({g, theme, w, h, top, bottom}) => {
	const frame = useCurrentFrame();
	const {fps} = useVideoConfig();
	const mw = g.mw ?? 1;
	const mh = g.mh ?? 1;
	const pad = w > 1400 ? 140 : 70;
	let cw = w - 2 * pad;
	const capH = g.caption ? 90 : 0;
	const avail = h - top - bottom - 2 * pad - capH;
	if (cw * (mh / mw) > avail) cw = avail * (mw / mh);
	const ch = cw * (mh / mw);
	const pop = spring({frame: frame - g.at, fps, config: {damping: 12, stiffness: 170, mass: 0.7}});
	const tilt = (g.id.charCodeAt(g.id.length - 1) % 2 ? -1 : 1) * 1.6;
	return (
		<div
			style={{
				position: 'absolute',
				left: (w - cw) / 2,
				top: top + (h - top - bottom - ch - capH) / 2,
				width: cw,
				transform: `scale(${0.6 + 0.4 * pop}) rotate(${tilt * pop}deg)`,
				opacity: Math.min(1, (frame - g.at) / 4),
			}}
		>
			<div style={{width: cw, height: ch, borderRadius: 18, overflow: 'hidden', boxShadow: '0 24px 70px rgba(0,0,0,0.6)', border: '6px solid #fff', background: '#000'}}>
				{g.src ? (
					g.video ? (
						<Sequence from={g.at} layout="none">
							<Video src={staticFile(g.src)} muted loop style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
						</Sequence>
					) : (
						<Img src={staticFile(g.src)} style={{width: '100%', height: '100%', objectFit: 'cover', display: 'block'}} />
					)
				) : null}
			</div>
			{g.caption ? (
				<div style={{marginTop: 22, textAlign: 'center', fontFamily: theme.fontSerif ?? theme.font, fontStyle: 'italic', fontSize: 58, color: '#fff', textShadow: '0 0 18px rgba(0,0,0,0.7)'}}>{g.caption}</div>
			) : null}
		</div>
	);
};
