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
	let message = $state('');
	let busy = $state(false);
	const dirty = $derived(Object.keys(edits).length > 0 || removed.length > 0);
	const shown = $derived([...new Set([...keys, ...Object.keys(edits)])].sort());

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
		edits[key] = '';
		removed = removed.filter((k) => k !== key);
		newKey = '';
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
{#if error}<p class="error">{error}</p>{/if}

<h2>Variables</h2>
<p class="warning">
	Stored in <code>{stack?.path}/.env</code> as <strong>plain text in git</strong>: anyone who can
	read the repository can read them. Use them for settings such as URLs and log levels, and put
	passwords and tokens under encrypted variables below.
</p>
<p class="muted">
	Use a variable in the compose file as <code>{'${NAME}'}</code>, for instance
	<code>{'LOG_LEVEL: ${LOG_LEVEL}'}</code> under <code>environment:</code>. A variable the compose
	file doesn't mention reaches no container.
</p>
<table>
	<thead>
		<tr><th>Name</th><th>Value</th><th></th></tr>
	</thead>
	<tbody>
		{#each plainKeys as key (key)}
			<tr>
				<td>
					<code>{key}</code>
					{#if compose && !referenced(compose, key)}
						<span class="muted unused" title="Add {'${' + key + '}'} to the compose file to use it"
							>not used in the compose file</span
						>
					{/if}
				</td>
				<td>
					{#if editable}
						<input bind:value={plain[key]} autocomplete="off" />
					{:else}
						<code>{plain[key]}</code>
					{/if}
				</td>
				<td>
					{#if editable}
						<button class="link" onclick={() => delete plain[key]}>remove</button>
					{/if}
				</td>
			</tr>
		{:else}
			<tr><td colspan="3" class="muted">No variables in <code>.env</code> yet.</td></tr>
		{/each}
	</tbody>
</table>
{#if editable}
	<p class="row">
		<input bind:value={plainName} placeholder="NAME" />
		<input class="grow" bind:value={plainValue} placeholder="value" autocomplete="off" />
		<button onclick={addPlain}>Add</button>
	</p>
	<p class="row">
		<input class="grow" bind:value={plainMessage} placeholder="Commit message (optional)" />
		<button onclick={savePlain} disabled={plainBusy || !plainDirty}>Save variables</button>
	</p>
{/if}

<h2>Encrypted variables</h2>
{#if sops && !sops.available}
	<p class="error">
		KELPIE_AGE_KEY is not set, so Kelpie can't read or write encrypted variables. Generate one with
		<code>kelpie generate-age-key</code>.
	</p>
{:else}
	<p class="muted">
		Stored in <code>{stack?.path}/secrets.env</code>, encrypted with SOPS, and decrypted only when
		deploying. A service gets a value in one of two ways, shown here for <code>DB_PASSWORD</code>
		and <code>API_KEY</code>:
	</p>
	<pre class="panel example">{EXAMPLE}</pre>
	<p class="muted">
		Prefer the first: the value reaches the container as a file and stays out of
		<code>docker inspect</code>. Use <code>{'${KEY}'}</code> for programs that can only read
		environment variables.
	</p>

	<table>
		<thead>
			<tr>
				<th>Name</th>
				<th>
					Value
					{#if values === null && keys.length && editable}
						<button class="link" onclick={() => load(true)}>reveal</button>
					{/if}
				</th>
				<th></th>
			</tr>
		</thead>
		<tbody>
			{#each shown as key (key)}
				<tr class:removed={removed.includes(key)}>
					<td><code>{key}</code></td>
					<td>
						{#if removed.includes(key)}
							<span class="muted">will be removed</span>
						{:else if key in edits}
							<input type="password" bind:value={edits[key]} placeholder="new value" autocomplete="off" />
						{:else if values}
							<code>{values[key]}</code>
							<button class="link" onclick={() => (edits[key] = values?.[key] ?? '')}>change</button>
						{:else}
							<span class="muted">••••••••</span>
							{#if editable}
								<button class="link" onclick={() => (edits[key] = '')}>change</button>
							{/if}
						{/if}
					</td>
					<td>
						{#if !removed.includes(key) && editable}
							<button class="link" onclick={() => remove(key)}>remove</button>
						{/if}
					</td>
				</tr>
			{:else}
				<tr><td colspan="3" class="muted">No encrypted variables in <code>secrets.env</code> yet.</td></tr>
			{/each}
		</tbody>
	</table>

	{#if editable}
		<p class="row">
			<input bind:value={newKey} placeholder="NAME" />
			<button onclick={add}>Add</button>
		</p>
		<p class="row">
			<input class="grow" bind:value={message} placeholder="Commit message (optional)" />
			<button onclick={save} disabled={busy || !dirty}>Save encrypted variables</button>
		</p>
	{/if}
	{#if sops?.recipient}
		<p class="muted small">
			Kelpie's public key: <code>{sops.recipient}</code>. Add it to the repository's
			<code>.sops.yaml</code> next to your own key so both of you can decrypt.
		</p>
	{/if}
{/if}

{#if external.length}
	<h2>Swarm secrets outside git</h2>
	<p class="muted">
		The compose file uses these as external secrets: they were created in Swarm directly, for
		instance with <code>docker secret create</code>, and are not stored in the repository. Swarm
		secrets can't be changed in place; create one under a new name and point the compose file at
		it.
	</p>
	<table>
		<thead><tr><th>Swarm secret</th></tr></thead>
		<tbody>
			{#each external as name (name)}
				<tr><td><code>{name}</code></td></tr>
			{/each}
		</tbody>
	</table>
{/if}

<style>
	h2 {
		margin-top: 2rem;
	}
	.row {
		display: flex;
		gap: 0.75rem;
	}
	.grow {
		flex: 1;
	}
	tr.removed td {
		opacity: 0.6;
	}
	.small {
		font-size: 0.85rem;
	}
	.example {
		margin: 0 0 0.75rem;
		overflow-x: auto;
		line-height: 1.45;
	}
	.notice {
		margin-bottom: 1rem;
	}
	.warning {
		padding: 0.6rem 0.85rem;
		border-left: 3px solid var(--warn);
		border-radius: 4px;
		background: color-mix(in srgb, var(--warn) 10%, transparent);
	}
	.unused {
		margin-left: 0.5rem;
		font-size: 0.8rem;
	}
	td input {
		width: 100%;
	}
</style>
