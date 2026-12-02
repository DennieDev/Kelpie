<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	// The mark follows the app theme; favicon.svg follows the system one, as a tab cannot see the app setting.
	let { size = 22, name = false }: { size?: number; name?: boolean } = $props();
</script>

<span class="logo">
	<svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
		<polygon class="cell" points="19.97,31.12 29.76,36.77 29.76,48.07 19.97,53.72 10.19,48.07 10.19,36.77" />
		<polygon class="cell" points="44.03,31.12 53.81,36.77 53.81,48.07 44.03,53.72 34.24,48.07 34.24,36.77" />
		<polygon class="cell honey" points="32.00,10.28 41.79,15.93 41.79,27.23 32.00,32.88 22.21,27.23 22.21,15.93" />
	</svg>
	{#if name}<span class="name">swarmer</span>{/if}
</span>

<style>
	.logo {
		display: inline-flex;
		align-items: center;
		gap: 0.55em;
	}
	svg {
		flex: none;
	}
	.cell {
		fill: var(--fg);
		stroke: var(--fg);
		stroke-width: 2.4;
		stroke-linejoin: round;
	}
	/* The brand colour lives in the mark only; amber in the UI itself means a warning. */
	.honey {
		fill: light-dark(#d98a0b, #f5a524);
		stroke: light-dark(#d98a0b, #f5a524);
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
