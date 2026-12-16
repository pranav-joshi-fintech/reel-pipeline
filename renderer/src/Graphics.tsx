import React from 'react';
import {useCurrentFrame} from 'remotion';
import {evolvePath} from '@remotion/paths';
import {easeOut} from './anim';
import type {Graphic, Theme} from './types';
import {BrowserWindow, MediaCard} from './Media';
import {BarChart, ChapterCard, StatCard} from './Motion';

const reveal = (frame: number, at: number, dur = 9) => easeOut(Math.min(1, Math.max(0, (frame - at) / dur)));

const Backdrop: React.FC<{theme: Theme; children: React.ReactNode; opacity: number}> = ({theme, children, opacity}) => (
	<div
		style={{
			position: 'absolute',
			inset: 0,
			opacity,
			background: `radial-gradient(ellipse at 50% 0%, ${theme.accent}22 0%, transparent 55%), radial-gradient(circle at 1px 1px, rgba(255,255,255,0.06) 1.5px, transparent 0) 0 0/36px 36px, #0D1016`,
			overflow: 'hidden',
		}}
	>
		{children}
	</div>
);

const Title: React.FC<{text?: string; theme: Theme; frame: number; at: number}> = ({text, theme, frame, at}) =>
	text ? (
		<div
			style={{
				fontFamily: theme.captionStyle !== 'bold' && theme.fontSerif ? theme.fontSerif : theme.font,
				fontSize: theme.captionStyle !== 'bold' && theme.fontSerif ? 76 : 60,
				color: '#fff',
				textAlign: 'center',
				padding: '0 60px',
				lineHeight: 1.1,
				opacity: reveal(frame, at - 4),
				transform: `translateY(${(1 - reveal(frame, at - 4)) * 20}px)`,
			}}
		>
			{text}
		</div>
	) : null;

