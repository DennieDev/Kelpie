<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import Meter from './Meter.svelte';
	import Sparkline from './Sparkline.svelte';
	import { bytes } from '#lib/format.ts';
	import type { HostMetrics } from '#lib/types.ts';

	let {
		host,
		interval,
		threshold
	}: { host: HostMetrics; interval: number; threshold: number } = $props();

	const stats = $derived(host.stats);
	const memory = $derived(
		stats && stats.memory.total ? (stats.memory.used / stats.memory.total) * 100 : 0
	);
	const series = (pick: (p: HostMetrics['history'][number]) => number | null) =>
		host.history.flatMap((p) => {
			const value = pick(p);
			return value == null ? [] : [{ at: p.at, value }];
		});

	let now = $state(Date.now() / 1000);
	$effect(() => {
		const timer = setInterval(() => (now = Date.now() / 1000), 10_000);
		return () => clearInterval(timer);
	});
	const stale = $derived(host.at != null && now - host.at > interval * 2.5);

	function duration(seconds: number): string {
		const days = Math.floor(seconds / 86_400);
		const hours = Math.floor((seconds % 86_400) / 3600);
		if (days) return `${days}d ${hours}h`;
		const minutes = Math.floor((seconds % 3600) / 60);
		return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
	}
</script>

{#if stats}
	{#if stale || host.error}
		<p class="panel muted">
			{host.error ?? "The agent didn't answer."}
			{#if host.at}Figures from {new Date(host.at * 1000).toLocaleTimeString()}.{/if}
		</p>
	{/if}
	<div class="tiles">
		<div class="panel tile">
			<div class="head">
				<span class="name">CPU</span>
				<span class="value">{stats.cpu_percent.toFixed(0)}%</span>
			</div>
			<div class="muted sub">
				{stats.cpus} CPUs · load {stats.load.map((l) => l.toFixed(2)).join(' ')}
			</div>
			<Sparkline points={series((p) => p.cpu)} label="CPU usage" />
		</div>
		<div class="panel tile">
			<div class="head">
				<span class="name">Memory</span>
				<span class="value">{memory.toFixed(0)}%</span>
			</div>
			<div class="muted sub">
				{bytes(stats.memory.used)} of {bytes(stats.memory.total)}
				{#if stats.memory.swap_total}· swap {bytes(stats.memory.swap_used)}{/if}
			</div>
			<Sparkline points={series((p) => p.memory)} label="Memory usage" />
		</div>
		<div class="panel tile">
			<div class="head">
				<span class="name">Fullest disk</span>
				<span class="value">
					{#if host.history.length}{(host.history[host.history.length - 1].disk ?? 0).toFixed(0)}%{:else}–{/if}
				</span>
			</div>
			<div class="muted sub">Up {duration(stats.uptime)}</div>
			<Sparkline points={series((p) => p.disk)} label="Fullest disk usage" />
		</div>
	</div>

	<table class="filesystems">
		<thead>
			<tr><th>Filesystem</th><th>Type</th><th>Used</th><th>Size</th><th>Free</th></tr>
		</thead>
		<tbody>
			{#each stats.filesystems as fs (fs.path)}
				<tr>
					<td>
						<code>{fs.path}</code>
						{#if fs.docker}<span class="muted">Docker data</span>{/if}
					</td>
					<td class="muted">{fs.type}</td>
					<td>
						<span class="used">
							<Meter percent={fs.percent} label="{fs.path} used" warn={threshold - 10} bad={threshold || 101} />
							{fs.percent.toFixed(0)}%
							{#if threshold && fs.percent >= threshold}<span class="alert">almost full</span>{/if}
						</span>
					</td>
					<td>{bytes(fs.total)}</td>
					<td>{bytes(fs.free)}</td>
				</tr>
			{:else}
				<tr><td colspan="5" class="muted">The agent found no data filesystems.</td></tr>
			{/each}
		</tbody>
	</table>
{:else}
	<p class="panel muted">
		{host.error ?? 'Waiting for the first figures from the agent.'}
	</p>
{/if}

<style>
	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
		gap: 0.75rem;
		margin-bottom: 0.75rem;
	}
	.tile {
		margin: 0;
	}
	.head {
		display: flex;
		justify-content: space-between;
		align-items: baseline;
	}
	.name {
		font-weight: 500;
	}
	.value {
		font-size: 1.4rem;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
	.sub {
		font-size: 0.8rem;
		margin-bottom: 0.4rem;
	}
	.used {
		display: inline-flex;
		align-items: center;
		gap: 0.45rem;
		white-space: nowrap;
	}
	.alert {
		color: var(--bad);
		font-size: 0.8rem;
		font-weight: 500;
	}
	td .muted {
		margin-left: 0.4rem;
		font-size: 0.8rem;
	}
</style>
