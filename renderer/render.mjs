// node render.mjs <props.json> <publicDir> <out.mp4> [--frames=a-b] [--still=f1,f2,... --still-dir=dir] [--concurrency=n]
import {bundle} from '@remotion/bundler';
import {renderMedia, renderStill, selectComposition} from '@remotion/renderer';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const [propsFile, publicDir, out, ...rest] = process.argv.slice(2);
const opt = Object.fromEntries(rest.map((a) => a.replace(/^--/, '').split('=')));
const inputProps = JSON.parse(fs.readFileSync(propsFile, 'utf8'));

// a fresh bundle per render, deleted afterwards: the bundle holds a copy of the job's media folder (every job names its
// sources c0.mp4, c1.mp4..., so bundles cannot be shared, and keeping them piled up hundreds of MB)
import crypto from 'node:crypto';
const cacheDir = path.join(here, '.bundle', crypto.randomBytes(6).toString('hex'));
const cleanup = () => fs.rmSync(cacheDir, {recursive: true, force: true});
process.on('exit', cleanup);
const serveUrl = await bundle({
	entryPoint: path.join(here, 'src', 'index.ts'),
	publicDir: path.resolve(publicDir),
	outDir: cacheDir,
	enableCaching: false, // webpack's persistent cache grows to hundreds of MB in node_modules/.cache
	onProgress: () => {},
});
const composition = await selectComposition({serveUrl, id: 'Reel', inputProps});
const chromiumOptions = {gl: 'angle'};
if (opt.still) {
	const dir = opt['still-dir'];
	fs.mkdirSync(dir, {recursive: true});
	for (const f of opt.still.split(',').map(Number)) {
		await renderStill({composition, serveUrl, inputProps, frame: Math.min(f, composition.durationInFrames - 1), output: path.join(dir, `f${String(f).padStart(5, '0')}.png`), chromiumOptions});
	}
	console.log('stills done');
} else {
	let last = -1;
	const frameRange = opt.frames ? opt.frames.split('-').map(Number) : null;
	await renderMedia({
		composition,
		serveUrl,
		codec: 'h264',
		outputLocation: out,
		inputProps,
		frameRange,
		concurrency: Number(opt.concurrency || 6),
		crf: 16,
		scale: Number(opt.scale || 1),
		x264Preset: 'medium',
		muted: true,
		chromiumOptions,
		hardwareAcceleration: 'disable',
		onProgress: ({progress}) => {
			const p = Math.floor(progress * 20);
			if (p !== last) {
				last = p;
				process.stdout.write(`render ${Math.round(progress * 100)}%\n`);
			}
		},
	});
	console.log('render done');
}
