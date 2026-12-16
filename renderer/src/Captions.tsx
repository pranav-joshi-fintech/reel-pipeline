import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import {easeOut} from './anim';
import type {CapPage, CapWord, Theme} from './types';

const SHADOW = '0 0 22px rgba(0,0,0,0.6), 0 0 8px rgba(0,0,0,0.45), 0 2px 3px rgba(0,0,0,0.5)'; // reads on light editors too

/**
 * Captions are edited per beat (see CapPage.mode), not chopped at a fixed word count:
 * phrase = a few words at a time, word = one word alone and big, hold = the whole line builds and stays,
 * stack = text keeps piling up until it fills its region (the screen darkens as it fills).
 */
export const Captions: React.FC<{pages: CapPage[]; theme: Theme}> = ({pages, theme}) => {
	const frame = useCurrentFrame();
	const page = pages.find((p) => frame >= p.from && frame < p.to);
	if (!page) return null;
	if (theme.captionStyle === 'bold') return <BoldPage page={page} theme={theme} frame={frame} />;
	const mode = page.mode ?? 'phrase';
	if (mode === 'stack') return <StackPage page={page} theme={theme} frame={frame} />;
	if (mode === 'hold') return <HoldPage page={page} theme={theme} frame={frame} />;
	return <PhrasePage page={page} theme={theme} frame={frame} big={mode === 'word'} />;
};

type P = {page: CapPage; theme: Theme; frame: number};

const wordStyle = (w: CapWord, theme: Theme, size: number): React.CSSProperties => {
	const serif = w.key && theme.fontSerif;
	const aside = w.tone === 'aside';
	return {
		display: 'inline-block',
		color: '#FFFFFF',
		fontFamily: serif ? theme.fontSerif : undefined,
		fontStyle: serif ? 'italic' : undefined,
		fontWeight: serif ? 400 : aside ? 500 : undefined,
		fontSize: serif ? size * 1.18 : aside ? size * 0.7 : size,
		letterSpacing: serif ? '0' : undefined,
		textShadow: SHADOW,
	};
};

const box = (theme: Theme, size: number, align: 'center' | 'left' = 'center'): React.CSSProperties => ({
	display: 'flex',
	flexWrap: 'wrap',
	justifyContent: align === 'left' ? 'flex-start' : 'center',
	alignItems: 'baseline',
	columnGap: size * 0.24,
	rowGap: 0,
	fontFamily: theme.font,
	fontWeight: 600,
	fontSize: size,
	letterSpacing: '-0.01em',
	lineHeight: 1.12,
	textAlign: align,
	textTransform: theme.captionUpper ? 'uppercase' : 'none',
});

/** Captions over a light or busy screen (landscape) sit on a soft dark plate that hugs the line. */
const Plated: React.FC<{on?: boolean; theme: Theme; size: number; align?: 'center' | 'left'; children: React.ReactNode}> = ({on, theme, size, align, children}) =>
	on ? (
		<div style={{display: 'flex', justifyContent: 'center'}}>
			<div style={{...box(theme, size, align), background: 'rgba(10,12,16,0.68)', borderRadius: size * 0.28, padding: `${size * 0.12}px ${size * 0.38}px ${size * 0.2}px`, maxWidth: '100%'}}>{children}</div>
		</div>
	) : (
		<>{children}</>
	);

const PhrasePage: React.FC<P & {big: boolean}> = ({page, theme, frame, big}) => {
	const local = frame - page.from;
	const enter = easeOut(Math.min(1, local / (big ? 4 : 5)));
	const size = page.size ?? theme.captionSize * (big ? 1.55 : 1);
	return (
		<div
			style={{
				position: 'absolute',
				left: (page.x ?? 60) + 10,
				width: (page.w ?? 960) - 20,
				top: page.y,
				// a lone word snaps in from slightly large (a beat); phrases rise softly
				transform: big ? `translateY(-50%) scale(${1.14 - 0.14 * enter})` : `translateY(calc(-50% + ${(1 - enter) * 14}px))`,
				opacity: enter,
				...(page.plate ? {} : box(theme, size)),
			}}
		>
			<Plated on={page.plate} theme={theme} size={size}>
				{page.words.map((w, i) => (
					<span key={i} style={{...wordStyle(w, theme, size), opacity: frame >= w.from || i === 0 ? (w.tone === 'aside' ? 0.72 : 1) : 0.5}}>
						{w.text}
					</span>
				))}
			</Plated>
		</div>
	);
};

