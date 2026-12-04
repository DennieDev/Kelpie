// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, it } from 'vitest';
import { forgeHost, tokenPage } from './forge';

it('finds the host in clone URLs', () => {
	expect(forgeHost('git@github.com:acme/infra.git')).toBe('github.com');
	expect(forgeHost('https://gitlab.example.com/ops/infra.git')).toBe('gitlab.example.com');
	expect(forgeHost('ssh://git@git.example.com:2222/ops/infra.git')).toBe('git.example.com');
	expect(forgeHost('')).toBeNull();
	expect(forgeHost('git@')).toBeNull();
});

it('prefers the API URL', () => {
	expect(forgeHost('git@github.com:acme/infra.git', 'https://ghe.example.com/api/v3')).toBe(
		'ghe.example.com'
	);
	expect(forgeHost('git@github.com:acme/infra.git', 'https://api.github.com')).toBe('github.com');
});

it('links to the token page of each forge', () => {
	expect(tokenPage('github', 'git@github.com:acme/infra.git')).toBe(
		'https://github.com/settings/personal-access-tokens/new'
	);
	expect(tokenPage('gitlab', 'https://gitlab.com/acme/infra.git')).toBe(
		'https://gitlab.com/-/user_settings/personal_access_tokens'
	);
	expect(tokenPage('gitea', 'git@codeberg.org:acme/infra.git')).toBe(
		'https://codeberg.org/user/settings/applications'
	);
	expect(tokenPage('none', 'git@github.com:acme/infra.git')).toBeNull();
	expect(tokenPage('github', '')).toBeNull();
});
