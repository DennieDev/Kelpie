<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, errorMessage } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import Status from '#lib/components/Status.svelte';
	import { ago } from '#lib/format.ts';
	import { poll } from '#lib/poll.svelte.ts';
	import type { RegistryCredential } from '#lib/types.ts';

	const registries = poll<RegistryCredential[]>(() => '/registries', 60_000);

	let host = $state('');
	let username = $state('');
	let password = $state('');
	let error = $state<string | undefined>();
	let checks = $state<Record<string, { ok: boolean; error: string | null }>>({});
	let changing = $state<Record<string, string>>({});
	let adding = $state(false);

	async function run(action: () => Promise<unknown>) {
		error = undefined;
		try {
			await action();
			await registries.refresh();
		} catch (e) {
			error = errorMessage(e);
		}
	}

	function create(event: SubmitEvent) {
		event.preventDefault();
		return run(async () => {
			await api.post('/registries', { host, username, password });
			host = username = password = '';
			adding = false;
		});
	}

	function savePassword(r: RegistryCredential) {
		return run(async () => {
			await api.patch(`/registries/${r.id}`, { password: changing[r.id] });
			delete changing[r.id];
		});
	}

	function remove(r: RegistryCredential) {
		if (!confirm(`Remove the credentials for ${r.host}?`)) return;
		return run(() => api.delete(`/registries/${r.id}`));
	}

	async function check(r: RegistryCredential) {
		checks[r.id] = await api.post(`/registries/${r.id}/check`);
	}
</script>

<div class="intro">
	<div>
		<h1>Registries</h1>
		<p class="muted">
			Credentials for private registries. Kelpie uses them to check that images exist before a
			deploy, to look for image updates, and passes them to Swarm so every node can pull. Use
			<code>docker.io</code> for Docker Hub; a login there also raises its pull rate limit.
		</p>
	</div>
	{#if !adding}
		<button onclick={() => (adding = true)}><Icon name="plus" size={14} />Add credentials</button>
	{/if}
</div>

{#if adding}
	<form class="panel add" onsubmit={create}>
		<label>
			Registry
			<input bind:value={host} placeholder="ghcr.io" required autocomplete="off" />
		</label>
		<label>
			Username
			<input bind:value={username} required autocomplete="off" />
		</label>
		<label>
			Password or token
			<input type="password" bind:value={password} required autocomplete="off" />
		</label>
		<div class="buttons">
			<button class="primary" type="submit">Add</button>
			<button type="button" onclick={() => (adding = false)}>Cancel</button>
		</div>
	</form>
{/if}

<Status loading={registries.loading && !registries.data} error={registries.error} />
{#if error}<p class="error">{error}</p>{/if}

{#if registries.data}
	<table>
		<thead><tr><th>Registry</th><th>Username</th><th>Added</th><th></th></tr></thead>
		<tbody>
			{#each registries.data as r (r.id)}
				<tr>
					<td>
						<code>{r.host}</code>
						{#if checks[r.id]}
							{#if checks[r.id].ok}<div class="check ok small">Login works.</div>
							{:else}<div class="check error small">{checks[r.id].error}</div>{/if}
						{/if}
					</td>
					<td>{r.username}</td>
					<td class="muted">{ago(r.created_at)}</td>
					<td class="actions">
						{#if r.id in changing}
							<form class="change" onsubmit={(e) => (e.preventDefault(), savePassword(r))}>
								<input
									type="password"
									bind:value={changing[r.id]}
									placeholder="New password or token"
									aria-label="New password or token for {r.host}"
									autocomplete="off"
								/>
								<button class="small primary" type="submit" disabled={!changing[r.id]}>Save</button>
								<button class="small" type="button" onclick={() => delete changing[r.id]}>Cancel</button>
							</form>
						{:else}
							<button class="link" onclick={() => check(r)}>check</button>
							<button class="link" onclick={() => (changing[r.id] = '')}>change password</button>
							<button class="link" onclick={() => remove(r)}>remove</button>
						{/if}
					</td>
				</tr>
			{:else}
				<tr><td colspan="4" class="muted">No credentials yet. Public images work without any.</td></tr>
			{/each}
		</tbody>
	</table>
{/if}

<style>
	.intro {
		display: flex;
		align-items: flex-start;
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
	.add input {
		width: 100%;
	}
	.buttons {
		display: flex;
		gap: 0.5rem;
	}
	.actions {
		text-align: right;
		width: 1%;
		white-space: nowrap;
	}
	.actions button + button {
		margin-left: 0.75rem;
	}
	.change {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
	}
	.change input {
		padding: 0.2rem 0.5rem;
		width: 14rem;
	}
	.change button + button {
		margin-left: 0;
	}
	.small {
		font-size: 0.85em;
	}
	.ok {
		color: var(--ok);
	}
	/* Line up with the text inside the padded <code> pill above, with some air between. */
	.check {
		margin-top: 0.3rem;
		padding-left: 0.35rem;
	}
	@media (max-width: 900px) {
		.intro {
			flex-direction: column;
		}
		.add {
			grid-template-columns: 1fr;
		}
	}
</style>
