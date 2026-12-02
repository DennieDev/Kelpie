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
