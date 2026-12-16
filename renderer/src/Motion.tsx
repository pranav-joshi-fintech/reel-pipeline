/**
 * Motion graphics that carry one idea each: a number that counts up, a chapter card, a bar chart, a lower third.
 * Everything is sized from the panel it is drawn in, so the same graphic works in a 9:16 split and a 16:9 frame.
 */
import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import {easeOut} from './anim';
import type {Theme} from './types';

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const reveal = (frame: number, at: number, dur = 10) => easeOut(clamp01((frame - at) / dur));
const sans = 'Inter, "Segoe UI", sans-serif';

/** "1,000" / "3.5" / "90" -> the number and how to print it (keeps separators and decimals). */
function parseNum(v: string): {n: number; decimals: number; sep: boolean} | null {
	const m = v.replace(/\s/g, '').match(/-?[\d,]*\.?\d+/);
	if (!m) return null;
	const raw = m[0];
	const n = Number(raw.replace(/,/g, ''));
	if (!isFinite(n)) return null;
	return {n, decimals: raw.includes('.') ? raw.split('.')[1].length : 0, sep: raw.includes(',') || Math.abs(n) >= 10000};
}

function fmt(x: number, decimals: number, sep: boolean): string {
	const s = x.toFixed(decimals);
	if (!sep) return s;
	const [i, d] = s.split('.');
	return i.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (d ? '.' + d : '');
}

export type StatG = {id: string; kind: 'stat'; value: string; prefix?: string; suffix?: string; label?: string; at: number; show?: number};
export type ChapterG = {id: string; kind: 'chapter'; title: string; number?: string; sub?: string; at: number};
export type ChartG = {id: string; kind: 'chart'; title?: string; unit?: string; bars: {label: string; value: number; at: number; highlight?: boolean}[]};

/** A big number that counts up from zero as it is said, with what it measures underneath. */
export const StatCard: React.FC<{g: StatG; theme: Theme; w: number; h: number}> = ({g, theme, w, h}) => {
	const frame = useCurrentFrame();
	const p = parseNum(g.value);
	const t = clamp01((frame - g.at) / 26);
	const k = 1 - Math.pow(1 - t, 3); // fast start, soft landing
	const shown = p ? g.value.replace(/-?[\d,]*\.?\d+/, fmt(p.n * k, p.decimals, p.sep)) : g.value;
	const text = `${g.prefix ?? ''}${shown}${g.suffix ?? ''}`;
	const u = Math.min(w, h * 1.25);
	const size = Math.min(u * 0.34, (w * 0.86) / (0.62 * Math.max(4, text.length)));
	const r = reveal(frame, (g.show ?? g.at) - 2, 8); // the card is up from the start; it counts on its word
	const lab = reveal(frame, g.show ?? g.at + 10, 12);
	return (
		<div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center'}}>
			<div style={{position: 'absolute', width: u * 0.9, height: u * 0.9, borderRadius: '50%', background: `radial-gradient(circle, ${theme.accent}26 0%, transparent 62%)`, opacity: r}} />
			<div
				style={{
					fontFamily: sans,
					fontWeight: 800,
					fontSize: size,
					lineHeight: 1,
					letterSpacing: '-0.04em',
					color: '#fff',
					fontVariantNumeric: 'tabular-nums',
					opacity: r,
					transform: `translateY(${(1 - r) * 30}px) scale(${0.94 + 0.06 * r})`,
				}}
			>
				{text}
			</div>
			<div style={{height: Math.max(6, size * 0.06), width: interpolate(lab, [0, 1], [0, Math.min(w * 0.5, size * 2.2)]), background: theme.accent, borderRadius: 99, margin: `${size * 0.16}px 0 ${size * 0.12}px`}} />
			{g.label ? (
				<div style={{fontFamily: theme.fontSerif ?? sans, fontStyle: 'italic', fontSize: Math.max(40, size * 0.3), color: 'rgba(255,255,255,0.88)', textAlign: 'center', padding: '0 70px', lineHeight: 1.1, opacity: lab, transform: `translateY(${(1 - lab) * 16}px)`}}>
					{g.label}
				</div>
			) : null}
		</div>
	);
};

/** A section break: the number in outline, the title rising in word by word behind a mask, a rule wiping across. */
export const ChapterCard: React.FC<{g: ChapterG; theme: Theme; w: number; h: number}> = ({g, theme, w, h}) => {
	const frame = useCurrentFrame();
	const words = g.title.split(/\s+/).filter(Boolean);
	const u = Math.min(w, h * 1.3);
	const size = Math.min(u * 0.13, (w * 0.84) / (0.5 * Math.max(8, g.title.length)) * 1.6);
	const line = reveal(frame, g.at + 2, 16);
	return (
		<div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center', padding: `0 ${w * 0.08}px`}}>
			{g.number ? (
				<div style={{fontFamily: sans, fontWeight: 800, fontSize: size * 1.5, lineHeight: 1, color: 'transparent', WebkitTextStroke: `3px ${theme.accent}`, opacity: reveal(frame, g.at - 3, 8), marginBottom: size * 0.2}}>
					{g.number}
				</div>
			) : null}
			<div style={{display: 'flex', flexWrap: 'wrap', columnGap: size * 0.28}}>
				{words.map((word, i) => {
					const r = reveal(frame, g.at + i * 3, 10);
					return (
						<span key={i} style={{display: 'inline-block', overflow: 'hidden', paddingBottom: size * 0.08}}>
							<span style={{display: 'inline-block', fontFamily: sans, fontWeight: 800, fontSize: size, lineHeight: 1.05, letterSpacing: '-0.03em', color: '#fff', transform: `translateY(${(1 - r) * 105}%)`}}>
								{word}
							</span>
						</span>
					);
				})}
			</div>
			<div style={{height: 5, width: `${line * 100}%`, maxWidth: w * 0.84, background: `linear-gradient(90deg, ${theme.accent}, transparent)`, margin: `${size * 0.3}px 0 ${size * 0.25}px`, borderRadius: 99}} />
			{g.sub ? (
				<div style={{fontFamily: theme.fontSerif ?? sans, fontStyle: 'italic', fontSize: size * 0.45, color: 'rgba(255,255,255,0.8)', opacity: reveal(frame, g.at + 12, 12)}}>{g.sub}</div>
			) : null}
		</div>
	);
};

