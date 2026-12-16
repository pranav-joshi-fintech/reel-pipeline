// Record a real website as a clip, or read its outline.
//
//   node browser.mjs <url> <out.mp4> [--seconds=5] [--device=desktop|mobile] [--fps=30] [--script=steps.json]
//   node browser.mjs <url> --scan                    -> JSON outline: the headings, buttons and links a viewer sees
//
// Frame-exact rather than real-time: every output frame is a screenshot taken after setting the scroll position, the
// cursor and any highlight to where they should be at that instant, so motion is perfectly smooth at any page speed.
//
// Without a script it browses like a person glancing at a page (hold on the hero, glide down, settle). With a script
// it follows the narration: steps [{t, find, do}] (t: seconds into the clip; find: visible text on the page; do:
// scroll | hover | highlight | click) scroll the element into view, glide a cursor onto it, ring it, or click it
// (following a navigation if the click opens another page).
import puppeteer from 'puppeteer-core';
import {spawn} from 'node:child_process';
import fs from 'node:fs';

const args = process.argv.slice(2);
const url = args[0];
const scan = args.includes('--scan');
const out = scan ? null : args[1];
const opt = Object.fromEntries(args.slice(scan ? 1 : 2).filter((a) => a.startsWith('--')).map((a) => a.replace(/^--/, '').split('=')));
const seconds = Number(opt.seconds || 5);
const fps = Number(opt.fps || 30);
const mobile = opt.device === 'mobile';
// --aspect: the page area's width/height in the edit, so the recording fills its window (a squarer page in a portrait
// split, a wide one in 16:9); narrow windows get a narrower (tablet-ish) layout so the text stays readable
const aspect = Number(opt.aspect || 1.6);
const vpw = aspect < 1.3 ? 1100 : 1440;
const vp = mobile ? {width: 430, height: 932, deviceScaleFactor: 3, isMobile: true, hasTouch: true} : {width: vpw, height: Math.round(vpw / aspect), deviceScaleFactor: 1.5};
const outW = mobile ? 1290 : Math.min(2160, Math.round(vp.width * 1.5 / 2) * 2);
const steps = opt.script ? JSON.parse(fs.readFileSync(opt.script, 'utf8')).sort((a, b) => a.t - b.t) : [];

const candidates = [
	process.env.CHROME_PATH,
	'C:/Program Files/Google/Chrome/Application/chrome.exe',
	'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
	'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
	'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
	'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
	'/usr/bin/google-chrome',
	'/usr/bin/chromium',
	'/usr/bin/chromium-browser',
].filter(Boolean);
const executablePath = candidates.find((p) => fs.existsSync(p));
if (!executablePath) throw new Error('no Chrome/Edge found; set CHROME_PATH');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const clamp01 = (x) => Math.min(1, Math.max(0, x));

async function settle(page) {
	await sleep(900);
	// dismiss the commonest consent banners so the site itself is on camera (decline where possible)
	await page.evaluate(() => {
		const words = /^(reject all|reject|decline|only necessary|necessary only|no thanks|close|dismiss|got it|accept only essential)$/i;
		for (const b of document.querySelectorAll('button, [role=button], a')) {
			if (words.test((b.textContent || '').trim())) {
				b.click();
				break;
			}
		}
	});
	await sleep(300);
}

