<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import Badge from './Badge.svelte';
	import { ago } from '../format';
	import type { ServiceScan, Severity } from '../types';

	let { services, showStack = false }: { services: ServiceScan[]; showStack?: boolean } = $props();

	const levels: Severity[] = ['critical', 'high', 'medium', 'low'];
	const tones: Record<Severity, 'bad' | 'warn' | 'muted'> = {
		critical: 'bad',
		high: 'bad',
		medium: 'warn',
		low: 'muted',
		unknown: 'muted'
	};

	let selected = $state<string | undefined>();
	let minimum = $state<Severity>('high');
	let fixableOnly = $state(false);

	const withFindings = $derived(services.some((s) => s.findings));
	// Without a choice, open the service with the worst findings.
	const worst = $derived(
		services.reduce<ServiceScan | undefined>((best, s) => {
			if (!best) return s;
			for (const level of levels) {
				if (s.counts[level] !== best.counts[level]) {
					return s.counts[level] > best.counts[level] ? s : best;
				}
			}
			return best;
		}, undefined)
	);
	const current = $derived(
		withFindings ? (services.find((s) => s.service === selected) ?? worst) : undefined
	);
	const shown = $derived.by(() => {
		const allowed = levels.slice(0, levels.indexOf(minimum) + 1);
		return (current?.findings ?? []).filter(
			(f) => (minimum === 'low' || allowed.includes(f.severity)) && (!fixableOnly || f.fixed)
		);
	});

	function tagOf(image: string): string {
		const slash = image.lastIndexOf('/');
		const colon = image.lastIndexOf(':');
		return colon > slash ? image : `${image}:latest`;
	}
</script>

<table>
	<thead>
		<tr>
			{#if showStack}<th>Stack</th>{/if}
			<th>Service</th>
			<th>Image</th>
			{#each levels as level (level)}<th class="num">{level}</th>{/each}
			<th>Scanned</th>
		</tr>
	</thead>
	<tbody>
		{#each services as s (s.stack_id + s.service)}
			<tr class:current={withFindings && s === current}>
				{#if showStack}
					<td><a href="/stacks/{s.stack_id}?tab=vulnerabilities">{s.stack_name}</a></td>
				{/if}
				<td>
					{#if withFindings}
						<button class="link" onclick={() => (selected = s.service)}>{s.service}</button>
					{:else}
						{s.service}
					{/if}
				</td>
				<td title={s.digest ?? ''}><code>{tagOf(s.image)}</code></td>
				{#if s.error}
					<td colspan={levels.length}><span class="error">{s.error}</span></td>
				{:else if !s.scanned_at}
					<td colspan={levels.length} class="muted">Not scanned yet</td>
				{:else}
					{#each levels as level (level)}
						<td class="num">
							{#if s.counts[level]}
								<Badge value={String(s.counts[level])} tone={tones[level]} />
							{:else}
								<span class="muted">0</span>
							{/if}
						</td>
					{/each}
				{/if}
				<td class="muted">{ago(s.scanned_at)}</td>
			</tr>
		{/each}
	</tbody>
</table>

{#if current?.findings}
	<h3>
		{current.service}
		<span class="muted">{current.findings.length} {current.findings.length === 1 ? 'vulnerability' : 'vulnerabilities'}</span>
	</h3>
	<p class="filters">
		<label>
			Severity
			<select bind:value={minimum}>
				<option value="critical">critical</option>
				<option value="high">high and worse</option>
				<option value="medium">medium and worse</option>
				<option value="low">all</option>
			</select>
		</label>
		<label><input type="checkbox" bind:checked={fixableOnly} /> Only with a fix</label>
	</p>
	{#if shown.length}
		<table class="findings">
			<thead>
				<tr><th>Vulnerability</th><th>Severity</th><th>Package</th><th>Installed</th><th>Fixed in</th><th>Title</th></tr>
			</thead>
			<tbody>
				{#each shown as f (f.id + f.package + f.installed)}
					<tr>
						<td>
							{#if f.url}
								<a href={f.url} target="_blank" rel="noreferrer"><code>{f.id}</code></a>
							{:else}
								<code>{f.id}</code>
							{/if}
						</td>
						<td><Badge value={f.severity} tone={tones[f.severity]} /></td>
						<td title={f.target}><code>{f.package}</code></td>
						<td><code>{f.installed}</code></td>
						<td>{#if f.fixed}<code>{f.fixed}</code>{:else}<span class="muted">no fix yet</span>{/if}</td>
						<td class="muted">{f.title ?? ''}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	{:else}
		<p class="muted">Nothing matches these filters.</p>
	{/if}
{/if}

<style>
	.num {
		text-align: right;
	}
	tr.current td {
		background: var(--accent-soft);
	}
	.findings code {
		white-space: nowrap;
	}
	.filters {
		display: flex;
		gap: 1.5rem;
		align-items: center;
	}
</style>
