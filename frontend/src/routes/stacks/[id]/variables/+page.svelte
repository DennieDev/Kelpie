<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import Crumbs from '#lib/components/Crumbs.svelte';
	import { page } from '$app/state';
	import { api, ApiError, errorMessage } from '#lib/api.ts';
	import { parseDotenv, referenced, VARIABLE_NAME, writeDotenv } from '#lib/dotenv.ts';
	import { can } from '#lib/session.svelte.ts';
	import type { SaveResult, SecretsData, SopsInfo, Stack, StackFiles } from '#lib/types.ts';

	const ENV_FILE = '.env';
	const COMPOSE_FILES = ['compose.yaml', 'compose.yml', 'docker-compose.yaml', 'docker-compose.yml'];
	const EXAMPLE = `services:
  app:
    secrets:
      - db_password            # 1. as a file: /run/secrets/db_password
    environment:
      API_KEY: \${API_KEY}      # 2. as an environment variable

secrets:
  db_password:
    environment: DB_PASSWORD   # the key in secrets.env`;

	const id = $derived(page.params.id ?? '');
	const tab = $derived(page.url.searchParams.get('tab') ?? 'variables');
	const editable = $derived(can('editor', id));

	let stack = $state<Stack | undefined>();
	let sops = $state<SopsInfo | undefined>();
	let error = $state<string | undefined>();
	let saved = $state<SaveResult | undefined>();

	// Plain variables, in .env
	let filesBase = $state('');
	let envSource = $state<string | null>(null);
	let compose = $state('');
	let plain = $state<Record<string, string>>({});
	let plainOriginal = $state<Record<string, string>>({});
	let plainName = $state('');
	let plainValue = $state('');
	let plainMessage = $state('');
	let plainBusy = $state(false);
	const plainDirty = $derived(JSON.stringify(plain) !== JSON.stringify(plainOriginal));
	const plainKeys = $derived(Object.keys(plain).sort());

	// Encrypted variables, in secrets.env
	let base = $state('');
	let keys = $state<string[]>([]);
	let values = $state<Record<string, string> | null>(null);
	let external = $state<string[]>([]);
	let edits = $state<Record<string, string>>({});
	let removed = $state<string[]>([]);
	let newKey = $state('');
	let newValue = $state('');
	let message = $state('');
	let busy = $state(false);
	const dirty = $derived(Object.keys(edits).length > 0 || removed.length > 0);
	const shown = $derived([...new Set([...keys, ...Object.keys(edits)])].sort());

	function usedSecret(key: string): boolean {
		return (
			referenced(compose, key) ||
			new RegExp(`^\\s*environment:\\s*["']?${key}["']?\\s*$`, 'm').test(compose)
		);
	}

	async function load(reveal = false) {
		error = undefined;
		try {
			const [s, info, files, data] = await Promise.all([
				api.get<Stack>(`/stacks/${id}`),
				api.get<SopsInfo>('/settings/sops'),
				api.get<StackFiles>(`/stacks/${id}/files`),
				api.get<SecretsData>(`/stacks/${id}/secrets?reveal=${reveal}`)
			]);
			stack = s;
			sops = info;
			filesBase = files.commit;
			envSource = files.files.find((f) => f.path === ENV_FILE)?.content ?? null;
			compose =
				COMPOSE_FILES.map((name) => files.files.find((f) => f.path === name)?.content).find(
					(c) => c != null
				) ?? '';
			plainOriginal = parseDotenv(envSource ?? '');
			plain = { ...plainOriginal };
			base = data.commit;
			keys = data.keys;
			values = data.values;
			external = data.external;
			edits = {};
			removed = [];
		} catch (e) {
			error = errorMessage(e);
		}
	}

	$effect(() => {
		id;
		load();
	});

	function validName(name: string): boolean {
		if (VARIABLE_NAME.test(name)) return true;
		error = 'Use letters, digits and underscores, not starting with a digit.';
		return false;
	}

	function addPlain() {
		const name = plainName.trim();
		if (!validName(name)) return;
		if (shown.includes(name)) {
			error = `${name} is already an encrypted variable; remove it there first.`;
			return;
		}
		error = undefined;
		plain[name] = plainValue;
		plainName = '';
		plainValue = '';
	}

	async function savePlain() {
		plainBusy = true;
		error = undefined;
		const content = writeDotenv(envSource ?? '', plain);
		try {
			saved = await api.post<SaveResult>(`/stacks/${id}/files`, {
				base_commit: filesBase,
				changes: [{ path: ENV_FILE, content: content === '' && envSource !== null ? null : content }],
				message: plainMessage.trim() || `Update variables in ${stack?.name ?? 'stack'}`
			});
			plainMessage = '';
			await load();
		} catch (e) {
			error =
				e instanceof ApiError && e.status === 409
					? 'The stack changed in git since you loaded it. Reload and apply your change again.'
					: errorMessage(e);
		} finally {
			plainBusy = false;
		}
	}

	function add() {
		const key = newKey.trim();
		if (!validName(key)) return;
		if (key in plain) {
			error = `${key} is already a plain variable; remove it there first.`;
			return;
		}
		error = undefined;
		edits[key] = newValue;
		removed = removed.filter((k) => k !== key);
		newKey = '';
		newValue = '';
	}

	function remove(key: string) {
		delete edits[key];
		if (keys.includes(key)) removed = [...removed, key];
	}

	async function save() {
		busy = true;
		error = undefined;
		try {
			saved = await api.post<SaveResult>(`/stacks/${id}/secrets`, {
				base_commit: base,
				set: edits,
				remove: removed,
				message: message.trim() || null
			});
			message = '';
			await load();
		} catch (e) {
			error =
				e instanceof ApiError && e.status === 409
					? 'The secrets changed in git since you loaded them. Reload and apply your change again.'
					: errorMessage(e);
		} finally {
			busy = false;
		}
	}
