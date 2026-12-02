<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	let {
		percent,
		label,
		warn = 80,
		bad = 90
	}: { percent: number; label: string; warn?: number; bad?: number } = $props();

	const tone = $derived(percent >= bad ? 'bad' : percent >= warn ? 'warn' : 'ok');
	const width = $derived(Math.min(100, Math.max(0, percent)));
</script>

<span class="meter {tone}" role="meter" aria-label={label} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100}>
	<span class="fill" style:width="{width}%"></span>
</span>

<style>
	.meter {
		display: inline-block;
		width: 4.5rem;
		height: 6px;
		border-radius: 3px;
		background: color-mix(in srgb, var(--muted) 18%, transparent);
		overflow: hidden;
		vertical-align: middle;
	}
	.fill {
		display: block;
		height: 100%;
		border-radius: 3px;
		background: var(--tone);
	}
	.ok {
		--tone: var(--accent);
	}
	.warn {
		--tone: var(--warn);
	}
	.bad {
		--tone: var(--bad);
	}
</style>
