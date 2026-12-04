<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	// The mark follows the app theme; favicon.svg follows the system one, as a tab cannot see the app setting.
	import { branding } from '../branding.svelte';

	let { size = 22, name = false }: { size?: number; name?: boolean } = $props();

	// Below 24px the regular cuts under the ears close up, so small sizes get wider gaps and a larger nose.
	let small = $derived(size <= 24);
</script>

<span class="logo">
	{#if branding.logo_url}
		<img src={branding.logo_url} width={size} height={size} alt="" />
	{:else}
		<svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
			{#if small}
				<path class="ink" d="M11 24.6 L17 2 L27 18 Z M53 24.6 L47 2 L37 18 Z" />
			{:else}
				<path class="ink" d="M11 26.5 L17 3 L28.5 19.5 Z M53 26.5 L47 3 L35.5 19.5 Z" />
			{/if}
			<path class="ink" d="M10 30 L32 21 L54 30 L43.5 47 L35.5 58.5 Q32 62 28.5 58.5 L20.5 47 Z" />
			{#if small}
				<path class="brand" d="M26 47 L38 47 L32 54.5 Z" />
			{:else}
				<path class="brand" d="M27.5 48.5 L36.5 48.5 L32 54 Z" />
			{/if}
		</svg>
	{/if}
	{#if name}<span class="name">{branding.title ?? 'kelpie'}</span>{/if}
</span>

<style>
	.logo {
		display: inline-flex;
		align-items: center;
		gap: 0.55em;
	}
	svg,
	img {
		flex: none;
	}
	img {
		object-fit: contain;
	}
	path {
		stroke-linejoin: round;
	}
	.ink {
		fill: var(--fg);
		stroke: var(--fg);
		stroke-width: 1.5;
	}
	/* The brand colour lives in the mark only; amber in the UI itself means a warning. */
	.brand {
		fill: light-dark(#d98a0b, #f5a524);
		stroke: light-dark(#d98a0b, #f5a524);
		stroke-width: 2.5;
	}
	.name {
		font-family: var(--mono);
		font-weight: 600;
		letter-spacing: -0.02em;
		/* Fonts put the letters at different heights in their line box; trimming it to the
		   capitals centres the name on the mark whatever the font. */
		text-box: trim-both cap alphabetic;
	}
</style>
