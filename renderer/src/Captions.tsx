import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import {easeOut} from './anim';
import type {CapPage, Theme} from './types';

export const Captions: React.FC<{pages: CapPage[]; theme: Theme}> = ({pages, theme}) => {
	const frame = useCurrentFrame();
	const page = pages.find((p) => frame >= p.from && frame < p.to);
	if (!page) return null;
	const local = frame - page.from;
	const enter = easeOut(Math.min(1, local / 5));
	const clean = theme.captionStyle !== 'bold';
	const size = theme.captionSize;
	return (
		<div
			style={{
				position: 'absolute',
				left: 70,
				width: 940,
				top: page.y,
				transform: clean ? `translateY(calc(-50% + ${(1 - enter) * 14}px))` : `translateY(-50%) scale(${interpolate(enter, [0, 1], [0.86, 1])})`,
				opacity: clean ? enter : Math.min(1, local / 2 + 0.25),
				display: 'flex',
				flexWrap: 'wrap',
				justifyContent: 'center',
				alignItems: 'baseline',
				columnGap: size * (clean ? 0.24 : 0.26),
				rowGap: 0,
				fontFamily: theme.font,
				fontWeight: clean ? 600 : 400,
				fontSize: size,
				letterSpacing: clean ? '-0.01em' : undefined,
				lineHeight: 1.12,
				textAlign: 'center',
				textTransform: theme.captionUpper ? 'uppercase' : 'none',
			}}
		>
			{page.words.map((w, i) => {
				const active = frame >= w.from && frame < w.to;
				const spoken = frame >= w.from;
				if (clean) {
					// white throughout; key words switch to the serif italic; words not yet spoken wait at half strength
					const serif = w.key && theme.fontSerif;
					return (
						<span
							key={i}
							style={{
								color: '#FFFFFF',
								opacity: spoken || i === 0 ? 1 : 0.5,
								display: 'inline-block',
								fontFamily: serif ? theme.fontSerif : undefined,
								fontStyle: serif ? 'italic' : undefined,
								fontWeight: serif ? 400 : undefined,
								fontSize: serif ? size * 1.18 : undefined,
								letterSpacing: serif ? '0' : undefined,
								textShadow: '0 0 22px rgba(0,0,0,0.6), 0 0 8px rgba(0,0,0,0.45), 0 2px 3px rgba(0,0,0,0.5)', // reads on light editors too
							}}
						>
							{w.text}
						</span>
					);
				}
				const pop = active ? easeOut(Math.min(1, (frame - w.from) / 3)) : 0;
				const color = active ? theme.accent : w.key ? theme.accent2 : '#FFFFFF';
				return (
					<span
						key={i}
						style={{
							color,
							opacity: spoken || i === 0 ? 1 : 0.92,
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
