<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, ApiError, errorMessage } from '#lib/api.ts';
	import { branding, setBranding } from '#lib/branding.svelte.ts';
	import Logo from '#lib/components/Logo.svelte';
	import type { Branding } from '#lib/types.ts';

	let title = $state(branding.title ?? '');
	let file = $state<File | undefined>();
	let input = $state<HTMLInputElement>();
	let busy = $state(false);
	let error = $state<string | undefined>();
	let saved = $state<string | undefined>();

	$effect(() => {
		if (branding.loaded) title = branding.title ?? '';
	});

	async function run(what: string, action: () => Promise<Branding>) {
		busy = true;
		error = undefined;
		saved = undefined;
		try {
			setBranding(await action());
			saved = what;
		} catch (e) {
			error = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	function saveTitle(event: SubmitEvent) {
		event.preventDefault();
		run('Name saved.', () => api.put<Branding>('/branding', { title: title.trim() || null }));
	}

	function upload(event: SubmitEvent) {
		event.preventDefault();
		const chosen = file;
		if (!chosen) return;
		run('Logo uploaded.', async () => {
			const response = await fetch('/api/branding/logo', {
				method: 'PUT',
				headers: { 'Content-Type': chosen.type, Accept: 'application/json' },
				body: chosen
			});
			const body = await response.json().catch(() => ({}));
			if (!response.ok) throw new ApiError(response.status, body.detail ?? response.statusText);
			file = undefined;
			if (input) input.value = '';
			return body as Branding;
		});
	}

	function removeLogo() {
		run('Back to the Kelpie logo.', async () => {
			await api.delete('/branding/logo');
			return api.get<Branding>('/branding');
		});
	}
</script>

<h1>Branding</h1>
<p class="subtitle">
	Show your own name and logo in the sidebar, on the login page, and in the browser tab.
</p>

<div class="preview panel">
	<span class="label">Preview</span>
	<Logo size={28} name />
</div>

<form class="panel section" onsubmit={saveTitle}>
	<h2>Name</h2>
	<label>
		<span class="muted">Leave empty to use Kelpie.</span>
		<input bind:value={title} placeholder="Kelpie" maxlength="60" />
	</label>
	<div class="buttons">
		<button class="primary" disabled={busy || title.trim() === (branding.title ?? '')}>Save name</button>
	</div>
</form>

<form class="panel section" onsubmit={upload}>
	<h2>Logo</h2>
	<p class="muted">
		A square image works best: SVG, PNG or WebP, up to 256 KiB. It is also used as the favicon.
	</p>
	<input
		bind:this={input}
		type="file"
		accept="image/svg+xml,image/png,image/webp"
		aria-label="Logo file"
		onchange={(e) => (file = e.currentTarget.files?.[0])}
	/>
	<div class="buttons">
		{#if branding.logo_url}
			<button type="button" onclick={removeLogo} disabled={busy}>Use the Kelpie logo</button>
		{/if}
		<button class="primary" disabled={busy || !file}>Upload logo</button>
	</div>
</form>

{#if error}<p class="error">{error}</p>{/if}
{#if saved}<p class="muted">{saved}</p>{/if}

<style>
	.preview {
		display: flex;
		align-items: center;
		gap: 1.25rem;
		max-width: 40rem;
		margin-bottom: 1rem;
	}
	.label {
		font-size: 0.75rem;
		font-weight: 600;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--muted);
	}
	.section {
		max-width: 40rem;
		margin-bottom: 1rem;
	}
	.section h2 {
		margin: 0 0 0.6rem;
		font-size: 1rem;
	}
	label {
		display: grid;
		gap: 0.4rem;
	}
	.buttons {
		display: flex;
		justify-content: flex-end;
		gap: 0.6rem;
		margin-top: 0.8rem;
	}
</style>
