import React from 'react';
import {Composition, staticFile} from 'remotion';
import {loadFont} from '@remotion/fonts';
import {Reel} from './Reel';
import type {RenderProps} from './types';

// Fonts ship in the repo's fonts/ folder (OFL); reel.py copies them into the job's media (public) dir.
const fontReady = Promise.all([
	loadFont({family: 'Poppins ExtraBold', url: staticFile('fonts/Poppins-ExtraBold.ttf'), weight: '400'}),
	loadFont({family: 'Inter', url: staticFile('fonts/Inter-Variable.ttf'), weight: '100 900'}),
	loadFont({family: 'Instrument Serif', url: staticFile('fonts/InstrumentSerif-Regular.ttf'), weight: '400', style: 'normal'}),
	loadFont({family: 'Instrument Serif', url: staticFile('fonts/InstrumentSerif-Italic.ttf'), weight: '400', style: 'italic'}),
]).catch((e) => {
	throw new Error('fonts failed to load: ' + e);
});

const empty: RenderProps = {
	fps: 30, width: 1080, height: 1920, durationInFrames: 30, sources: {}, layouts: [{f: 0, layout: 'graphic', dur: 0}],
	segments: [{from: 0, to: 30, starts: {}, punch: 1}], captions: [], overlays: [], graphics: [], splitTop: 1056,
	theme: {accent: '#FFD400', accent2: '#5CE1E6', bg: '#0D1016', text: '#fff', font: 'Poppins ExtraBold', captionSize: 74, captionUpper: false},
};

export const Root: React.FC = () => {
	void fontReady;
	return (
		<Composition
			id="Reel"
			component={Reel as unknown as React.FC<Record<string, unknown>>}
			defaultProps={empty as unknown as Record<string, unknown>}
			width={1080}
			height={1920}
			fps={30}
			durationInFrames={30}
			calculateMetadata={({props}) => {
				const p = props as unknown as RenderProps;
				return {durationInFrames: p.durationInFrames, fps: p.fps, width: p.width, height: p.height};
			}}
		/>
	);
};
