<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, errorMessage } from '../api';
	import type { Changes } from '../types';
	import FileChanges from './FileChanges.svelte';

	// What deploying `revisionId` changes compared with the revision that is running.
	let { stackId, revisionId }: { stackId: string; revisionId: string } = $props();

	let changes = $state<Changes | undefined>();
	let error = $state<string | undefined>();

	$effect(() => {
		const url = `/stacks/${stackId}/changes?to=${revisionId}`;
		changes = undefined;
		error = undefined;
		api.get<Changes>(url).then(
			(c) => (changes = c),
			(e) => (error = errorMessage(e))
		);
	});
</script>

{#if error}
	<p class="error">Could not load the changes: {error}</p>
{:else if !changes}
	<p class="muted">Loading changes…</p>
{:else if changes.base?.id === revisionId}
	<p class="muted">This revision is already running; deploying it again changes no files.</p>
{:else}
	<p class="muted">
		{#if changes.base}
			Changes since the running revision <code>{changes.base.commit.slice(0, 10)}</code>:
		{:else}
			Never deployed by Kelpie, so every file is new:
		{/if}
	</p>
	<FileChanges files={changes.files} />
{/if}
