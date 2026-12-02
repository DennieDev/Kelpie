// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { FakeSocket } from '../testing/socket';
import LogViewer from './LogViewer.svelte';

vi.mock('$app/navigation', () => ({ goto: vi.fn() }));

beforeEach(() => {
	FakeSocket.all = [];
	vi.stubGlobal('WebSocket', FakeSocket);
	vi.stubGlobal(
		'fetch',
		vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ lines: ['old line'] }) }))
	);
});

afterEach(() => {
	cleanup();
	vi.unstubAllGlobals();
});

function followSwitch(): HTMLInputElement {
	return screen.getByLabelText('Follow') as HTMLInputElement;
}

it('follows the logs as soon as it opens', async () => {
	const { container } = render(LogViewer, { source: '/tasks/t1' });
	await tick();
	expect(FakeSocket.last.url).toContain('/api/tasks/t1/logs/follow?tail=200');
	expect(followSwitch().checked).toBe(true);

	FakeSocket.last.receive('first\nsecond\n');
	await tick();
	expect(container.querySelector('pre')!.textContent).toBe('first\nsecond');
});

it('stops and starts following with the switch', async () => {
	render(LogViewer, { source: '/tasks/t1' });
	await tick();
	const first = FakeSocket.last;

	await fireEvent.click(followSwitch());
	expect(first.closed).toBe(true);
	expect(followSwitch().checked).toBe(false);
	expect(screen.getByText('Refresh')).toBeTruthy();

	await fireEvent.click(followSwitch());
	expect(FakeSocket.all).toHaveLength(2);
	expect(followSwitch().checked).toBe(true);
	expect(screen.queryByText('Refresh')).toBeNull();
});

it('keeps the scroll position while reading back', async () => {
	const { container } = render(LogViewer, { source: '/tasks/t1' });
	await tick();
	const pre = container.querySelector('pre')!;
	Object.defineProperty(pre, 'scrollHeight', { configurable: true, value: 1000 });
	Object.defineProperty(pre, 'clientHeight', { configurable: true, value: 200 });
	pre.scrollTop = 100;
	await fireEvent.scroll(pre);

	FakeSocket.last.receive('new line\n');
	await tick();
	await tick();
	expect(pre.scrollTop).toBe(100);
});

it('loads and keeps as many lines as asked for', async () => {
	const { container } = render(LogViewer, { source: '/tasks/t1' });
	await tick();
	const input = screen.getByLabelText(/Show/) as HTMLInputElement;
	await fireEvent.input(input, { target: { value: '20' } });
	await fireEvent.change(input);
	expect(FakeSocket.last.url).toContain('tail=20');

	FakeSocket.last.receive(Array.from({ length: 25 }, (_, i) => `line ${i}`).join('\n') + '\n');
	await tick();
	const shown = container.querySelector('pre')!.textContent!.split('\n');
	expect(shown).toHaveLength(20);
	expect(shown[0]).toBe('line 5');
	expect(screen.getByText(/Showing the newest 20 lines/)).toBeTruthy();
});

it('keeps the line count within what the server allows', async () => {
	render(LogViewer, { source: '/tasks/t1' });
	await tick();
	const input = screen.getByLabelText(/Show/) as HTMLInputElement;
	await fireEvent.input(input, { target: { value: '50000' } });
	await fireEvent.change(input);
	expect(input.value).toBe('10000');
	expect(FakeSocket.last.url).toContain('tail=10000');
});

it('shows output without line breaks in pieces instead of buffering it', async () => {
	const { container } = render(LogViewer, { source: '/tasks/t1' });
	await tick();
	FakeSocket.last.receive('x'.repeat(70 * 1024));
	await tick();
	expect(container.querySelector('pre')!.textContent!.length).toBe(70 * 1024);
});
