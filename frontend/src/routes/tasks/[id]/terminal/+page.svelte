<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { page } from '$app/state';
	import Crumbs from '#lib/components/Crumbs.svelte';
	import Terminal from '#lib/components/Terminal.svelte';
	import { withEndpoint } from '#lib/endpoint.ts';

	const id = $derived(page.params.id ?? '');
	const endpoint = $derived(page.url.searchParams.get('endpoint'));
</script>

<Crumbs
	items={[
		{ href: withEndpoint('/services', endpoint), label: 'Services' },
		{ href: withEndpoint(`/tasks/${id}`, endpoint), label: 'Task' }
	]}
/>
<h1>Terminal</h1>
<Terminal path="/tasks/{id}/exec" {endpoint} />