</script>

<Crumbs
	items={[
		{ href: '/stacks', label: 'Stacks' },
		{ href: `/stacks/${id}`, label: stack?.name ?? 'Stack' }
	]}
/>

<h1>Variables &amp; secrets{stack ? ` for ${stack.name}` : ''}</h1>

{#if saved}
	<div class="panel notice">
		{#if saved.pull_request_url}
			Opened a pull request: <a href={saved.pull_request_url}>{saved.pull_request_url}</a>. The
			values below are still those on the main branch.
		{:else}
			Committed <code>{saved.commit.slice(0, 10)}</code>; {saved.queued_deployments} deployment(s)
			queued.
		{/if}
	</div>
{/if}

<nav class="tabs">
	<a href="?tab=variables" class:active={tab === 'variables'}>
		Variables <span class="count">{plainKeys.length}</span>{#if plainDirty}<span class="dot" title="Unsaved changes"></span>{/if}
	</a>
	<a href="?tab=encrypted" class:active={tab === 'encrypted'}>
		Encrypted <span class="count">{shown.length}</span>{#if dirty}<span class="dot" title="Unsaved changes"></span>{/if}
	</a>
	{#if external.length}
		<a href="?tab=swarm" class:active={tab === 'swarm'}>
			Swarm secrets <span class="count">{external.length}</span>
		</a>
	{/if}
</nav>

{#if error}<p class="error">{error}</p>{/if}

{#if tab === 'encrypted'}
	{#if sops && !sops.available}
		<p class="error">
			KELPIE_AGE_KEY is not set, so Kelpie can't read or write encrypted variables. Generate one with
			<code>kelpie generate-age-key</code>.
		</p>
	{:else}
		<p class="intro">
			For passwords, tokens and keys. Encrypted with SOPS in <code>{stack?.path}/secrets.env</code>
			and decrypted only when deploying. Use one like a plain variable, for instance
			<code>{'API_KEY: ${API_KEY}'}</code> under <code>environment:</code>; nothing else is needed.
		</p>
		<details class="help">
			<summary>Passing one as a file instead</summary>
			<p>A service gets a value in one of two ways, shown here for <code>DB_PASSWORD</code> and <code>API_KEY</code>:</p>
			<pre class="example">{EXAMPLE}</pre>
			<p>
				The first turns the value into a Swarm secret: it reaches the container as a file and stays
				out of <code>docker inspect</code>. Use it for programs that can read a password from a
				file, often through a variable ending in <code>_FILE</code>.
			</p>
			{#if sops?.recipient}
				<p>
					Kelpie's public key: <code class="key">{sops.recipient}</code>. Add it to the repository's
					<code>.sops.yaml</code> next to your own key so both of you can decrypt.
				</p>
			{/if}
		</details>

		<table>
			<thead>
				<tr>
					<th class="name">Name</th>
					<th>
						Value
						{#if values === null && keys.length && editable}
							<button class="link" onclick={() => load(true)}>reveal</button>
						{/if}
					</th>
					<th class="actions"></th>
				</tr>
			</thead>
			<tbody>
				{#each shown as key (key)}
					<tr class:removed={removed.includes(key)}>
						<td>
							<code>{key}</code>
							{#if compose && keys.includes(key) && !usedSecret(key)}
								<span class="unused" title="Add {'${' + key + '}'} to the compose file to use it">unused</span>
							{/if}
						</td>
						<td>
							{#if removed.includes(key)}
								<span class="muted">will be removed</span>
							{:else if key in edits}
								<input type="password" bind:value={edits[key]} placeholder="new value" autocomplete="off" />
							{:else if values}
								<code>{values[key]}</code>
							{:else}
								<span class="muted">••••••••</span>
							{/if}
						</td>
						<td class="actions">
							{#if editable && !removed.includes(key)}
								{#if !(key in edits)}
									<button class="link" onclick={() => (edits[key] = values?.[key] ?? '')}>change</button>
								{/if}
								<button class="link" onclick={() => remove(key)}>remove</button>
							{/if}
						</td>
					</tr>
				{:else}
					<tr><td colspan="3" class="muted">No encrypted variables yet.</td></tr>
				{/each}
			</tbody>
			{#if editable}
				<tfoot>
					<tr>
						<td colspan="3">
							<form class="add" onsubmit={(e) => { e.preventDefault(); add(); }}>
								<input bind:value={newKey} placeholder="NEW_NAME" aria-label="New encrypted variable name" />
								<input
									class="grow"
									type="password"
									bind:value={newValue}
									placeholder="value"
									autocomplete="new-password"
									aria-label="New encrypted variable value"
								/>
								<button disabled={!newKey.trim()}>Add</button>
							</form>
						</td>
					</tr>
				</tfoot>
			{/if}
		</table>

		{#if editable && dirty}
			<div class="panel savebar">
				<input bind:value={message} placeholder="Commit message (optional)" aria-label="Commit message" />
				<button onclick={() => ((edits = {}), (removed = []))} disabled={busy}>Discard</button>
				<button class="primary" onclick={save} disabled={busy}>Save encrypted variables</button>
			</div>
		{/if}
	{/if}
{:else if tab === 'swarm'}
	<p class="intro">
		External secrets the compose file uses, created in Swarm directly (for instance with
		<code>docker secret create</code>) and not stored in git. Swarm can't change a secret in place:
		create one under a new name and point the compose file at it.
	</p>
	<table>
		<thead><tr><th>Swarm secret</th></tr></thead>
		<tbody>
			{#each external as name (name)}
				<tr><td><code>{name}</code></td></tr>
			{/each}
		</tbody>
	</table>
{:else}
	<p class="intro">
		Plain text in <code>{stack?.path}/.env</code>, readable by anyone with access to the repository.
		For settings such as URLs and log levels; put passwords and tokens under
		<a href="?tab=encrypted">Encrypted</a>.
	</p>
	<details class="help">
		<summary>Using them in the compose file</summary>
		<p>
			Use a variable as <code>{'${NAME}'}</code>, for instance <code>{'LOG_LEVEL: ${LOG_LEVEL}'}</code>
			under <code>environment:</code>. A variable the compose file doesn't mention reaches no
			container.
		</p>
	</details>

	<table>
		<thead>
			<tr><th class="name">Name</th><th>Value</th><th class="actions"></th></tr>
		</thead>
		<tbody>
			{#each plainKeys as key (key)}
				<tr>
					<td>
						<code>{key}</code>
						{#if compose && !referenced(compose, key)}
							<span class="unused" title="Add {'${' + key + '}'} to the compose file to use it">unused</span>
						{/if}
					</td>
					<td>
						{#if editable}
							<input bind:value={plain[key]} autocomplete="off" aria-label="Value of {key}" />
						{:else}
							<code>{plain[key]}</code>
						{/if}
					</td>
					<td class="actions">
						{#if editable}
							<button class="link" onclick={() => delete plain[key]}>remove</button>
						{/if}
					</td>
				</tr>
			{:else}
				<tr><td colspan="3" class="muted">No variables yet.</td></tr>
			{/each}
		</tbody>
		{#if editable}
			<tfoot>
				<tr>
					<td colspan="3">
						<form class="add" onsubmit={(e) => { e.preventDefault(); addPlain(); }}>
							<input bind:value={plainName} placeholder="NEW_NAME" aria-label="New variable name" />
							<input class="grow" bind:value={plainValue} placeholder="value" autocomplete="off" aria-label="New variable value" />
							<button disabled={!plainName.trim()}>Add</button>
						</form>
					</td>
				</tr>
			</tfoot>
		{/if}
	</table>

	{#if editable && plainDirty}
		<div class="panel savebar">
			<input bind:value={plainMessage} placeholder="Commit message (optional)" aria-label="Commit message" />
			<button onclick={() => (plain = { ...plainOriginal })} disabled={plainBusy}>Discard</button>
			<button class="primary" onclick={savePlain} disabled={plainBusy}>Save variables</button>
		</div>
	{/if}
{/if}

<style>
	.tabs {
		margin-bottom: 1rem;
	}
	.count {
		margin-left: 0.3rem;
		color: var(--muted);
		font-size: 0.85em;
	}
	.dot {
		display: inline-block;
		width: 6px;
		height: 6px;
		margin-left: 0.35rem;
		border-radius: 50%;
		background: var(--accent);
		vertical-align: middle;
	}
	.intro {
		max-width: 52rem;
		margin: 0 0 0.5rem;
		color: var(--muted);
	}
	.help {
		margin-bottom: 1rem;
		max-width: 52rem;
		font-size: 0.9rem;
	}
	.help summary {
		cursor: pointer;
		color: var(--accent);
	}
	.help p {
		color: var(--muted);
	}
	.example {
		margin: 0 0 0.75rem;
		padding: 0.75rem 1rem;
		border: 1px solid var(--border);
		border-radius: 6px;
		background: var(--panel);
		overflow-x: auto;
		line-height: 1.45;
	}
	.key {
		word-break: break-all;
	}
	.notice {
		margin-bottom: 1rem;
	}
	th.name {
		width: 30%;
	}
	.actions {
		width: 1%;
		white-space: nowrap;
		text-align: right;
	}
	.actions .link + .link {
		margin-left: 0.75rem;
	}
	tr.removed td {
		opacity: 0.6;
	}
	td input {
		width: 100%;
	}
	tbody td input:not(:hover, :focus) {
		border-color: transparent;
		background: transparent;
	}
	.unused {
		margin-left: 0.5rem;
		padding: 0.05rem 0.4rem;
		border-radius: 999px;
		border: 1px solid var(--border);
		font-size: 0.75rem;
		color: var(--muted);
		cursor: help;
	}
	.add {
		display: flex;
		gap: 0.6rem;
	}
	.add input:first-child {
		width: 30%;
		flex: none;
	}
	.grow {
		flex: 1;
	}
	.savebar {
		position: sticky;
		bottom: 1rem;
		display: flex;
		align-items: center;
		gap: 0.6rem;
		margin-top: 1rem;
		padding: 0.75rem;
	}
	.savebar input {
		flex: 1;
	}
</style>
