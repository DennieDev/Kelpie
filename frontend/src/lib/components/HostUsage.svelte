<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import Meter from './Meter.svelte';
	import { bytes } from '#lib/format.ts';
	import type { HostMetrics } from '#lib/types.ts';

	let {
		host,
		part,
		threshold
	}: { host: HostMetrics | undefined; part: 'cpu' | 'memory' | 'disk'; threshold: number } =
		$props();

	const stats = $derived(host?.stats);
	const fullest = $derived(
		stats?.filesystems.reduce<(typeof stats.filesystems)[number] | undefined>(
			(a, b) => (a && a.percent >= b.percent ? a : b),
			undefined
		)
	);
	const memory = $derived(
		stats && stats.memory.total ? Math.round((stats.memory.used / stats.memory.total) * 100) : 0
	);
</script>

{#if !stats}
	<span class="muted" title={host?.error ?? undefined}>–</span>
{:else if part === 'cpu'}
	<span class="usage">
		<Meter percent={stats.cpu_percent} label="CPU" warn={80} bad={95} />
		<span>{stats.cpu_percent.toFixed(0)}%</span>
		<span class="muted">load {stats.load[0].toFixed(2)}</span>
	</span>
{:else if part === 'memory'}
	<span class="usage">
		<Meter percent={memory} label="Memory" warn={80} bad={95} />
		<span>{memory}%</span>
		<span class="muted">{bytes(stats.memory.used)} of {bytes(stats.memory.total)}</span>
	</span>
{:else if fullest}
	<span class="usage">
		<Meter percent={fullest.percent} label="Fullest disk" warn={threshold - 10} bad={threshold || 101} />
		<span>{fullest.percent.toFixed(0)}%</span>
		<span class="muted" title={stats.filesystems.map((fs) => `${fs.path} ${fs.percent.toFixed(0)}%`).join('\n')}><code>{fullest.path}</code>{#if stats.filesystems.length > 1} +{stats.filesystems.length - 1}{/if}</span>
	</span>
{:else}
	<span class="muted">–</span>
{/if}

<style>
	.usage {
		display: inline-flex;
		align-items: center;
		gap: 0.45rem;
		white-space: nowrap;
	}
	.usage code {
		font-size: 0.8rem;
	}
</style>
