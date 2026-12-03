// SPDX-License-Identifier: AGPL-3.0-or-later
import { describe, expect, it } from 'vitest';
import { withEndpoint } from './endpoint';

describe('withEndpoint', () => {
	it('leaves local paths alone', () => {
		expect(withEndpoint('/nodes', null)).toBe('/nodes');
		expect(withEndpoint('/nodes', 'local')).toBe('/nodes');
	});

	it('adds the endpoint as a query parameter', () => {
		expect(withEndpoint('/nodes', 'edge-01')).toBe('/nodes?endpoint=edge-01');
		expect(withEndpoint('/tasks/t1/logs?tail=100', 'edge 01')).toBe(
			'/tasks/t1/logs?tail=100&endpoint=edge%2001'
		);
	});
});
