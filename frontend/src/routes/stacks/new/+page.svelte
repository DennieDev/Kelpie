<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import CodeEditor from '#lib/components/CodeEditor.svelte';
	import Crumbs from '#lib/components/Crumbs.svelte';
	import Status from '#lib/components/Status.svelte';
	import { LOCAL } from '#lib/endpoint.ts';
	import { poll } from '#lib/poll.svelte.ts';
	import type { DeployMode, Endpoint, Repository, SaveResult, Stack } from '#lib/types.ts';

	const repositories = poll<Repository[]>(() => '/repositories', 60_000);
	const endpoints = poll<Endpoint[]>(() => '/endpoints', 60_000);

	let name = $state('');
	let type = $state<Stack['type']>('swarm');
	let endpoint = $state(LOCAL);
	let repositoryId = $state('');
	let deploy = $state<DeployMode>('manual');
	let message = $state('');
	let compose = $state('services:\n  app:\n    image: \n');
	let busy = $state(false);
	let error = $state<string | undefined>();
	let pullRequest = $state<string | undefined>();

	const valid = $derived(/^[a-z0-9][a-z0-9_-]{0,62}$/.test(name));
	// Swarm stacks need a Swarm; any Docker host runs a Compose project.
	const choices = $derived((endpoints.data ?? []).filter((e) => type === 'compose' || e.swarm));
	const repository = $derived(repositories.data?.find((r) => r.id === repositoryId));

	$effect(() => {
		if (!repositoryId) repositoryId = repositories.data?.[0]?.id ?? '';
	});
	$effect(() => {
		if (endpoint !== LOCAL && !choices.some((e) => e.name === endpoint)) endpoint = LOCAL;
	});

	async function create(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		error = undefined;
		try {
			const result = await api.post<SaveResult>('/stacks', {
				name,
				repository_id: repositoryId,
				type,
				endpoint: endpoint === LOCAL ? null : endpoint,
				compose,
				deploy,
				message: message || null
			});
			if (result.pull_request_url) {
				pullRequest = result.pull_request_url;
				return;
			}
			const stacks = await api.get<Stack[]>('/stacks');
			const stack = stacks.find((s) => s.name === name && !s.removed_at);
			await goto(stack ? `/stacks/${stack.id}` : '/stacks');
		} catch (e) {
			error = errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<Crumbs items={[{ href: '/stacks', label: 'Stacks' }]} />
<h1>New stack</h1>
<p class="muted">
	Kelpie commits a folder with the compose file and a <code>kelpie.yaml</code> to the
	repository. From then on the stack is managed like any other.
</p>

<Status loading={repositories.loading && !repositories.data} error={repositories.error} />
{#if pullRequest}
	<div class="panel">
		<p>
			Opened a pull request for {name}:
			<a href={pullRequest} target="_blank" rel="noreferrer">{pullRequest}</a>
		</p>
		<p class="muted">The stack appears in Kelpie once it's merged.</p>
	</div>
{:else if repositories.data?.length === 0}
	<div class="panel">
		<p>
			Stacks live in a git repository, and there is none yet. <a href="/repositories?add"
				>Add a repository</a
			>
			first, then come back here.
		</p>
		<p class="muted">
			A new, empty repository works: Kelpie pushes a first commit with the stacks folder. Give
			it a deploy key or token with write access.
		</p>
	</div>
{:else if repositories.data}
	<form class="panel" onsubmit={create}>
		<div class="grid">
			<label>
				Name
				<input bind:value={name} required autocomplete="off" placeholder="blog" />
				{#if name && !valid}
					<span class="hint error">Lowercase letters, digits, dashes and underscores.</span>
				{/if}
			</label>
			<label>
				Repository
				<select bind:value={repositoryId} required>
					{#each repositories.data as r (r.id)}
						<option value={r.id}>{r.name}</option>
					{/each}
				</select>
				{#if repository}
					<span class="hint muted">
						<code>{repository.stacks_root ? `${repository.stacks_root}/` : ''}{name || '…'}</code>
						on <code>{repository.branch}</code>
					</span>
				{/if}
			</label>
			<label>
				Type
				<select bind:value={type}>
					<option value="swarm">Swarm stack</option>
					<option value="compose">Compose project</option>
				</select>
			</label>
			{#if choices.length}
				<label>
					Endpoint
					<select bind:value={endpoint}>
						<option value={LOCAL}>local</option>
						{#each choices as e (e.id)}
							<option value={e.name}>{e.name}{e.connected ? '' : ' (disconnected)'}</option>
						{/each}
					</select>
				</label>
			{/if}
			<label>
				Deploys
				<select bind:value={deploy}>
					<option value="manual">Only when asked</option>
					<option value="approve">New revisions after approval</option>
					<option value="auto">New revisions automatically</option>
				</select>
			</label>
			<label>
				Commit message
				<input bind:value={message} placeholder="Add {name || 'stack'}" />
			</label>
		</div>
		<CodeEditor bind:value={compose} path="compose.yaml" />
		{#if repository?.default_edit_mode === 'pr'}
			<p class="muted">This repository takes changes as pull requests, so this opens one.</p>
		{:else if deploy === 'auto'}
			<p class="muted">The stack is deployed as soon as it is committed.</p>
		{/if}
		<p class="actions">
			<button type="submit" class="primary" disabled={busy || !valid || !repositoryId}>
				Create stack
			</button>
			<a class="button" href="/stacks">Cancel</a>
		</p>
	</form>
{/if}
{#if error}<p class="error">{error}</p>{/if}

<style>
	.panel p {
		margin: 0;
	}
	.panel p + p {
		margin-top: 0.4rem;
	}
	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr));
		gap: 0.9rem;
		margin-bottom: 1rem;
	}
	.hint {
		display: block;
		font-size: 0.85rem;
		margin-top: 0.25rem;
	}
	form .muted,
	form .actions {
		margin-top: 1rem;
	}
	.actions a {
		margin-left: 0.5rem;
	}
</style>
