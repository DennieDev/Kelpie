// SPDX-License-Identifier: AGPL-3.0-or-later
import type { ImageCheck } from './types';

/** A newer image was found and isn't in git yet. */
export function isPending(c: ImageCheck): boolean {
	return c.status === 'available' && c.action_taken !== 'committed';
}

export function tagOf(ref: string | null): string {
	if (!ref) return '–';
	const name = ref.split('@')[0];
	const slash = name.lastIndexOf('/');
	const colon = name.lastIndexOf(':');
	const tag = colon > slash ? name.slice(colon + 1) : 'latest';
	const digest = ref.includes('@') ? ` @${ref.split('@')[1].replace('sha256:', '').slice(0, 12)}` : '';
	return tag + digest;
}

export function updateLabel(count: number): string {
	return count === 1 ? 'update available' : `${count} updates available`;
}

/** One "service: old → new" per line. */
export function updateSummary(checks: ImageCheck[]): string {
	return checks
		.map((c) => `${c.service}: ${tagOf(c.current_ref)} → ${tagOf(c.candidate_ref)}`)
		.join('\n');
}
