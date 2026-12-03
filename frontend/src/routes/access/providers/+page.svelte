<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, errorMessage } from '#lib/api.ts';
	import Badge from '#lib/components/Badge.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Status from '#lib/components/Status.svelte';
	import { poll } from '#lib/poll.svelte.ts';
	import type { Group, GroupMapping, OidcProvider, ProviderCheck } from '#lib/types.ts';

	const providers = poll<OidcProvider[]>(() => '/oidc-providers', 60_000);
	const groups = poll<Group[]>(() => '/groups', 60_000);

	interface Form {
		slug: string;
		display_name: string;
		issuer: string;
		client_id: string;
		client_secret: string;
		scopes: string;
		username_claim: string;
		groups_claim: string;
		enabled: boolean;
		mappings: GroupMapping[];
	}

	function blank(): Form {
		return {
			slug: '',
			display_name: '',
			issuer: '',
			client_id: '',
			client_secret: '',
			scopes: 'openid profile email',
			username_claim: 'preferred_username',
			groups_claim: 'groups',
			enabled: true,
			mappings: []
		};
	}

	// null: no form open; '' : adding a new provider; otherwise the id being edited.
	let editing = $state<string | null>(null);
	let form = $state<Form>(blank());
	let hadSecret = $state(false);
	let clearSecret = $state(false);
	let error = $state<string | undefined>();
	let busy = $state(false);
	let checks = $state<Record<string, ProviderCheck>>({});

	function startAdd() {
		editing = '';
		form = blank();
		hadSecret = false;
		error = undefined;
	}

	function startEdit(p: OidcProvider) {
		editing = p.id;
		form = {
			slug: p.slug,
			display_name: p.display_name,
			issuer: p.issuer,
			client_id: p.client_id,
			client_secret: '',
			scopes: p.scopes,
			username_claim: p.username_claim,
			groups_claim: p.groups_claim,
			enabled: p.enabled,
			mappings: p.mappings.map((m) => ({ claim_value: m.claim_value, group_id: m.group_id }))
		};
		hadSecret = p.has_client_secret;
		clearSecret = false;
		error = undefined;
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		error = undefined;
		const mappings = form.mappings.filter((m) => m.claim_value && m.group_id);
		try {
			if (editing) {
				const { slug: _, client_secret, ...rest } = form;
				let secret: string | null = null;
				if (clearSecret) secret = '';
				else if (client_secret) secret = client_secret;
				await api.patch(`/oidc-providers/${editing}`, {
					...rest,
					mappings,
					client_secret: secret
				});
			} else {
				await api.post('/oidc-providers', {
					...form,
					mappings,
					client_secret: form.client_secret || null
				});
			}
			editing = null;
			await providers.refresh();
		} catch (e) {
			error = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	async function remove(p: OidcProvider) {
		if (!confirm(`Delete ${p.display_name}? Its users stay, but lose groups synced from it.`)) return;
		try {
			await api.delete(`/oidc-providers/${p.id}`);
			await providers.refresh();
		} catch (e) {
			error = errorMessage(e);
		}
	}

	async function check(p: OidcProvider) {
		checks[p.id] = await api.post<ProviderCheck>(`/oidc-providers/${p.id}/check`);
	}

	let copied = $state<string | undefined>();

	async function copy(p: OidcProvider) {
		await navigator.clipboard.writeText(p.redirect_uri);
		copied = p.id;
		setTimeout(() => (copied = copied === p.id ? undefined : copied), 1500);
	}
</script>

<div class="intro">
	<p class="muted">
		Any OpenID Connect provider works: Keycloak, Authentik, Authelia, Entra ID, Google, and others.
		Create a confidential client there with the redirect URI shown below. New users get no roles
		until a group mapping or a role gives them some.
	</p>
	{#if editing === null}
		<button onclick={startAdd}><Icon name="plus" size={14} />Add login provider</button>
	{/if}
</div>

{#if editing !== null}
	<form class="panel editor" onsubmit={save}>
		<h2>{editing ? `Edit ${form.display_name}` : 'New login provider'}</h2>
		<div class="fields">
			<label>
				Name on the login button
				<input bind:value={form.display_name} required maxlength="100" placeholder="Company SSO" />
			</label>
			<label>
				<span>Slug <span class="muted">(in the redirect URI)</span></span>
				<input
					bind:value={form.slug}
					required
					pattern="[a-z0-9][a-z0-9\-]*"
					maxlength="50"
					disabled={!!editing}
					placeholder="sso"
				/>
			</label>
			<label>
				Issuer URL
				<input bind:value={form.issuer} required placeholder="https://auth.example.com/realms/main" />
			</label>
			<label>
				Client ID
				<input bind:value={form.client_id} required autocomplete="off" />
			</label>
			<label>
				<span>
					Client secret
					{#if hadSecret}<span class="muted">(leave empty to keep it)</span>{/if}
				</span>
				<input type="password" bind:value={form.client_secret} autocomplete="off" disabled={clearSecret} />
			</label>
		</div>
		{#if hadSecret}
			<label class="check">
				<input type="checkbox" bind:checked={clearSecret} /> Remove the secret (public client)
			</label>
		{/if}

		<h3>Claims</h3>
		<div class="fields">
			<label>Scopes <input bind:value={form.scopes} required /></label>
			<label>Username claim <input bind:value={form.username_claim} required /></label>
			<label>
				Groups claim
				<input bind:value={form.groups_claim} placeholder="groups" />
			</label>
		</div>
		<p class="muted small">Use dots for a nested groups claim, such as <code>realm_access.roles</code>.</p>

		<h3>Group mappings</h3>
		<p class="muted small">Users whose groups claim contains the value become members of the group.</p>
		<div class="mappings">
			{#each form.mappings as m, i (i)}
				<div class="mapping">
					<input bind:value={m.claim_value} placeholder="swarmer-admins" aria-label="Claim value" />
					<span class="muted">→</span>
					<select bind:value={m.group_id} aria-label="Group">
						<option value="" disabled>Group…</option>
						{#each groups.data ?? [] as g (g.id)}<option value={g.id}>{g.name}</option>{/each}
					</select>
					<button
						type="button"
						class="drop"
						aria-label="Remove this mapping"
						title="Remove"
						onclick={() => form.mappings.splice(i, 1)}
					>
						<Icon name="trash" size={15} />
					</button>
				</div>
			{/each}
			<div>
				<button
					type="button"
					class="small"
					onclick={() => form.mappings.push({ claim_value: '', group_id: '' })}
					disabled={!groups.data?.length}
				>
					<Icon name="plus" size={13} />Add mapping
				</button>
				{#if groups.data && !groups.data.length}
					<span class="muted small">Create a group first under <a href="/access/groups">Groups</a>.</span>
				{/if}
			</div>
		</div>

		<label class="check"><input type="checkbox" bind:checked={form.enabled} /> Enabled</label>

		{#if error}<p class="error">{error}</p>{/if}
		<div class="buttons">
			<button class="primary" type="submit" disabled={busy}>{editing ? 'Save' : 'Add login provider'}</button>
			<button type="button" onclick={() => (editing = null)}>Cancel</button>
		</div>
	</form>
{/if}

<Status loading={providers.loading && !providers.data} error={providers.error} />

{#each providers.data ?? [] as p (p.id)}
	<div class="panel provider">
		<div class="head">
			<strong>{p.display_name}</strong>
			<span class="tag">{p.slug}</span>
			{#if !p.enabled}<Badge value="disabled" tone="muted" />{/if}
			<span class="spacer"></span>
			<button class="link" onclick={() => check(p)}>check</button>
			<button class="link" onclick={() => startEdit(p)}>edit</button>
			<button class="link" onclick={() => remove(p)}>delete</button>
		</div>
		<dl class="kv">
			<dt>Redirect URI</dt>
			<dd class="copyable">
				<code>{p.redirect_uri}</code>
				<button class="small" onclick={() => copy(p)}>{copied === p.id ? 'Copied' : 'Copy'}</button>
			</dd>
			<dt>Issuer</dt>
			<dd><code>{p.issuer}</code></dd>
			<dt>Client ID</dt>
			<dd>
				<code>{p.client_id}</code>
				{#if !p.has_client_secret}<span class="muted">public client, no secret</span>{/if}
			</dd>
			<dt>Groups</dt>
			<dd>
				<div class="chips">
					{#each p.mappings as m (m.claim_value + m.group_id)}
						<span class="chip"><code>{m.claim_value}</code> → {m.group_name}</span>
					{:else}<span class="muted">no mappings</span>{/each}
				</div>
			</dd>
		</dl>
		{#if checks[p.id]}
			{@const c = checks[p.id]}
			{#if c.ok}
				<p class="ok small">Discovery works. Token endpoint: <code>{c.token_endpoint}</code></p>
			{:else}
				<p class="error small">{c.error}</p>
			{/if}
		{/if}
	</div>
{:else}
	{#if providers.data}<p class="muted">No login providers yet. Only password login is possible.</p>{/if}
{/each}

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
	.editor {
		margin-bottom: 1.25rem;
	}
	.editor h2 {
		margin: 0 0 0.9rem;
	}
	.fields {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 0.9rem;
		align-items: end;
	}
	.fields label {
		display: grid;
		gap: 0.3rem;
		font-weight: 500;
	}
	.fields input {
		width: 100%;
		height: 2.25rem;
	}
	label.check {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		margin-top: 0.9rem;
	}
	h3 {
		font-size: 0.9rem;
		margin: 1.4rem 0 0.5rem;
	}
	.small {
		font-size: 0.85em;
	}
	p.small {
		margin: 0.4rem 0 0.6rem;
	}
	.mappings {
		display: grid;
		gap: 0.5rem;
	}
	.mapping {
		display: flex;
		align-items: center;
		gap: 0.5rem;
	}
	.mapping input {
		width: 16rem;
	}
	.mapping select {
		width: 12rem;
	}
	.drop {
		padding: 0.3rem;
		border-color: transparent;
		background: none;
		color: var(--muted);
	}
	.drop:hover:not(:disabled) {
		border-color: transparent;
		background: var(--code);
		color: var(--bad);
	}
	.buttons {
		display: flex;
		gap: 0.5rem;
		margin-top: 1.25rem;
	}
	.provider {
		margin-bottom: 0.9rem;
	}
	.head {
		display: flex;
		gap: 0.9rem;
		align-items: center;
		margin-bottom: 0.75rem;
	}
	.head .tag {
		margin-left: -0.4rem;
		padding: 0 0.4rem;
		border-radius: 4px;
		background: var(--code);
		color: var(--muted);
		font-size: 0.75rem;
	}
	.spacer {
		flex: 1;
	}
	.copyable {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-wrap: wrap;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem;
	}
	.chip {
		padding: 0.05rem 0.55rem;
		border: 1px solid var(--border);
		border-radius: 999px;
		background: var(--panel-alt);
		font-size: 0.85rem;
	}
	.chip code {
		background: none;
		padding: 0;
	}
	.ok {
		color: var(--ok);
	}
	@media (max-width: 900px) {
		.intro {
			flex-direction: column;
			align-items: flex-start;
		}
		.fields {
			grid-template-columns: 1fr;
		}
	}
</style>