// The on-page cursor and highlight ring: plain DOM, so they are in the screenshot and scale with the page.
async function installOverlay(page) {
	await page.evaluate(() => {
		if (document.getElementById('__rp_cursor')) return;
		document.documentElement.style.scrollBehavior = 'auto';
		const c = document.createElement('div');
		c.id = '__rp_cursor';
		c.innerHTML =
			'<svg width="26" height="34" viewBox="0 0 26 34"><path d="M2 2 L2 27 L8.5 21 L13 31.5 L17.5 29.5 L13 19.5 L22 19.5 Z" fill="#111" stroke="#fff" stroke-width="2" stroke-linejoin="round"/></svg>';
		Object.assign(c.style, {position: 'fixed', left: '0px', top: '0px', zIndex: 2147483647, pointerEvents: 'none', opacity: '0', filter: 'drop-shadow(0 2px 3px rgba(0,0,0,0.35))', transformOrigin: '2px 2px'});
		const ring = document.createElement('div');
		ring.id = '__rp_ring';
		Object.assign(ring.style, {position: 'fixed', zIndex: 2147483646, pointerEvents: 'none', borderRadius: '12px', border: '3px solid #FFD400', boxShadow: '0 0 0 6px rgba(255,212,0,0.18), 0 0 30px rgba(255,212,0,0.35)', opacity: '0'});
		const ripple = document.createElement('div');
		ripple.id = '__rp_ripple';
		Object.assign(ripple.style, {position: 'fixed', zIndex: 2147483646, pointerEvents: 'none', width: '0px', height: '0px', borderRadius: '50%', border: '3px solid rgba(255,212,0,0.9)', opacity: '0'});
		document.body.append(ring, ripple, c);
	});
}

// Find the element a step names: the smallest visible element whose own text matches (exact beats contains; buttons,
// links and headings beat body text). Returns document coordinates.
async function locate(page, text) {
	return page.evaluate((needle) => {
		const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
		const want = norm(needle);
		let best = null;
		for (const el of document.querySelectorAll('h1,h2,h3,h4,button,a,[role=button],label,li,p,span,div,summary,td,th')) {
			const r = el.getBoundingClientRect();
			if (r.width < 8 || r.height < 8) continue;
			const st = getComputedStyle(el);
			if (st.visibility === 'hidden' || st.display === 'none' || Number(st.opacity) < 0.1) continue;
			const t = norm(el.innerText);
			if (!t || t.length > 220 || !t.includes(want)) continue;
			let score = t === want ? 0 : t.startsWith(want) ? 1 : 2;
			score += /^(BUTTON|A|H1|H2|H3)$/.test(el.tagName) || el.getAttribute('role') === 'button' ? 0 : 0.5;
			score += t.length / 400;
			if (!best || score < best.score) {
				// hug the text itself, not a full-width block (a centred heading's box spans the page)
				let b = r;
				const range = document.createRange();
				range.selectNodeContents(el);
				const tr = range.getBoundingClientRect();
				if (tr.width > 4 && tr.height > 4 && tr.width < r.width) b = tr;
				best = {score, x: b.left + window.scrollX, y: b.top + window.scrollY, w: b.width, h: b.height};
			}
		}
		return best;
	}, text);
}

