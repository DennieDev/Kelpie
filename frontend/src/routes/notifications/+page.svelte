<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { api, errorMessage } from '#lib/api.ts';
	import Badge from '#lib/components/Badge.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Status from '#lib/components/Status.svelte';
	import { ago } from '#lib/format.ts';
	import { poll } from '#lib/poll.svelte.ts';
	import type { NotificationChannel, NotificationSubscription, Stack } from '#lib/types.ts';

	const channels = poll<NotificationChannel[]>(() => '/notification-channels', 30_000);
	const stacks = poll<Stack[]>(() => '/stacks', 60_000, { topics: ['stacks'] });

	// Stack events can be limited to one stack; cluster events have no stack.
	const stackEvents: { value: string; label: string }[] = [
		{ value: 'deploy.failed', label: 'Deploy failed' },
		{ value: 'deploy.succeeded', label: 'Deploy succeeded' },
		{ value: 'deploy.awaiting_approval', label: 'Waiting for approval' },
		{ value: 'drift.detected', label: 'Drift detected' },
		{ value: 'update.available', label: 'Image update available' },
		{ value: 'update.committed', label: 'Image update committed' },
		{ value: 'update.pr_opened', label: 'Image update PR opened' },
		{ value: 'update.failed', label: 'Image update check or action failed' },
		{ value: 'cve.found', label: 'New vulnerabilities found' }
	];
	const clusterEvents: { value: string; label: string }[] = [
		{ value: 'node.down', label: 'Node down' },
		{ value: 'agent.unreachable', label: 'Agent unreachable' },
		{ value: 'endpoint.disconnected', label: 'Endpoint disconnected' },
		{ value: 'disk.full', label: 'Disk almost full' },
		{ value: 'disk.recovered', label: 'Disk no longer almost full' },
		{ value: 'forge_token.expiring', label: 'Forge token expires or stopped working' }
	];
	const labels: Record<string, string> = Object.fromEntries(
		[{ value: '*', label: 'Everything' }, ...stackEvents, ...clusterEvents].map((e) => [e.value, e.label])
	);
	const scoped = (event: string) => event === '*' || stackEvents.some((e) => e.value === event);

	const kinds: Record<NotificationChannel['kind'], { label: string; placeholder: string }> = {
		slack: { label: 'Slack', placeholder: 'https://hooks.slack.com/services/…' },
		discord: { label: 'Discord', placeholder: 'https://discord.com/api/webhooks/…' },
		webhook: { label: 'Webhook', placeholder: 'https://example.com/hooks/kelpie' },
		email: { label: 'Email', placeholder: '' }
	};

	interface Form {
		name: string;
		kind: NotificationChannel['kind'];
		enabled: boolean;
		url: string;
		signing_secret: string;
		recipients: string;
		subscriptions: NotificationSubscription[];
	}

	function blank(): Form {
		return {
			name: '',
			kind: 'slack',
			enabled: true,
			url: '',
			signing_secret: '',
			recipients: '',
			subscriptions: [{ event: 'deploy.failed', stack_id: null }]
		};
	}

	let editing = $state<string | null>(null);
	let form = $state<Form>(blank());
	let existing = $state<NotificationChannel | undefined>();
	let error = $state<string | undefined>();
	let busy = $state(false);
	let tests = $state<Record<string, { ok: boolean; error: string | null }>>({});

	function startAdd() {
		editing = '';
		existing = undefined;
		form = blank();
		error = undefined;
	}

	function startEdit(c: NotificationChannel) {
		editing = c.id;
		existing = c;
		form = {
			name: c.name,
			kind: c.kind,
			enabled: c.enabled,
			url: '',
			signing_secret: '',
			recipients: c.recipients ?? '',
			subscriptions: c.subscriptions.map((s) => ({ event: s.event, stack_id: s.stack_id }))
		};
		error = undefined;
	}

	function setEvent(s: NotificationSubscription, event: string) {
		s.event = event;
		if (!scoped(event)) s.stack_id = null;
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		error = undefined;
		const subscriptions = form.subscriptions.map((s) => ({
			event: s.event,
			stack_id: (scoped(s.event) && s.stack_id) || null
		}));
		try {
			if (editing) {
				await api.patch(`/notification-channels/${editing}`, {
					name: form.name,
					enabled: form.enabled,
					url: form.url || null,
					signing_secret: form.signing_secret || null,
					recipients: form.kind === 'email' ? form.recipients : null,
					subscriptions
				});
			} else {
				await api.post('/notification-channels', {
					...form,
					url: form.kind === 'email' ? null : form.url,
					signing_secret: form.kind === 'webhook' && form.signing_secret ? form.signing_secret : null,
					recipients: form.kind === 'email' ? form.recipients : null,
					subscriptions
				});
			}
			editing = null;
			await channels.refresh();
		} catch (e) {
			error = errorMessage(e);
		} finally {
			busy = false;
		}
	}

	async function remove(c: NotificationChannel) {
		if (!confirm(`Delete the channel ${c.name}?`)) return;
		try {
			await api.delete(`/notification-channels/${c.id}`);
			await channels.refresh();
		} catch (e) {
			error = errorMessage(e);
		}
	}

	async function test(c: NotificationChannel) {
		tests[c.id] = await api.post(`/notification-channels/${c.id}/test`);
	}
