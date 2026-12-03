<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { page } from '$app/state';
	import EndpointPicker from '#lib/components/EndpointPicker.svelte';
	import Status from '#lib/components/Status.svelte';
	import SwarmObjectTable from '#lib/components/SwarmObjectTable.svelte';
	import { withEndpoint } from '#lib/endpoint.ts';
	import { poll } from '#lib/poll.svelte.ts';
	import type { SwarmObject } from '#lib/types.ts';

	const endpoint = $derived(page.url.searchParams.get('endpoint'));
	const items = poll<SwarmObject[]>(() => withEndpoint('/secrets', endpoint), 30_000);
</script>

<div class="page-header">
	<h1>Secrets</h1>
	<EndpointPicker />
</div>
<p class="muted">Values are never shown. Docker does not return them, and Swarmer does not store them.</p>
<Status loading={items.loading && !items.data} error={items.error} />
{#if items.data}
	<SwarmObjectTable items={items.data} empty="No Swarm secrets." />
{/if}
