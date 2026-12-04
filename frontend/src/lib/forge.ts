// SPDX-License-Identifier: AGPL-3.0-or-later
import type { Repository } from './types';

export type Forge = Repository['forge'];

/** What a forge token needs: Kelpie only opens pull requests with it, pushing goes through git. */
export const TOKEN_PERMISSION: Record<Exclude<Forge, 'none'>, string> = {
	github: 'a fine-grained token for this repository with Pull requests: Read and write',
	gitlab: 'a token with the api scope (a project access token with the Developer role works)',
	gitea: 'a token with the write:repository scope'
};

/** The web host of a forge, from its API URL if one is set, else from the clone URL. */
export function forgeHost(repoUrl: string, apiUrl?: string | null): string | null {
	for (const value of [apiUrl, repoUrl]) {
		if (!value) continue;
		const scp = /^[\w.-]+@([\w.-]+):(?!\/)/.exec(value);
		if (scp) return scp[1];
		try {
			const host = new URL(value).hostname;
			if (host) return host === 'api.github.com' ? 'github.com' : host;
		} catch {
			// Not a URL yet, for instance while it is being typed.
		}
	}
	return null;
}

/** The page where a token for this forge is created, or null if the host isn't known. */
export function tokenPage(forge: Forge, repoUrl: string, apiUrl?: string | null): string | null {
	const host = forgeHost(repoUrl, apiUrl);
	if (!host || forge === 'none') return null;
	if (forge === 'github') return `https://${host}/settings/personal-access-tokens/new`;
	if (forge === 'gitlab') return `https://${host}/-/user_settings/personal_access_tokens`;
	return `https://${host}/user/settings/applications`;
}