/** Horizontal bars that grow as each is mentioned; the highlighted one (or the biggest) in the accent colour. */
export const BarChart: React.FC<{g: ChartG; theme: Theme; w: number; h: number}> = ({g, theme, w, h}) => {
	const frame = useCurrentFrame();
	const max = Math.max(...g.bars.map((b) => b.value), 1e-9);
	const hasHi = g.bars.some((b) => b.highlight);
	const n = g.bars.length;
	const pad = w * 0.08;
	const titleH = g.title ? Math.min(130, h * 0.14) : 0;
	const rowH = Math.min(170, (h * 0.8 - titleH) / Math.max(n, 1));
	const font = Math.max(32, Math.min(64, rowH * 0.4));
	const labelW = Math.min(w * 0.32, Math.max(...g.bars.map((b) => b.label.length), 4) * font * 0.56 + 20);
	const barMax = w - 2 * pad - labelW - font * 4;
	const first = Math.min(...g.bars.map((b) => b.at));
	return (
		<div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center', padding: `0 ${pad}px`}}>
			{g.title ? (
				<div style={{fontFamily: theme.fontSerif ?? sans, fontStyle: 'italic', fontSize: titleH * 0.62, color: '#fff', marginBottom: titleH * 0.35, opacity: reveal(frame, first - 4)}}>{g.title}</div>
			) : null}
			{g.bars.map((b, i) => {
				const r = reveal(frame, b.at, 18);
				const on = hasHi ? b.highlight : b.value === max;
				const p = parseNum(String(b.value));
				return (
					<div key={i} style={{display: 'flex', alignItems: 'center', height: rowH, opacity: reveal(frame, b.at - 3, 6)}}>
						<div style={{width: labelW, fontFamily: sans, fontWeight: 600, fontSize: font, color: on ? '#fff' : 'rgba(255,255,255,0.72)', textAlign: 'right', paddingRight: 24}}>{b.label}</div>
						<div style={{height: rowH * 0.62, width: Math.max(6, barMax * (b.value / max) * r), background: on ? theme.accent : 'rgba(255,255,255,0.22)', borderRadius: 12, boxShadow: on ? `0 0 30px ${theme.accent}55` : undefined}} />
						<div style={{fontFamily: sans, fontWeight: 700, fontSize: font, color: on ? theme.accent : 'rgba(255,255,255,0.8)', paddingLeft: 18, fontVariantNumeric: 'tabular-nums'}}>
							{p ? fmt(b.value * r, p.decimals, p.sep) : b.value}
							{g.unit ?? ''}
						</div>
					</div>
				);
			})}
		</div>
	);
};

/** Name / role tag, bottom-left: an accent bar wipes in, the text slides out from behind it. */
export const LowerThird: React.FC<{title: string; sub?: string; from: number; to: number; x: number; y: number; scale: number; theme: Theme}> = ({title, sub, from, to, x, y, scale, theme}) => {
	const frame = useCurrentFrame();
	if (frame < from || frame > to) return null;
	const inP = reveal(frame, from, 12);
	const out = clamp01((to - frame) / 8);
	const a = Math.min(1, out);
	const fs = 46 * scale;
	return (
		<div style={{position: 'absolute', left: x, top: y, display: 'flex', alignItems: 'stretch', opacity: a}}>
			<div style={{width: 8 * scale, background: theme.accent, borderRadius: 4, transform: `scaleY(${reveal(frame, from, 7)})`, transformOrigin: 'bottom'}} />
			<div style={{overflow: 'hidden', paddingLeft: 20 * scale}}>
				<div style={{transform: `translateX(${(inP - 1) * 105}%)`, background: 'rgba(10,12,16,0.72)', backdropFilter: 'blur(10px)', padding: `${14 * scale}px ${26 * scale}px`, borderRadius: 14 * scale}}>
					<div style={{fontFamily: sans, fontWeight: 700, fontSize: fs, color: '#fff', lineHeight: 1.1}}>{title}</div>
					{sub ? <div style={{fontFamily: theme.fontSerif ?? sans, fontStyle: 'italic', fontSize: fs * 0.72, color: 'rgba(255,255,255,0.82)', lineHeight: 1.15}}>{sub}</div> : null}
				</div>
			</div>
		</div>
	);
};
