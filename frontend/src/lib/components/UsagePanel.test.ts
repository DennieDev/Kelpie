// SPDX-License-Identifier: AGPL-3.0-or-later
import { render, screen } from '@testing-library/svelte';
import { expect, it } from 'vitest';
import type { HostMetrics } from '../types';
import UsagePanel from './UsagePanel.svelte';

const GIB = 1024 ** 3;

function host(overrides: Partial<HostMetrics> = {}): HostMetrics {
	const now = Date.now() / 1000;
	return {
		key: 'n1',
		name: 'node-1',
		node_id: 'n1',
		endpoint_id: null,
		endpoint: null,
		at: now,
		error: null,
		stats: {
			cpus: 4,
			cpu_percent: 23.4,
			load: [0.5, 0.4, 0.3],
			memory: { total: 8 * GIB, used: 2 * GIB, available: 6 * GIB, swap_total: 0, swap_used: 0 },
			uptime: 90_000,
			filesystems: [
				{ path: '/', type: 'ext4', total: 100 * GIB, used: 40 * GIB, free: 60 * GIB, percent: 40, docker: true },
				{ path: '/data', type: 'xfs', total: 100 * GIB, used: 93 * GIB, free: 7 * GIB, percent: 93, docker: false }
			]
		},
		history: [
			{ at: now - 60, cpu: 10, memory: 25, disk: 93 },
			{ at: now - 30, cpu: 23.4, memory: 25, disk: 93 }
		],
		...overrides
	};
}

it('shows current usage and flags full filesystems', () => {
	render(UsagePanel, { host: host(), interval: 30, threshold: 90 });
	expect(screen.getByText('23%')).toBeTruthy();
	expect(screen.getByText('25%')).toBeTruthy();
	expect(screen.getByText('Up 1d 1h')).toBeTruthy();
	expect(screen.getByText('Docker data')).toBeTruthy();
	expect(screen.getAllByText('almost full')).toHaveLength(1);
	expect(screen.getByRole('meter', { name: '/data used' }).getAttribute('aria-valuenow')).toBe('93');
});

it('says when the figures are old', () => {
	render(UsagePanel, {
		host: host({ at: Date.now() / 1000 - 600, error: "The agent didn't answer." }),
		interval: 30,
		threshold: 90
	});
	expect(screen.getByText(/The agent didn't answer\. Figures from/)).toBeTruthy();
});

it('waits for the first figures', () => {
	render(UsagePanel, { host: host({ stats: null, history: [] }), interval: 30, threshold: 90 });
	expect(screen.getByText('Waiting for the first figures from the agent.')).toBeTruthy();
});