export const GraphicView: React.FC<{g: Graphic; theme: Theme; w: number; h: number; opacity: number}> = ({g, theme, w, h: panelH, opacity}) => {
	let h = panelH;
	const frame = useCurrentFrame();
	// full-height graphics keep clear of the hook/top UI and of the caption + platform UI band at the bottom
	const T = h > 1500 ? 210 : 0;
	// portrait full height: hook band + caption/platform band; landscape full frame: the caption band at the bottom
	const B = h > 1500 ? 560 : h > 1000 && w > 1300 ? 230 : 0; // landscape (full or split column): clear the captions
	const area: React.CSSProperties = {position: 'absolute', left: 0, right: 0, top: T, bottom: B};
	const body = {fontFamily: theme.captionStyle !== 'bold' ? 'Inter, "Segoe UI", sans-serif' : '"Segoe UI", system-ui, sans-serif', fontWeight: 600 as const};
	if (g.kind === 'browser' || g.kind === 'media') {
		return (
			<Backdrop theme={theme} opacity={opacity}>
				{g.kind === 'browser' ? (
					<BrowserWindow g={g} theme={theme} w={w} h={h} top={T} bottom={B} />
				) : (
					<MediaCard g={g} theme={theme} w={w} h={h} top={T} bottom={B} />
				)}
			</Backdrop>
		);
	}
	if (g.kind === 'stat' || g.kind === 'chapter' || g.kind === 'chart') {
		const inner = h - T - B;
		return (
			<Backdrop theme={theme} opacity={opacity}>
				<div style={{position: 'absolute', left: 0, right: 0, top: T, height: inner}}>
					{g.kind === 'stat' ? <StatCard g={g} theme={theme} w={w} h={inner} /> : g.kind === 'chapter' ? <ChapterCard g={g} theme={theme} w={w} h={inner} /> : <BarChart g={g} theme={theme} w={w} h={inner} />}
				</div>
			</Backdrop>
		);
	}
	if (g.kind === 'statement') {
		const r = reveal(frame, g.at, 10);
		return (
			<Backdrop theme={theme} opacity={opacity}>
				<div style={{...area, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '0 80px', gap: 26}}>
					<div style={{fontFamily: theme.font, fontSize: g.text.length > 40 ? 76 : 96, color: '#fff', textAlign: 'center', lineHeight: 1.08, opacity: r, transform: `scale(${0.92 + 0.08 * r})`}}>
						{g.text}
					</div>
					{g.sub ? <div style={{...body, fontSize: 44, color: theme.accent, textAlign: 'center', opacity: reveal(frame, g.at + 8)}}>{g.sub}</div> : null}
				</div>
			</Backdrop>
		);
	}
	if (g.kind === 'list') {
		const first = Math.min(...g.items.map((i) => i.at));
		return (
			<Backdrop theme={theme} opacity={opacity}>
				<div style={{...area, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 34, padding: '0 70px'}}>
					<Title text={g.title} theme={theme} frame={frame} at={first} />
					{g.items.map((it, i) => {
						const r = reveal(frame, it.at);
						return (
							<div key={i} style={{display: 'flex', alignItems: 'center', gap: 28, opacity: r, transform: `translateX(${(1 - r) * -40}px)`, background: '#181D27', border: '2px solid rgba(255,255,255,0.08)', borderRadius: 26, padding: '26px 30px'}}>
								<div style={{flex: 'none', width: 76, height: 76, borderRadius: 38, background: theme.accent, color: '#111', fontFamily: theme.font, fontSize: 42, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
									{g.numbered === false ? '✓' : i + 1}
								</div>
								<div style={{...body, fontSize: g.items.length > 4 ? 46 : 56, color: '#fff', lineHeight: 1.15}}>{it.text}</div>
							</div>
						);
					})}
				</div>
			</Backdrop>
		);
	}
	if (g.kind === 'compare') {
		const all = [...g.left.items, ...g.right.items].map((i) => i.text);
		const codey = all.some((t) => /[=()\[\]{}]|\*\*|=>/.test(t));
		const longest = Math.max(...all.map((t) => t.length), 1);
		const stacked = codey || longest > 18; // code or long items: one side above the other, full width
		const colW = (stacked ? w - 100 : (w - 100 - 26) / 2) - 44;
		const itemFont = Math.max(34, Math.min(54, Math.floor(colW / (longest * (codey ? 0.6 : 0.52)))));
		const itemStyle = codey ? {fontFamily: '"Cascadia Code", Consolas, monospace', fontWeight: 500 as const, whiteSpace: 'pre-wrap' as const} : body;
		const col = (c: {title: string; items: {text: string; at: number}[]}, color: string) => (
			<div style={{flex: 1, display: 'flex', flexDirection: 'column', gap: 18}}>
				<div style={{fontFamily: theme.font, fontSize: 48, color, textAlign: stacked ? 'left' : 'center', opacity: reveal(frame, Math.min(...c.items.map((i) => i.at)) - 4)}}>{c.title}</div>
				{c.items.map((it, i) => {
					const r = reveal(frame, it.at);
					return (
						<div key={i} style={{...itemStyle, fontSize: itemFont, color: '#fff', overflowWrap: 'anywhere', background: '#181D27', border: `2px solid ${color}55`, borderRadius: 22, padding: '20px 22px', opacity: r, transform: `translateY(${(1 - r) * 24}px)`, lineHeight: 1.15}}>
							{it.text}
						</div>
					);
				})}
			</div>
		);
		const first = Math.min(...g.left.items.map((i) => i.at), ...g.right.items.map((i) => i.at));
		return (
			<Backdrop theme={theme} opacity={opacity}>
				<div style={{...area, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 40, padding: '0 50px'}}>
					<Title text={g.title} theme={theme} frame={frame} at={first} />
					<div style={{display: 'flex', flexDirection: stacked ? 'column' : 'row', gap: stacked ? 44 : 26}}>
						{col(g.left, '#FF6B6B')}
						{col(g.right, theme.accent2)}
					</div>
				</div>
			</Backdrop>
		);
	}
	if (g.kind === 'code') {
		const r = reveal(frame, g.at, 10);
		// never below phone-legible size: long lines wrap (with a hanging indent) instead of shrinking the whole card
		const fit = Math.floor((w - 160) / (0.56 * Math.max(...g.lines.map((l) => l.length), 10)));
		const fs = Math.max(34, Math.min(58, fit, Math.floor((h - T - B - 260) / (1.45 * g.lines.length))));
		const active = [...g.highlight].reverse().find((hl) => frame >= hl.at);
		return (
			<Backdrop theme={theme} opacity={opacity}>
				<div style={{...area, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 30, padding: '0 50px'}}>
					<Title text={g.title} theme={theme} frame={frame} at={g.at} />
					<div style={{background: '#14181F', border: '2px solid rgba(255,255,255,0.08)', borderRadius: 26, padding: '28px 0', opacity: r, transform: `translateY(${(1 - r) * 30}px)`, boxShadow: '0 30px 80px rgba(0,0,0,0.5)'}}>
						{g.lines.map((l, i) => {
							const on = active && active.line === i + 1;
							return (
								<div key={i} style={{fontFamily: 'Consolas, "Cascadia Mono", monospace', fontSize: fs, lineHeight: 1.45, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', paddingLeft: 34 + fs * 1.1, textIndent: -fs * 1.1, color: on ? '#fff' : active ? 'rgba(220,225,235,0.45)' : '#DCE1EB', background: on ? `${theme.accent}33` : 'transparent', borderLeft: on ? `8px solid ${theme.accent}` : '8px solid transparent', paddingRight: 34}}>
									{l || ' '}
								</div>
							);
						})}
					</div>
				</div>
			</Backdrop>
		);
	}
	// flow diagram
	const n = g.nodes.length;
	const fullH = h;
	h = h - T - B;
	const down = g.direction !== 'right' || n > 3;
	const titleH = g.title ? 130 : 0;
	const pos: Record<string, {x: number; y: number; w: number; h: number}> = {};
	if (down) {
		const nh = Math.min(150, (h - titleH - 120) / (n * 1.55));
		const gap = Math.min(110, (h - titleH - 80 - n * nh) / Math.max(1, n - 1));
		const total = n * nh + (n - 1) * gap;
		const y0 = titleH + (h - titleH - total) / 2;
		g.nodes.forEach((nd, i) => (pos[nd.id] = {x: 110, y: T + y0 + i * (nh + gap), w: w - 220, h: nh}));
	} else {
		const nw = (w - 120 - (n - 1) * 70) / n;
		const nh = 260;
		const y0 = titleH + (h - titleH - nh) / 2;
		g.nodes.forEach((nd, i) => (pos[nd.id] = {x: 60 + i * (nw + 70), y: T + y0, w: nw, h: nh}));
	}
	const first = Math.min(...g.nodes.map((x) => x.at));
	return (
		<Backdrop theme={theme} opacity={opacity}>
			{g.title ? (
				<div style={{position: 'absolute', top: T + 50, left: 0, right: 0}}>
					<Title text={g.title} theme={theme} frame={frame} at={first} />
				</div>
			) : null}
			<svg width={w} height={fullH} style={{position: 'absolute', left: 0, top: 0}}>
				<defs>
					<marker id="ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
						<path d="M 0 0 L 10 5 L 0 10 z" fill={theme.accent} />
					</marker>
				</defs>
				{g.edges.map((e, i) => {
					const a = pos[e.from];
					const b = pos[e.to];
					if (!a || !b) return null;
					const p = down
						? `M ${a.x + a.w / 2} ${a.y + a.h + 8} L ${b.x + b.w / 2} ${b.y - 14}`
						: `M ${a.x + a.w + 8} ${a.y + a.h / 2} L ${b.x - 14} ${b.y + b.h / 2}`;
					const prog = reveal(frame, e.at, 10);
					if (prog <= 0) return null;
					const ev = evolvePath(prog, p);
					return <path key={i} d={p} stroke={theme.accent} strokeWidth={7} fill="none" strokeLinecap="round" strokeDasharray={ev.strokeDasharray} strokeDashoffset={ev.strokeDashoffset} markerEnd={prog > 0.9 ? 'url(#ah)' : undefined} />;
				})}
			</svg>
			{g.nodes.map((nd) => {
				const b = pos[nd.id];
				const r = reveal(frame, nd.at);
				return (
					<div
						key={nd.id}
						style={{
							position: 'absolute',
							left: b.x,
							top: b.y,
							width: b.w,
							height: b.h,
							borderRadius: 28,
							background: '#181D27',
							border: `3px solid ${r > 0.5 ? theme.accent : 'rgba(255,255,255,0.1)'}`,
							display: 'flex',
							alignItems: 'center',
							justifyContent: 'center',
							gap: 18,
							opacity: r,
							transform: `scale(${0.85 + 0.15 * r})`,
							boxShadow: `0 20px 50px rgba(0,0,0,0.45), 0 0 40px ${theme.accent}${r > 0.5 ? '22' : '00'}`,
						}}
					>
						{nd.icon ? <span style={{fontSize: Math.min(64, b.h * 0.45)}}>{nd.icon}</span> : null}
						<span style={{...body, fontSize: Math.min(54, b.h * 0.36, (b.w - 60) / Math.max(6, nd.label.length * 0.55)), color: '#fff', textAlign: 'center', lineHeight: 1.1, padding: '0 20px'}}>{nd.label}</span>
					</div>
				);
			})}
		</Backdrop>
	);
};
