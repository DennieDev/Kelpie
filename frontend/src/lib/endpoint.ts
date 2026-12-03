// SPDX-License-Identifier: AGPL-3.0-or-later

export const LOCAL = 'local';

/** Adds an endpoint to an API path or page link, unless it is the local Swarm. */
export function withEndpoint(path: string, endpoint: string | null | undefined): string {
	if (!endpoint || endpoint === LOCAL) return path;
	return `${path}${path.includes('?') ? '&' : '?'}endpoint=${encodeURIComponent(endpoint)}`;
}