const browser = await puppeteer.launch({executablePath, headless: true, args: ['--hide-scrollbars', '--mute-audio', '--disable-notifications']});
try {
	const page = await browser.newPage();
	await page.setViewport(vp);
	try {
		await page.goto(url, {waitUntil: 'networkidle2', timeout: 30000});
	} catch {
		// slow analytics etc.: whatever has rendered by now is fine
	}
	await settle(page);

	if (scan) {
		const outline = await page.evaluate(() => {
			const seen = new Set();
			const items = [];
			for (const el of document.querySelectorAll('h1,h2,h3,button,a,[role=button]')) {
				const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
				const r = el.getBoundingClientRect();
				if (!t || t.length > 70 || r.width < 8 || r.height < 8 || seen.has(t.toLowerCase())) continue;
				seen.add(t.toLowerCase());
				const kind = /^H/.test(el.tagName) ? el.tagName.toLowerCase() : el.tagName === 'A' ? 'link' : 'button';
				items.push({text: t, kind, y: Math.round(r.top + window.scrollY)});
				if (items.length >= 60) break;
			}
			return {title: document.title, height: document.documentElement.scrollHeight, items};
		});
		console.log(JSON.stringify(outline));
	} else {
		await installOverlay(page);
		const n = Math.round(seconds * fps);
		const maxScroll = async () => page.evaluate(() => Math.max(0, document.documentElement.scrollHeight - window.innerHeight));
		let ms = await maxScroll();
		// scroll keyframes [t, y]; cursor keyframes [t, x, y] (viewport coords); ring windows
		let scrollKeys = [[0, 0]];
		let cursorKeys = [[0, vp.width * 0.72, vp.height * 0.62]];
		let cursorOn = null; // time the cursor appears
		const rings = []; // {t0, t1, box (document coords)}
		const ripples = []; // {t, x, y} viewport
		const clicks = []; // {t, find}
		if (!steps.length) {
			const travel = Math.min(ms, vp.height * 1.4);
			const hold = Math.min(1.3, seconds * 0.3);
			scrollKeys = [[0, 0], [hold, 0], [Math.max(hold + 0.5, seconds - 0.6), travel]];
		}
		const at = (keys, t, k) => {
			let i = 0;
			while (i + 1 < keys.length && keys[i + 1][0] <= t) i++;
			const a = keys[i];
			const b = keys[i + 1];
			if (!b) return a[k];
			const u = ease(clamp01((t - a[0]) / Math.max(1e-6, b[0] - a[0])));
			return a[k] + (b[k] - a[k]) * u;
		};
		let si = 0; // next step to plan
		const planStep = async (s) => {
			const box = await locate(page, s.find);
			if (!box) {
				process.stderr.write(`step "${s.find}": not found on the page\n`);
				return;
			}
			const lead = 0.9; // the scroll / cursor move lands on the element at t
			const t0 = Math.max(scrollKeys[scrollKeys.length - 1][0], s.t - lead);
			const curY = at(scrollKeys, t0, 1);
			// bring it to the upper third of the viewport if it is not comfortably in view already
			let targetY = curY;
			if (box.y < curY + vp.height * 0.12 || box.y + box.h > curY + vp.height * 0.8) targetY = Math.max(0, Math.min(ms, box.y - vp.height * 0.3));
			scrollKeys.push([t0, curY], [Math.max(t0 + 0.05, s.t - 0.1), targetY]);
			// where it really is once scrolled there (sticky / animated sections move with the scroll)
			await page.evaluate((yy) => window.scrollTo(0, yy), Math.round(targetY));
			// smooth-scroll libraries and reveal-on-scroll animations: wait until it stops moving
			let there = box;
			for (let k = 0, prev = null; k < 12; k++) {
				await sleep(150);
				const now = await locate(page, s.find);
				if (!now) break;
				there = now;
				if (prev && Math.abs(prev.y - now.y) < 1 && Math.abs(prev.x - now.x) < 1) break;
				prev = now;
			}
			box.x = there.x;
			box.y = there.y;
			box.w = there.w;
			box.h = there.h;
			const cx = box.x + Math.min(box.w * 0.5, 220);
			const cy = box.y - targetY + box.h * 0.55;
			if (s.do !== 'scroll') {
				if (cursorOn === null) {
					cursorOn = Math.max(0, t0 - 0.3);
					cursorKeys = [[0, vp.width * 0.72, vp.height * 0.62]];
				}
				const prev = [at(cursorKeys, t0, 1), at(cursorKeys, t0, 2)];
				cursorKeys.push([t0, prev[0], prev[1]], [s.t, cx, cy, s.find]);
			}
			if (s.do === 'highlight' || s.do === 'click' || s.do === 'hover')
				rings.push({t0: s.t - 0.05, t1: s.t + (s.do === 'highlight' ? 2.2 : 1.4), box, find: s.find});
			if (s.do === 'click') {
				ripples.push({t: s.t + 0.15, x: cx, y: cy});
				clicks.push({t: s.t + 0.45, find: s.find});
			}
		};
		const ff = spawn('ffmpeg', ['-y', '-v', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-c:v', 'mjpeg', '-i', '-',
			'-vf', `scale=${outW}:-2:flags=lanczos`, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', out], {stdio: ['pipe', 'inherit', 'inherit']});
		for (let f = 0; f < n; f++) {
			const t = f / fps;
			// plan steps just before they are needed (after a click the page may be a new one)
			while (si < steps.length && steps[si].t - 1.0 <= t) await planStep(steps[si++]);
			while (clicks.length && clicks[0].t <= t) {
				const c = clicks.shift();
				const before = page.url();
				await page.evaluate((needle) => {
					const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
					const els = [...document.querySelectorAll('a,button,[role=button],summary,label')].filter((e) => norm(e.innerText).includes(norm(needle)));
					els.sort((a, b) => norm(a.innerText).length - norm(b.innerText).length);
					if (els[0]) els[0].click();
				}, c.find);
				await sleep(500);
				if (page.url() !== before) {
					try {
						await page.waitForNetworkIdle({idleTime: 400, timeout: 6000});
					} catch {}
					await settle(page);
					await installOverlay(page);
					ms = await maxScroll();
					scrollKeys = [[t, 0]];
					rings.length = 0;
				} else {
					ms = await maxScroll();
				}
			}
			const y = Math.round(Math.min(ms, at(scrollKeys, t, 1)));
			// sticky / animated sections move while scrolling: measure a ringed element again once it is in view
			for (const r of rings) {
				if (!r.fresh && t >= r.t0) {
					r.fresh = true;
					await page.evaluate((yy) => window.scrollTo(0, yy), y);
					const again = await locate(page, r.find);
					if (again) r.box = again;
				}
			}
			// the cursor homes in on where its target is now (reveal animations, sticky headers, carousels move it)
			if (cursorOn !== null) {
				const key = cursorKeys.find((k) => k[0] >= t) || cursorKeys[cursorKeys.length - 1];
				if (key[3] && t >= key[0] - 0.6) {
					await page.evaluate((yy) => window.scrollTo(0, yy), y);
					const live = await locate(page, key[3]);
					if (live) {
						key[1] = live.x + Math.min(live.w * 0.5, 220);
						key[2] = live.y - y + live.h * 0.55;
					}
				}
			}
			const cur = cursorOn !== null ? {x: at(cursorKeys, t, 1), y: at(cursorKeys, t, 2), a: clamp01((t - cursorOn) / 0.25)} : null;
			const ring = rings.find((r) => t >= r.t0 && t <= r.t1);
			const rip = ripples.find((r) => t >= r.t && t <= r.t + 0.5);
			await page.evaluate(
				(yy, cur, ring, rip, t) => {
					window.scrollTo(0, yy);
					const c = document.getElementById('__rp_cursor');
					if (c && cur) {
						c.style.opacity = String(cur.a);
						c.style.transform = `translate(${cur.x}px, ${cur.y}px) scale(${rip && t - rip.t < 0.18 ? 0.86 : 1})`;
					}
					const r = document.getElementById('__rp_ring');
					if (r) {
						if (ring) {
							const k = Math.min(1, (t - ring.t0) / 0.22) * Math.min(1, (ring.t1 - t) / 0.3);
							const pad = 8 + 4 * (1 - Math.min(1, (t - ring.t0) / 0.22));
							Object.assign(r.style, {left: `${ring.box.x - pad}px`, top: `${ring.box.y - yy - pad}px`, width: `${ring.box.w + 2 * pad}px`, height: `${ring.box.h + 2 * pad}px`, opacity: String(Math.max(0, k))});
						} else r.style.opacity = '0';
					}
					const p = document.getElementById('__rp_ripple');
					if (p) {
						if (rip) {
							const u = (t - rip.t) / 0.5;
							const d = 10 + 60 * u;
							Object.assign(p.style, {left: `${rip.x - d / 2}px`, top: `${rip.y - d / 2}px`, width: `${d}px`, height: `${d}px`, opacity: String(1 - u)});
						} else p.style.opacity = '0';
					}
				},
				y,
				cur,
				ring || null,
				rip || null,
				t,
			);
			const buf = await page.screenshot({type: 'jpeg', quality: 90});
			if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
		}
		ff.stdin.end();
		await new Promise((r, j) => ff.on('close', (c) => (c ? j(new Error('ffmpeg failed')) : r())));
		const title = await page.title();
		console.log(JSON.stringify({ok: true, title, width: outW, height: Math.round((outW * vp.height) / vp.width / 2) * 2}));
	}
} finally {
	await browser.close();
}