/** Words appear as they are spoken and stay: the space is reserved up front so the line never reflows. */
const HoldPage: React.FC<P> = ({page, theme, frame}) => {
	const size = page.size ?? theme.captionSize * 1.12;
	const exit = interpolate(frame, [page.to - 4, page.to], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
	return (
		<div style={{position: 'absolute', left: page.x ?? 60, width: page.w ?? 960, top: page.y, transform: 'translateY(-50%)', opacity: exit, ...(page.plate ? {} : box(theme, size, page.align))}}>
			<Plated on={page.plate} theme={theme} size={size} align={page.align}>
			{page.words.map((w, i) => {
				const p = easeOut(Math.min(1, Math.max(0, (frame - w.from + 1) / 5)));
				return (
					<span key={i} style={{...wordStyle(w, theme, size), opacity: p * (w.tone === 'aside' ? 0.72 : 1), transform: `translateY(${(1 - p) * 18}px)`}}>
						{w.text}
					</span>
				);
			})}
			</Plated>
		</div>
	);
};

/** Text piles up through the region; older words fade back so the newest reads; the frame darkens as it fills. */
const StackPage: React.FC<P> = ({page, theme, frame}) => {
	const r = page.region ?? {x: 80, y: 300, w: 920, h: 1200};
	const size = page.size ?? theme.captionSize;
	const spoken = page.words.filter((w) => frame >= w.from).length;
	const fill = spoken / Math.max(1, page.words.length);
	const enter = easeOut(Math.min(1, (frame - page.from) / 6));
	return (
		<>
			<div style={{position: 'absolute', inset: 0, background: `rgba(8,9,12,${(0.18 + 0.5 * fill) * enter})`}} />
			<div style={{position: 'absolute', left: r.x, top: r.y, width: r.w, height: r.h, alignContent: 'flex-start', ...box(theme, size, page.align ?? 'left')}}>
				{page.words.map((w, i) => {
					const age = frame - w.from;
					const p = easeOut(Math.min(1, Math.max(0, (age + 1) / 4)));
					const dim = interpolate(age, [24, 50], [1, 0.5], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
					return (
						<span key={i} style={{...wordStyle(w, theme, size), opacity: p * dim * (w.tone === 'aside' ? 0.75 : 1), transform: `translateY(${(1 - p) * 12}px)`}}>
							{w.text}
						</span>
					);
				})}
			</div>
		</>
	);
};

/** The outlined, coloured-active-word look (meme / high energy). */
const BoldPage: React.FC<P> = ({page, theme, frame}) => {
	const local = frame - page.from;
	const enter = easeOut(Math.min(1, local / 5));
	const size = page.size ?? theme.captionSize * (page.mode === 'word' ? 1.4 : 1);
	return (
		<div
			style={{
				position: 'absolute',
				left: (page.x ?? 60) + 10,
				width: (page.w ?? 960) - 20,
				top: page.y,
				transform: `translateY(-50%) scale(${interpolate(enter, [0, 1], [0.86, 1])})`,
				opacity: Math.min(1, local / 2 + 0.25),
				...box(theme, size),
				fontWeight: 400,
				letterSpacing: undefined,
			}}
		>
			{page.words.map((w, i) => {
				const active = frame >= w.from && frame < w.to;
				const pop = active ? easeOut(Math.min(1, (frame - w.from) / 3)) : 0;
				const color = active ? theme.accent : w.key ? theme.accent2 : '#FFFFFF';
				return (
					<span
						key={i}
						style={{
							color,
							opacity: frame >= w.from || i === 0 ? 1 : 0.92,
							display: 'inline-block',
							transform: `scale(${1 + 0.06 * pop})`,
							WebkitTextStroke: `${Math.round(size * 0.12)}px #000`,
							paintOrder: 'stroke fill',
							textShadow: '0 6px 18px rgba(0,0,0,0.55)',
						}}
					>
						{w.text}
					</span>
				);
			})}
		</div>
	);
};
