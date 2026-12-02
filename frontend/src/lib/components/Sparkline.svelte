<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	let {
		points,
		label,
		format = (v: number) => `${v.toFixed(0)}%`
	}: {
		points: { at: number; value: number }[];
		label: string;
		format?: (value: number) => string;
	} = $props();

	const W = 240;
	const H = 48;
	const PAD = 3;

	let hover = $state<number | undefined>();

	// Percentages share a fixed 0-100 scale, so a flat line at 5% never looks like a spike.
	const max = $derived(Math.max(100, ...points.map((p) => p.value)));
	const span = $derived(points.length > 1 ? points[points.length - 1].at - points[0].at : 1);
	const x = (at: number) =>
		points.length > 1 ? PAD + ((at - points[0].at) / span) * (W - 2 * PAD) : W / 2;
	const y = (value: number) => H - PAD - (value / max) * (H - 2 * PAD);
	const line = $derived(points.map((p) => `${x(p.at).toFixed(1)},${y(p.value).toFixed(1)}`).join(' '));
	const area = $derived(
		points.length > 1
			? `M${x(points[0].at)},${H - PAD} L${line.replaceAll(' ', ' L')} L${x(points[points.length - 1].at)},${H - PAD} Z`
			: ''
	);
	const shown = $derived(hover !== undefined ? points[hover] : undefined);

	function move(event: PointerEvent) {
		const box = (event.currentTarget as SVGElement).getBoundingClientRect();
		const at = points[0].at + ((event.clientX - box.left) / box.width) * span;
		let best = 0;
		for (let i = 1; i < points.length; i++) {
			if (Math.abs(points[i].at - at) < Math.abs(points[best].at - at)) best = i;
		}
		hover = best;
	}

	const time = (at: number) =>
		new Date(at * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
</script>

<div class="spark">
	{#if points.length > 1}
		<svg
			viewBox="0 0 {W} {H}"
			preserveAspectRatio="none"
			role="img"
			aria-label="{label}, last {Math.round(span / 60)} minutes"
			onpointermove={move}
			onpointerleave={() => (hover = undefined)}
		>
			<path class="area" d={area} />
			<polyline class="line" points={line} vector-effect="non-scaling-stroke" />
			{#if shown}
				<line class="cursor" x1={x(shown.at)} x2={x(shown.at)} y1="0" y2={H} vector-effect="non-scaling-stroke" />
			{/if}
		</svg>
		<span class="readout" class:visible={shown}>
			{#if shown}{format(shown.value)} at {time(shown.at)}{/if}
		</span>
	{:else}
		<span class="muted empty">Collecting…</span>
	{/if}
</div>

<style>
	.spark {
		position: relative;
	}
	svg {
		display: block;
		width: 100%;
		height: 48px;
		overflow: visible;
		cursor: crosshair;
	}
	.line {
		fill: none;
		stroke: var(--accent);
		stroke-width: 2;
		stroke-linejoin: round;
	}
	.area {
		fill: color-mix(in srgb, var(--accent) 12%, transparent);
	}
	.cursor {
		stroke: var(--border-strong);
		stroke-width: 1;
	}
	.readout {
		display: block;
		min-height: 1.2em;
		font-size: 0.75rem;
		color: var(--muted);
		visibility: hidden;
	}
	.readout.visible {
		visibility: visible;
	}
	.empty {
		display: block;
		height: 48px;
		line-height: 48px;
		font-size: 0.8rem;
	}
</style>
