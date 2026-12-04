<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { TOKEN_PERMISSION, tokenPage, type Forge } from '#lib/forge.ts';

	let { forge, url, apiUrl = null }: { forge: Forge; url: string; apiUrl?: string | null } =
		$props();
	const page = $derived(tokenPage(forge, url, apiUrl));
</script>

{#if forge !== 'none'}
	<p class="muted help">
		Create {TOKEN_PERMISSION[forge]}{#if page}{' '}at
			<a href={page} target="_blank" rel="noreferrer">{new URL(page).host}</a>{/if}. It only
		opens pull requests; pushing still goes through the deploy key or HTTPS token.
	</p>
{/if}

<style>
	.help {
		margin: 0;
		font-size: 0.85em;
	}
</style>
