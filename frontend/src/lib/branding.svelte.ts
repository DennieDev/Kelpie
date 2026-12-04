// SPDX-License-Identifier: AGPL-3.0-or-later
import { api } from './api';
import type { Branding } from './types';

export const branding = $state<Branding & { loaded: boolean }>({
	title: null,
	logo_url: null,
	loaded: false
});

export async function loadBranding(): Promise<void> {
	try {
		setBranding(await api.get<Branding>('/branding'));
	} catch {
		// Keep Kelpie's own name and logo.
	}
	branding.loaded = true;
}

export function setBranding(value: Branding): void {
	branding.title = value.title;
	branding.logo_url = value.logo_url;
}
