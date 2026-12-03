<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { LOCAL } from '../endpoint';
	import { poll } from '../poll.svelte';
	import type { Endpoint } from '../types';

	const endpoints = poll<Endpoint[]>(() => '/endpoints', 60_000);
	const swarms = $derived((endpoints.data ?? []).filter((e) => e.swarm));
	const current = $derived(page.url.searchParams.get('endpoint') ?? LOCAL);

	function pick(event: Event) {
		const name = (event.currentTarget as HTMLSelectElement).value;
		const params = new URLSearchParams(page.url.search);
		if (name === LOCAL) params.delete('endpoint');
		else params.set('endpoint', name);
		const query = params.toString();
		goto(`${page.url.pathname}${query ? `?${query}` : ''}`);
	}
</script>

{#if swarms.length || current !== LOCAL}
	<label class="picker">
		Endpoint
		<select value={current} onchange={pick}>
			<option value={LOCAL}>local</option>
			{#each swarms as e (e.id)}
				<option value={e.name} disabled={!e.connected && e.name !== current}>
					{e.name}{e.connected ? '' : ' (disconnected)'}
				</option>
			{/each}
		</select>
	</label>
{/if}

<style>
	.picker {
		display: inline-flex;
		align-items: center;
		gap: 0.5rem;
		color: var(--muted);
		font-size: 0.9rem;
	}
</style>
