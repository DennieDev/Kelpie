<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, errorMessage } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import Status from '#lib/components/Status.svelte';
	import { poll } from '#lib/poll.svelte.ts';
	import type { Group, User } from '#lib/types.ts';

	const groups = poll<Group[]>(() => '/groups', 30_000);
	const users = poll<User[]>(() => '/users', 60_000);

	let creating = $state(false);
	let name = $state('');
	let description = $state('');
	let error = $state<string | undefined>();

	async function run(action: () => Promise<unknown>) {
		error = undefined;
		try {
			await action();
			await groups.refresh();
		} catch (e) {
			error = errorMessage(e);
		}
	}

	function create(event: SubmitEvent) {
		event.preventDefault();
		return run(async () => {
			await api.post('/groups', { name, description });
			name = '';
			description = '';
			creating = false;
		});
	}

	function nonMembers(group: Group): User[] {
		const ids = new Set(group.members.map((m) => m.user_id));
		return (users.data ?? []).filter((u) => !ids.has(u.id));
	}

	function addMember(group: Group, select: HTMLSelectElement) {
		const userId = select.value;
		select.value = '';
		if (userId) return run(() => api.put(`/groups/${group.id}/members/${userId}`));
	}

	function removeMember(group: Group, userId: string) {
		return run(() => api.delete(`/groups/${group.id}/members/${userId}`));
	}

	function removeGroup(group: Group) {
		if (!confirm(`Delete group ${group.name}? Roles given to it are removed too.`)) return;
		return run(() => api.delete(`/groups/${group.id}`));
	}
</script>

<div class="intro">
	<p class="muted">
		Members come from a login provider's groups claim (see
		<a href="/access/providers">Login providers</a>) or are added here by hand. Hand-added members
		stay when the claim changes. Give a group roles under <a href="/access/bindings">Roles</a>.
	</p>
	<button onclick={() => (creating = !creating)}>
		{#if creating}Close{:else}<Icon name="plus" size={14} />New group{/if}
	</button>
</div>

{#if creating}
	<form class="panel add" onsubmit={create}>
		<label>
			Name
			<input bind:value={name} required maxlength="100" autocomplete="off" />
		</label>
		<label class="grow">
			<span>Description <span class="muted">(optional)</span></span>
			<input bind:value={description} maxlength="500" autocomplete="off" />
		</label>
		<button class="primary" type="submit">Create</button>
	</form>
{/if}

<Status loading={groups.loading && !groups.data} error={groups.error} />
{#if error}<p class="error">{error}</p>{/if}

{#if groups.data}
	<table>
		<thead>
			<tr><th>Group</th><th>Members</th><th></th></tr>
		</thead>
		<tbody>
			{#each groups.data as g (g.id)}
				<tr>
					<td class="group">
						<strong>{g.name}</strong>
						{#if g.description}<div class="muted">{g.description}</div>{/if}
					</td>
					<td>
						<div class="members">
							{#each g.members as m (m.user_id)}
								<span class="chip" class:synced={m.synced}>
									{m.username}
									{#if m.synced}<span class="tag" title="From the login provider">synced</span>{/if}
									<button
										class="drop"
										title="Remove {m.username} from {g.name}"
										aria-label="Remove {m.username} from {g.name}"
										onclick={() => removeMember(g, m.user_id)}
									>
										&times;
									</button>
								</span>
							{/each}
							{#if nonMembers(g).length}
								<select
									class="adder"
									aria-label="Add a member to {g.name}"
									onchange={(e) => addMember(g, e.currentTarget)}
								>
									<option value="">+ Add</option>
									{#each nonMembers(g) as u (u.id)}<option value={u.id}>{u.username}</option>{/each}
								</select>
							{:else if !g.members.length}
								<span class="muted">No members.</span>
							{/if}
						</div>
					</td>
					<td class="actions">
						<button class="link" onclick={() => removeGroup(g)}>delete</button>
					</td>
				</tr>
			{:else}
				<tr><td colspan="3" class="muted">No groups yet.</td></tr>
			{/each}
		</tbody>
	</table>
{/if}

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
		display: flex;
		align-items: flex-end;
		gap: 0.75rem;
		margin-bottom: 1rem;
	}
	.add label {
		display: grid;
		gap: 0.3rem;
		font-weight: 500;
	}
	.add .grow {
		flex: 1;
		max-width: 32rem;
	}
	.group {
		width: 30%;
	}
	.members {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.35rem;
	}
	.chip {
		display: inline-flex;
		align-items: center;
		gap: 0.3rem;
		padding: 0.05rem 0.2rem 0.05rem 0.55rem;
		border: 1px solid var(--border);
		border-radius: 999px;
		background: var(--panel-alt);
		line-height: 1.6;
	}
	.tag {
		color: var(--muted);
		font-size: 0.72rem;
	}
	.drop {
		width: 1.15rem;
		height: 1.15rem;
		justify-content: center;
		padding: 0;
		border: none;
		border-radius: 50%;
		background: none;
		color: var(--muted);
		font-size: 0.95rem;
		line-height: 1;
	}
	.drop:hover:not(:disabled) {
		background: var(--code);
		color: var(--bad);
	}
	select.adder {
		padding: 0.05rem 0.4rem;
		border-style: dashed;
		border-radius: 999px;
		background: transparent;
		color: var(--accent);
		font-size: 0.85rem;
		cursor: pointer;
	}
	.actions {
		text-align: right;
		width: 1%;
		white-space: nowrap;
	}
	@media (max-width: 720px) {
		.intro,
		.add {
			flex-direction: column;
			align-items: stretch;
		}
	}
</style>
