<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { agentsMissing } from '../format';
	import { onDestroy, tick, untrack } from 'svelte';
	import { api, websocketUrl } from '../api';
	import { withEndpoint } from '../endpoint';

	// `source` is an API path such as /services/<id> or /tasks/<id>; logs live under it.
	let { source, endpoint = null }: { source: string; endpoint?: string | null } = $props();

	// The server refuses more than this.
	const MAX_LINES = 10_000;
	// Output that never ends a line is shown in pieces of this size rather than buffered forever.
	const MAX_PARTIAL = 64 * 1024;

	let lines = $state<string[]>([]);
	// How many lines to load and to keep while following.
	let tail = $state(200);
	let tailInput = $state(200);
	let following = $state(false);
	let error = $state<string | undefined>();
	let pre: HTMLPreElement | undefined = $state();
	let socket: WebSocket | undefined;
	let partial = '';
	// Whether the view sticks to the newest line; scrolling up to read stops that.
	let pinned = true;

	async function scrollToEnd() {
		await tick();
		if (pre) pre.scrollTop = pre.scrollHeight;
	}

	function onScroll() {
		if (pre) pinned = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 24;
	}

	async function load() {
		stop();
		error = undefined;
		try {
			const result = await api.get<{ lines: string[] }>(
				withEndpoint(`${source}/logs?tail=${tail}`, endpoint)
			);
			lines = result.lines;
			pinned = true;
			scrollToEnd();
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}

	function follow() {
		stop();
		lines = [];
		partial = '';
		error = undefined;
		following = true;
		pinned = true;
		socket = new WebSocket(
			websocketUrl(withEndpoint(`${source}/logs/follow?tail=${tail}`, endpoint))
		);
		socket.onmessage = (event: MessageEvent<string>) => {
			const parts = (partial + event.data).split('\n');
			partial = parts.pop() ?? '';
			if (partial.length > MAX_PARTIAL) {
				parts.push(partial);
				partial = '';
			}
			lines = [...lines, ...parts].slice(-tail);
			if (pinned) scrollToEnd();
		};
		socket.onclose = (event) => {
			following = false;
			if (event.code !== 1000 && event.code !== 1005) {
				error = event.reason || `Log stream closed (${event.code}).`;
			}
		};
	}

	function setTail() {
		const value = Math.round(Number(tailInput));
		if (tailInput && Number.isFinite(value)) tail = Math.min(Math.max(value, 10), MAX_LINES);
		tailInput = tail;
		if (following) follow();
		else load();
	}

	function stop() {
		socket?.close();
		socket = undefined;
		following = false;
	}

	// The parent re-polls its data, which re-evaluates this prop. Only reload when the source
	// actually changes, or an open log stream would be dropped every poll.
	let loadedFor: string | undefined;
	$effect(() => {
		const id = withEndpoint(source, endpoint);
		if (id === loadedFor) return;
		loadedFor = id;
		untrack(follow);
	});
	onDestroy(stop);
</script>

<div class="toolbar">
	<label class="count">
		Show
		<input type="number" min="10" max={MAX_LINES} step="10" bind:value={tailInput} onchange={setTail} />
		lines
	</label>
	<label class="switch">
		<input
			type="checkbox"
			checked={following}
			onchange={(e) => (e.currentTarget.checked ? follow() : stop())}
		/>
		<span class="track"><span class="thumb"></span></span>
		Follow
	</label>
	{#if !following}<button onclick={load}>Refresh</button>{/if}
</div>
{#if error}<p class={agentsMissing(error) ? 'muted' : 'error'}>{error}</p>{/if}
{#if lines.length >= tail}
	<p class="muted hint">Showing the newest {tail.toLocaleString('en-US')} lines. Raise the number to see further back.</p>
{/if}
<pre bind:this={pre} onscroll={onScroll}>{lines.join('\n') || 'No log output.'}</pre>

<style>
	.toolbar {
		display: flex;
		gap: 1rem;
		align-items: center;
		margin-bottom: 0.75rem;
	}
	.count {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
	}
	.count input {
		width: 6.5rem;
	}
	.hint {
		margin: 0 0 0.5rem;
		font-size: 0.85rem;
	}
	pre {
		background: #0c0d10;
		color: #d6d8df;
		border-radius: var(--radius);
		padding: 0.75rem 0.9rem;
		margin: 0;
		line-height: 1.55;
		height: 60vh;
		min-height: 18rem;
		overflow: auto;
		white-space: pre-wrap;
		word-break: break-all;
	}
</style>
