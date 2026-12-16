import {LowerThird} from './Motion';
import React from 'react';
import {interpolate, useCurrentFrame} from 'remotion';
import {easeIn, easeOut, fadeInOut} from './anim';
import type {Overlay, Theme} from './types';

/** Overlays that live in screen-recording coordinates, so they move with the camera. */
export const SourceOverlays: React.FC<{overlays: Overlay[]; scale: number; theme: Theme}> = ({overlays, scale, theme}) => {
	const frame = useCurrentFrame();
	return (
		<>
			{overlays.map((o, i) => {
				if (frame < o.from || frame >= o.to) return null;
				if (o.kind === 'redact') {
					const b = o.box;
					return <div key={i} style={{position: 'absolute', left: b.x, top: b.y, width: b.w, height: b.h, borderRadius: 6, backdropFilter: `blur(${Math.max(6, b.h * 0.35)}px)`, background: 'rgba(40,44,52,0.35)'}} />;
				}
				if (o.kind !== 'spotlight') return null;
				const enter = easeOut(Math.min(1, (frame - o.from) / 9));
				const exit = easeIn(Math.min(1, Math.max(0, (frame - (o.to - 6)) / 6)));
				const a = enter * (1 - exit);
				const pad = 10 / scale;
				const grow = interpolate(enter, [0, 1], [1.12, 1]);
				const b = o.box;
				const cx = b.x + b.w / 2;
				const cy = b.y + b.h / 2;
				const w = (b.w + 2 * pad) * grow;
				const h = (b.h + 2 * pad) * grow;
				const stroke = 6 / scale;
				return (
					<div key={i} style={{position: 'absolute', left: cx - w / 2, top: cy - h / 2, width: w, height: h, opacity: a}}>
						<div
							style={{
								position: 'absolute',
								inset: 0,
								borderRadius: 14 / scale,
								border: `${stroke}px solid ${theme.accent}`,
								boxShadow: `0 0 0 ${9999}px rgba(0,0,0,${(o.dim ?? 0.45) * a})`,
							}}
						/>
						{o.label ? (
							<div
								style={{
									position: 'absolute',
									...(o.labelSide === 'left'
										? {right: `calc(100% + ${16 / scale}px)`, top: '50%', transform: `translateY(-50%) scale(${1 / scale})`, transformOrigin: '100% 50%'}
										: o.labelSide === 'top'
											? {left: -stroke, bottom: `calc(100% + ${stroke}px)`, transform: `scale(${1 / scale})`, transformOrigin: '0% 100%', borderRadius: '12px 12px 12px 0'}
											: {left: `calc(100% + ${16 / scale}px)`, top: '50%', transform: `translateY(-50%) scale(${1 / scale})`, transformOrigin: '0% 50%'}),
									background: theme.accent,
									color: '#111',
									fontFamily: theme.font,
									fontSize: 40,
									padding: '6px 20px',
									borderRadius: 12,
									whiteSpace: 'nowrap',
								}}
							>
								{o.label}
							</div>
						) : null}
					</div>
				);
			})}
		</>
	);
};

/** Overlays in output coordinates (the frame size of the format). */
export const OutputOverlays: React.FC<{overlays: Overlay[]; theme: Theme}> = ({overlays, theme}) => {
	const frame = useCurrentFrame();
	return (
		<>
			{overlays.map((o, i) => {
				if (frame < o.from || frame >= o.to) return null;
				if (o.kind === 'lowerthird') {
					return <LowerThird key={i} title={o.text} sub={o.sub} from={o.from} to={o.to} x={o.x} y={o.y} scale={o.scale ?? 1} theme={theme} />;
				}
				if (o.kind === 'title') {
					const local = frame - o.from;
					const enter = easeOut(Math.min(1, local / 8));
					const a = fadeInOut(frame, o.from, o.to, 4, 6);
					return (
						<div key={i} style={{position: 'absolute', left: o.x ?? 70, width: o.w ?? 940, top: o.y ?? 250, display: 'flex', justifyContent: 'center', opacity: a}}>
							{theme.captionStyle !== 'bold' && theme.fontSerif ? (
								<div
									style={{
										transform: `translateY(${(1 - enter) * -18}px)`,
										color: '#fff',
										fontFamily: theme.fontSerif,
										fontSize: 92,
										lineHeight: 1.04,
										textAlign: 'center',
										// a soft smoked-glass plate: the hook sits on whatever is behind it (whiteboards, bright walls)
										background: 'rgba(12,14,18,0.38)',
										backdropFilter: 'blur(14px)',
										padding: '14px 34px 20px',
										borderRadius: 28,
										textShadow: '0 3px 24px rgba(0,0,0,0.5), 0 1px 4px rgba(0,0,0,0.35)',
									}}
								>
									{o.text}
								</div>
							) : (
							<div
								style={{
									transform: `translateY(${(1 - enter) * -30}px)`,
									background: '#fff',
									color: '#0b0b0f',
									fontFamily: theme.font,
									fontSize: 66,
									lineHeight: 1.12,
									padding: '18px 30px 14px',
									borderRadius: 20,
									textAlign: 'center',
									boxShadow: '0 14px 40px rgba(0,0,0,0.4)',
								}}
							>
								{o.text}
							</div>
							)}
						</div>
					);
				}
				if (o.kind === 'keyword' && theme.captionStyle !== 'bold' && theme.fontSerif) {
					const local = frame - o.from;
					const rise = easeOut(Math.min(1, local / 8));
					const a = fadeInOut(frame, o.from, o.to, 4, 6);
					return (
						<div key={i} style={{position: 'absolute', left: o.x ?? 60, width: o.w ?? 960, top: o.y, transform: `translateY(calc(-50% + ${(1 - rise) * 20}px))`, opacity: a, display: 'flex', justifyContent: 'center'}}>
							<div
								style={{
									color: o.accent ? theme.accent : '#fff',
									fontFamily: theme.fontSerif,
									fontStyle: 'italic',
									fontSize: 118,
									lineHeight: 1.0,
									textAlign: 'center',
									textShadow: '0 4px 30px rgba(0,0,0,0.55), 0 1px 4px rgba(0,0,0,0.4)',
								}}
							>
								{o.text}
							</div>
						</div>
					);
				}
				if (o.kind === 'keyword') {
					const local = frame - o.from;
					const pop = easeOut(Math.min(1, local / 7));
					const a = fadeInOut(frame, o.from, o.to, 3, 5);
					return (
						<div key={i} style={{position: 'absolute', left: o.x ?? 60, width: o.w ?? 960, top: o.y, transform: `translateY(-50%) scale(${0.7 + 0.3 * pop})`, opacity: a, display: 'flex', justifyContent: 'center'}}>
							<div
								style={{
									background: o.accent ? theme.accent : '#fff',
									color: '#0b0b0f',
									fontFamily: theme.font,
									fontSize: 92,
									lineHeight: 1.05,
									padding: '18px 34px 12px',
									borderRadius: 22,
									textAlign: 'center',
									textTransform: 'uppercase',
									transform: 'rotate(-2deg)',
									boxShadow: '0 18px 50px rgba(0,0,0,0.5)',
								}}
							>
								{o.text}
							</div>
						</div>
					);
				}
				if (o.kind === 'flash') {
					const a = interpolate(frame, [o.from, o.to], [0.5, 0], {extrapolateRight: 'clamp'});
					return <div key={i} style={{position: 'absolute', inset: 0, background: '#fff', opacity: a}} />;
				}
				return null;
			})}
		</>
	);
};
