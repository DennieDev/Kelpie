<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	// The mark follows the app theme; favicon.svg follows the system one, as a tab cannot see the app setting.
	let { size = 22, name = false }: { size?: number; name?: boolean } = $props();
</script>

<span class="logo">
	<svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
		<rect class="bar" x="10" y="7" width="10" height="50" rx="3" />
		<rect class="bar" x="37.5" y="7" width="16" height="7" rx="2.5" />
		<rect class="bar" x="29.75" y="17.75" width="16" height="7" rx="2.5" />
		<rect class="bar brand" x="22" y="28.5" width="16" height="7" rx="2.5" />
		<rect class="bar" x="29.75" y="39.25" width="16" height="7" rx="2.5" />
		<rect class="bar" x="37.5" y="50" width="16" height="7" rx="2.5" />
	</svg>
	{#if name}<span class="name">kelpie</span>{/if}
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
	.bar {
		fill: var(--fg);
	}
	/* The brand colour lives in the mark only; amber in the UI itself means a warning. */
	.brand {
		fill: light-dark(#d98a0b, #f5a524);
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
