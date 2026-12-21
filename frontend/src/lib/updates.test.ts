// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, it } from 'vitest';
import type { ImageCheck } from './types';
import { isPending, tagOf, updateSummary } from './updates';

function check(over: Partial<ImageCheck> = {}): ImageCheck {
	return {
		stack_id: 's1',
		stack_name: 'shop',
		service: 'web',
		current_ref: 'nginx:1.27',
		candidate_ref: 'nginx:1.28',
		status: 'available',
		policy: {},
		error: null,
		checked_at: '2026-01-01T00:00:00Z',
		action_taken: null,
		action_ref: null,
		...over
	};
}

it('counts an update as pending until it is committed', () => {
	expect(isPending(check())).toBe(true);
	expect(isPending(check({ action_taken: 'pr_opened' }))).toBe(true);
	expect(isPending(check({ action_taken: 'committed' }))).toBe(false);
	expect(isPending(check({ status: 'current' }))).toBe(false);
});

it('reads the tag past a registry port', () => {
	expect(tagOf('localhost:5000/app')).toBe('latest');
	expect(tagOf('localhost:5000/app:2')).toBe('2');
});

it('summarises one service per line', () => {
	expect(updateSummary([check(), check({ service: 'api' })])).toBe(
		'web: 1.27 → 1.28\napi: 1.27 → 1.28'
	);
});
