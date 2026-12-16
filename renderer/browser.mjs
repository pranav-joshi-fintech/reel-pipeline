// Record a real website as a clip: node browser.mjs <url> <out.mp4> [--seconds=5] [--device=desktop|mobile] [--fps=30]
// Frame-exact rather than real-time: every output frame is a screenshot taken after scrolling to where a smooth,
// eased "someone browsing" scroll would be at that moment (hold on the hero, glide down, settle).
import puppeteer from 'puppeteer-core';
import {spawn} from 'node:child_process';
import fs from 'node:fs';

const [url, out, ...rest] = process.argv.slice(2);
const opt = Object.fromEntries(rest.map((a) => a.replace(/^--/, '').split('=')));
const seconds = Number(opt.seconds || 5);
const fps = Number(opt.fps || 30);
const mobile = opt.device === 'mobile';
const vp = mobile ? {width: 430, height: 932, deviceScaleFactor: 3, isMobile: true, hasTouch: true} : {width: 1440, height: 900, deviceScaleFactor: 1.5};

const candidates = [
	process.env.CHROME_PATH,
	'C:/Program Files/Google/Chrome/Application/chrome.exe',
	'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
	'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
	'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
	'/usr/bin/google-chrome',
	'/usr/bin/chromium',
].filter(Boolean);
const executablePath = candidates.find((p) => fs.existsSync(p));
if (!executablePath) throw new Error('no Chrome/Edge found; set CHROME_PATH');

const browser = await puppeteer.launch({executablePath, headless: true, args: ['--hide-scrollbars', '--mute-audio', '--disable-notifications']});
try {
	const page = await browser.newPage();
	await page.setViewport(vp);
	try {
		await page.goto(url, {waitUntil: 'networkidle2', timeout: 30000});
	} catch {
		// slow analytics etc.: whatever has rendered by now is fine
	}
	await new Promise((r) => setTimeout(r, 1200));
	// dismiss the commonest consent banners so the site itself is on camera (decline where possible)
	await page.evaluate(() => {
		const words = /^(reject all|decline|only necessary|necessary only|no thanks|close|dismiss|got it)$/i;
		for (const b of document.querySelectorAll('button, [role=button], a')) {
			if (words.test((b.textContent || '').trim())) {
				b.click();
				break;
			}
		}
	});
	await new Promise((r) => setTimeout(r, 400));
	const maxScroll = await page.evaluate(() => Math.max(0, document.documentElement.scrollHeight - window.innerHeight));
	const travel = Math.min(maxScroll, vp.height * 1.4);
	const n = Math.round(seconds * fps);
	const hold = Math.min(1.3, seconds * 0.3) * fps;
	const settle = 0.6 * fps;
	const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
	const ff = spawn('ffmpeg', ['-y', '-v', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-c:v', 'mjpeg', '-i', '-',
		'-vf', `scale=${mobile ? 1290 : 2160}:-2:flags=lanczos`, '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', out], {stdio: ['pipe', 'inherit', 'inherit']});
	for (let f = 0; f < n; f++) {
		const t = Math.min(1, Math.max(0, (f - hold) / Math.max(1, n - hold - settle)));
		const y = Math.round(travel * ease(t));
		await page.evaluate((yy) => window.scrollTo(0, yy), y);
		const buf = await page.screenshot({type: 'jpeg', quality: 92});
		if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
	}
	ff.stdin.end();
	await new Promise((r, j) => ff.on('close', (c) => (c ? j(new Error('ffmpeg failed')) : r())));
	const title = await page.title();
	console.log(JSON.stringify({ok: true, title, width: mobile ? 1290 : 2160, height: Math.round(((mobile ? 1290 : 2160) * vp.height) / vp.width / 2) * 2}));
} finally {
	await browser.close();
}
