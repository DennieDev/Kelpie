<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { page } from '$app/state';
	import { api, errorMessage } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import Status from '#lib/components/Status.svelte';
	import { poll } from '#lib/poll.svelte.ts';
	import type { Group, Role, RoleBinding, Stack, User } from '#lib/types.ts';

	const stackFilter = $derived(page.url.searchParams.get('stack') ?? '');
	const bindings = poll<RoleBinding[]>(
		() => (stackFilter ? `/role-bindings?stack_id=${stackFilter}` : '/role-bindings'),
		30_000
	);
	const users = poll<User[]>(() => '/users', 60_000);
	const groups = poll<Group[]>(() => '/groups', 60_000);
	const stacks = poll<Stack[]>(() => '/stacks', 60_000);

	const roles: { value: Role; summary: string }[] = [
		{ value: 'viewer', summary: 'See stacks, services, logs, and history.' },
		{ value: 'operator', summary: 'Also deploy, approve, roll back, and open terminals.' },
		{ value: 'editor', summary: 'Also edit files and secrets, and see environment variables.' },
		{ value: 'admin', summary: 'Everything, including settings and access.' }
	];

	let adding = $state(false);
	let subject = $state('');
	let role = $state<Role>('viewer');
	let scope = $state('');
	let error = $state<string | undefined>();

	$effect(() => {
		scope = stackFilter;
	});

	async function run(action: () => Promise<unknown>) {
		error = undefined;
		try {
			await action();
			await bindings.refresh();
		} catch (e) {
			error = errorMessage(e);
		}
	}

	function create(event: SubmitEvent) {
		event.preventDefault();
		const [kind, id] = subject.split(':');
		return run(async () => {
			await api.post('/role-bindings', {
				user_id: kind === 'user' ? id : null,
				group_id: kind === 'group' ? id : null,
				role,
				stack_id: scope || null
			});
			subject = '';
			adding = false;
		});
	}

	function changeRole(binding: RoleBinding, value: Role) {
		return run(() => api.patch(`/role-bindings/${binding.id}`, { role: value }));
	}

	function remove(binding: RoleBinding) {
		return run(() => api.delete(`/role-bindings/${binding.id}`));
	}

	const filterName = $derived(stacks.data?.find((s) => s.id === stackFilter)?.name);
</script>

<div class="intro">
	<p class="muted">
		A role on all stacks also covers cluster-wide pages such as nodes and networks. A role on one
		stack covers that stack, its services, and their logs. When someone has several roles, the
		highest one counts.
	</p>
	<button onclick={() => (adding = !adding)}>
		{#if adding}Close{:else}<Icon name="plus" size={14} />Give a role{/if}
	</button>
</div>

{#if adding}
	<form class="panel add" onsubmit={create}>
		<label>
			User or group
			<select bind:value={subject} required>
				<option value="" disabled>Choose…</option>
				<optgroup label="Groups">
					{#each groups.data ?? [] as g (g.id)}<option value="group:{g.id}">{g.name}</option>{/each}
				</optgroup>
				<optgroup label="Users">
					{#each users.data ?? [] as u (u.id)}<option value="user:{u.id}">{u.username}</option>{/each}
				</optgroup>
			</select>
		</label>
		<label>
			Role
			<select bind:value={role}>
				{#each roles as r (r.value)}<option value={r.value}>{r.value}</option>{/each}
			</select>
		</label>
		<label>
			On
			<select bind:value={scope}>
				<option value="">All stacks</option>
				{#each stacks.data ?? [] as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
			</select>
		</label>
		<button class="primary" type="submit">Give role</button>
		<p class="muted hint">{roles.find((r) => r.value === role)?.summary}</p>
	</form>
{/if}

{#if stackFilter}
	<p class="filter">
		Roles on <strong>{filterName ?? 'one stack'}</strong> · <a href="/access/bindings">show all</a>
	</p>
{/if}

<Status loading={bindings.loading && !bindings.data} error={bindings.error} />
{#if error}<p class="error">{error}</p>{/if}

{#if bindings.data}
	<table>
		<thead>
			<tr><th>Who</th><th>Role</th><th>On</th><th></th></tr>
		</thead>
		<tbody>
			{#each bindings.data as b (b.id)}
				<tr>
					<td>
						<strong>{b.subject}</strong>
						<span class="kind">{b.group_id ? 'group' : 'user'}</span>
					</td>
					<td>
						<select
							class="inline"
							value={b.role}
							aria-label="Role of {b.subject}"
							onchange={(e) => changeRole(b, (e.currentTarget as HTMLSelectElement).value as Role)}
						>
							{#each roles as r (r.value)}<option value={r.value}>{r.value}</option>{/each}
						</select>
					</td>
					<td>
						{#if b.stack_id}
							<a href="/stacks/{b.stack_id}">{b.stack_name}</a>
						{:else}
							<span class="muted">all stacks</span>
						{/if}
					</td>
					<td class="actions">
						<button class="link" onclick={() => remove(b)}>remove</button>
					</td>
				</tr>
			{:else}
				<tr><td colspan="4" class="muted">No roles given yet.</td></tr>
			{/each}
		</tbody>
	</table>
{/if}

<h2>What each role can do</h2>
<dl class="kv panel">
	{#each roles as r (r.value)}
		<dt>{r.value}</dt>
		<dd>{r.summary}</dd>
	{/each}
</dl>

<style>
	.intro {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1.5rem;
		margin-bottom: 1rem;
	}
	.intro p {
		margin: 0;
		max-width: 70ch;
	}
	.add {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 14rem)) auto;
		align-items: end;
		gap: 0.75rem;
		margin-bottom: 1rem;
	}
	.add label {
		display: grid;
		gap: 0.3rem;
		font-weight: 500;
	}
	.add select {
		width: 100%;
	}
	.add button {
		justify-self: start;
	}
	.add .hint {
		grid-column: 1 / -1;
		margin: 0;
	}
	.filter {
		margin: 0 0 0.75rem;
	}
	.kind {
		margin-left: 0.4rem;
		padding: 0 0.4rem;
		border-radius: 4px;
		background: var(--code);
		color: var(--muted);
		font-size: 0.75rem;
	}
	select.inline {
		padding: 0.15rem 0.4rem;
		border-color: transparent;
		background: transparent;
		cursor: pointer;
	}
	select.inline:hover {
		border-color: var(--border-strong);
	}
	.actions {
		text-align: right;
		width: 1%;
		white-space: nowrap;
	}
	dl.kv {
		max-width: 40rem;
	}
	dl.kv dt {
		font-weight: 500;
		color: var(--fg);
	}
	dl.kv dd {
		color: var(--muted);
	}
	@media (max-width: 720px) {
		.intro {
			flex-direction: column;
			align-items: flex-start;
		}
		.add {
			grid-template-columns: 1fr;
		}
	}
</style>