</script>

<div class="intro">
	<div>
		<h1>Notifications</h1>
		<p class="muted">
			Send events to Slack, Discord, a webhook, or email (set the <code>KELPIE_SMTP_*</code>
			variables first). Events about a stack can be limited to one stack; node, disk, and endpoint
			events are cluster-wide.
		</p>
	</div>
	{#if editing === null}
		<button onclick={startAdd}><Icon name="plus" size={14} />Add channel</button>
	{/if}
</div>

{#if editing !== null}
	<form class="panel editor" onsubmit={save}>
		<h2>{editing ? `Edit ${existing?.name}` : 'New channel'}</h2>
		<div class="fields">
			<label>
				Kind
				<select bind:value={form.kind} disabled={!!editing}>
					{#each Object.entries(kinds) as [value, k] (value)}<option {value}>{k.label}</option>{/each}
				</select>
			</label>
			<label>
				Name
				<input bind:value={form.name} required maxlength="100" placeholder="ops" />
			</label>
			{#if form.kind === 'email'}
				<label class="wide">
					Recipients <span class="muted">(comma-separated)</span>
					<input bind:value={form.recipients} required placeholder="ops@example.com" />
				</label>
			{:else}
				<label class="wide">
					<span>
						Webhook URL
						{#if existing?.has_url}<span class="muted">(leave empty to keep it)</span>{/if}
					</span>
					<input
						bind:value={form.url}
						type="url"
						required={!existing?.has_url}
						placeholder={kinds[form.kind].placeholder}
						autocomplete="off"
					/>
				</label>
			{/if}
			{#if form.kind === 'webhook'}
				<label>
					<span>
						Signing secret
						<span class="muted">({existing?.has_signing_secret ? 'leave empty to keep it' : 'optional'})</span>
					</span>
					<input type="password" bind:value={form.signing_secret} autocomplete="off" />
				</label>
			{/if}
		</div>
		<label class="check"><input type="checkbox" bind:checked={form.enabled} /> Enabled</label>

		<h3>Events</h3>
		<div class="events">
			{#each form.subscriptions as s, i (i)}
				<div class="event">
					<select
						value={s.event}
						aria-label="Event"
						onchange={(e) => setEvent(s, e.currentTarget.value)}
					>
						<option value="*">Everything</option>
						<optgroup label="Stacks">
							{#each stackEvents as e (e.value)}<option value={e.value}>{e.label}</option>{/each}
						</optgroup>
						<optgroup label="Cluster">
							{#each clusterEvents as e (e.value)}<option value={e.value}>{e.label}</option>{/each}
						</optgroup>
					</select>
					{#if scoped(s.event)}
						<select bind:value={s.stack_id} aria-label="Stack">
							<option value={null}>on all stacks</option>
							{#each stacks.data ?? [] as st (st.id)}<option value={st.id}>on {st.name}</option>{/each}
						</select>
					{:else}
						<span class="muted cluster">cluster-wide</span>
					{/if}
					<button
						type="button"
						class="drop"
						aria-label="Remove this event"
						title="Remove"
						onclick={() => form.subscriptions.splice(i, 1)}
					>
						<Icon name="trash" size={15} />
					</button>
				</div>
			{/each}
			<div>
				<button
					type="button"
					class="small"
					onclick={() => form.subscriptions.push({ event: 'deploy.failed', stack_id: null })}
				>
					<Icon name="plus" size={13} />Add event
				</button>
			</div>
		</div>

		{#if form.kind === 'webhook'}
			<p class="muted small">
				Webhooks get a JSON body with <code>event</code>, <code>title</code>, <code>text</code>,
				<code>stack</code>, <code>link</code>, and <code>data</code>. With a signing secret, the
				<code>X-Kelpie-Signature</code> header carries <code>sha256=</code> and the HMAC of the body.
			</p>
		{/if}

		{#if error}<p class="error">{error}</p>{/if}
		<div class="buttons">
			<button class="primary" type="submit" disabled={busy}>{editing ? 'Save' : 'Add channel'}</button>
			<button type="button" onclick={() => (editing = null)}>Cancel</button>
		</div>
	</form>
{/if}

<Status loading={channels.loading && !channels.data} error={channels.error} />

{#if channels.data}
	<table>
		<thead>
			<tr><th>Channel</th><th>Events</th><th>Last sent</th><th></th></tr>
		</thead>
		<tbody>
			{#each channels.data as c (c.id)}
				<tr>
					<td class="name">
						<strong>{c.name}</strong>
						<span class="kind">{kinds[c.kind]?.label ?? c.kind}</span>
						{#if !c.enabled}<Badge value="disabled" tone="muted" />{/if}
						{#if c.kind === 'email'}<div class="muted small">to {c.recipients}</div>{/if}
					</td>
					<td>
						<div class="chips">
							{#each c.subscriptions as s (s.event + s.stack_id)}
								<span class="chip">
									{labels[s.event] ?? s.event}{#if s.stack_name}<span class="muted">{` on ${s.stack_name}`}</span>{/if}
								</span>
							{:else}
								<span class="muted">None</span>
							{/each}
						</div>
					</td>
					<td class="sent">
						<span class="muted">{ago(c.last_sent_at)}</span>
						{#if c.last_error}<div class="error small">{c.last_error}</div>{/if}
						{#if tests[c.id]}
							{#if tests[c.id].ok}<div class="ok small">Test message sent.</div>
							{:else}<div class="error small">{tests[c.id].error}</div>{/if}
						{/if}
					</td>
					<td class="actions">
						<button class="link" onclick={() => test(c)}>send test</button>
						<button class="link" onclick={() => startEdit(c)}>edit</button>
						<button class="link" onclick={() => remove(c)}>delete</button>
					</td>
				</tr>
			{:else}
				<tr><td colspan="4" class="muted">No channels yet.</td></tr>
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
	.editor {
		margin-bottom: 1.25rem;
	}
	.editor h2 {
		margin: 0 0 0.9rem;
	}
	.fields {
		display: grid;
		grid-template-columns: 11rem 14rem minmax(0, 1fr);
		gap: 0.9rem;
		align-items: end;
	}
	.fields label {
		display: grid;
		gap: 0.3rem;
		font-weight: 500;
	}
	.fields select,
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
		margin: 1.25rem 0 0.5rem;
	}
	.events {
		display: grid;
		gap: 0.5rem;
	}
	.event {
		display: flex;
		align-items: center;
		gap: 0.5rem;
	}
	.event select:first-child {
		width: 19rem;
	}
	.event select + select,
	.cluster {
		width: 12rem;
	}
	.cluster {
		padding-left: 0.6rem;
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
	.name {
		width: 22%;
	}
	.kind {
		margin: 0 0.3rem 0 0.4rem;
		padding: 0 0.4rem;
		border-radius: 4px;
		background: var(--code);
		color: var(--muted);
		font-size: 0.75rem;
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
	.sent {
		width: 16%;
	}
	.actions {
		text-align: right;
		width: 1%;
		white-space: nowrap;
	}
	.actions button + button {
		margin-left: 0.75rem;
	}
	.small {
		font-size: 0.85em;
	}
	.ok {
		color: var(--ok);
	}
	@media (max-width: 900px) {
		.fields {
			grid-template-columns: 1fr;
		}
		.event {
			flex-wrap: wrap;
		}
		.event select:first-child,
		.event select + select {
			width: auto;
			flex: 1;
		}
	}
</style>
