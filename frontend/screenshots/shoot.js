// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders the built frontend against the fixtures and saves screenshots for the README and the
// docs. Build first (npm run build), then: npm run screenshots
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';
import { conflict, ids, now, respond } from './fixtures.js';

const here = fileURLToPath(new URL('.', import.meta.url));
const build = join(here, '..', 'build');
const out = join(here, '..', '..', 'site', 'src', 'assets', 'screenshots');

const TYPES = {
	'.html': 'text/html',
	'.js': 'text/javascript',
	'.css': 'text/css',
	'.svg': 'image/svg+xml',
	'.woff2': 'font/woff2',
	'.json': 'application/json'
};

const shots = [
	{ name: 'overview', path: '/' },
	{ name: 'stacks', path: '/stacks' },
	{ name: 'stack', path: `/stacks/${ids.monitoring}` },
	{ name: 'vulnerabilities', path: `/stacks/${ids.monitoring}?tab=vulnerabilities` },
	{ name: 'deploy', path: `/deployments/${ids.running}` },
	{ name: 'editor', path: `/stacks/${ids.shop}/edit` },
	{ name: 'conflict', path: `/stacks/${ids.shop}/edit`, prepare: makeConflict },
	{ name: 'node', path: '/nodes/node1abcdef0123456789', prepare: hoverGraph }
];

async function makeConflict(page) {
	await page.locator('.cm-content').first().click();
	await page.keyboard.press('Control+End');
	await page.keyboard.type('\n');
	await page.getByRole('button', { name: /^Save \d/ }).click();
	await page.locator('dialog[open] button[type=submit]').click();
	await page.getByRole('heading', { name: 'Someone else changed this stack' }).waitFor();
}

async function hoverGraph(page) {
	const graph = page.getByRole('img', { name: /^CPU usage/ });
	const box = await graph.boundingBox();
	await graph.hover({ position: { x: box.width * 0.82, y: box.height / 2 } });
}

function serve() {
	const server = createServer((req, res) => {
		let file = join(build, decodeURIComponent(new URL(req.url, 'http://x').pathname));
		if (!file.startsWith(build) || !existsSync(file) || !extname(file)) {
			file = join(build, 'index.html');
		}
		res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
		res.end(readFileSync(file));
	});
	return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

async function mockApi(page) {
	await page.routeWebSocket(/\/api\//, () => {});
	await page.route(/\/api\//, (route) => {
		const request = route.request();
		const path = new URL(request.url()).pathname.replace(/^\/api\//, '');
		if (request.method() === 'POST' && path.endsWith('/files')) {
			return route.fulfill({ status: 409, json: conflict });
		}
		const body = respond(path);
		if (body === undefined) {
			console.warn(`no fixture for ${request.method()} /api/${path}`);
			return route.fulfill({ status: 404, json: { detail: 'Not found' } });
		}
		return route.fulfill({ json: body });
	});
}

if (!existsSync(join(build, 'index.html'))) {
	console.error('No frontend build found; run npm run build first.');
	process.exit(1);
}
mkdirSync(out, { recursive: true });
const server = await serve();
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch();
try {
	for (const colorScheme of ['light', 'dark']) {
		const context = await browser.newContext({
			viewport: { width: 1280, height: 800 },
			deviceScaleFactor: 2,
			colorScheme,
			locale: 'en-US',
			timezoneId: 'UTC'
		});
		await context.clock.setFixedTime(now);
		for (const shot of shots) {
			const page = await context.newPage();
			await mockApi(page);
			await page.goto(base + shot.path);
			await page.waitForLoadState('networkidle');
			if (shot.prepare) await shot.prepare(page);
			await page.waitForTimeout(500);
			const file = join(out, `${shot.name}-${colorScheme}.png`);
			await page.screenshot({ path: file, animations: 'disabled' });
			console.log(file);
			await page.close();
		}
		await context.close();
	}
} finally {
	await browser.close();
	server.close();
}
