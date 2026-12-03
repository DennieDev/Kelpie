<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { page } from '$app/state';
	import Badge from '#lib/components/Badge.svelte';
	import EndpointPicker from '#lib/components/EndpointPicker.svelte';
	import HostUsage from '#lib/components/HostUsage.svelte';
	import Status from '#lib/components/Status.svelte';
	import { withEndpoint } from '#lib/endpoint.ts';
	import { poll } from '#lib/poll.svelte.ts';
	import type { Metrics, Node } from '#lib/types.ts';

	const endpoint = $derived(page.url.searchParams.get('endpoint'));
	const nodes = poll<Node[]>(() => withEndpoint('/nodes', endpoint));
	const metrics = poll<Metrics>(() => '/metrics', 30_000);
	const host = (id: string) =>
		metrics.data?.hosts.find((h) => h.node_id === id && (h.endpoint ?? null) === (endpoint ?? null));
	const threshold = $derived(metrics.data?.disk_alert_percent ?? 90);
</script>

<div class="page-header">
	<h1>Nodes</h1>
	<EndpointPicker />
</div>
<Status loading={nodes.loading && !nodes.data} error={nodes.error} />

{#if nodes.data}
	<table>
		<thead>
			<tr>
				<th>Hostname</th>
				<th>Role</th>
				<th>State</th>
				<th>Availability</th>
				<th>CPU</th>
				<th>Memory</th>
				<th>Disk</th>
				<th>Labels</th>
			</tr>
		</thead>
		<tbody>
			{#each nodes.data as n (n.id)}
				<tr>
					<td class="nowrap"><a href={withEndpoint(`/nodes/${n.id}`, endpoint)}>{n.hostname}</a></td>
					<td>
						<span class="badges">
							{n.role}
							{#if n.leader}<Badge value="leader" tone="ok" />{/if}
							{#if n.manager_reachability && n.manager_reachability !== 'reachable'}
								<Badge value={n.manager_reachability} />
							{/if}
						</span>
					</td>
					<td>
						<Badge value={n.state} />
						{#if n.message}<div class="muted">{n.message}</div>{/if}
					</td>
					<td><Badge value={n.availability} /></td>
					<td><HostUsage host={host(n.id)} part="cpu" {threshold} /></td>
					<td><HostUsage host={host(n.id)} part="memory" {threshold} /></td>
					<td><HostUsage host={host(n.id)} part="disk" {threshold} /></td>
					<td>
						{#each Object.entries(n.labels) as [k, v] (k)}
							<div><code>{k}={v}</code></div>
						{/each}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
{/if}

<style>
	.nowrap {
		white-space: nowrap;
	}
</style>
