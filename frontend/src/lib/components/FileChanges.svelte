<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<script lang="ts">
	import { unifiedMergeView } from '@codemirror/merge';
	import { EditorView } from '@codemirror/view';
	import type { FileChange } from '../types';
	import { extensionsFor } from '../editor';
	import Badge from './Badge.svelte';

	let { files }: { files: FileChange[] } = $props();

	const TONES = { added: 'ok', deleted: 'bad', modified: 'warn' } as const;

	function diff(host: HTMLElement, file: FileChange) {
		const view = new EditorView({
			parent: host,
			doc: file.after ?? '',
			extensions: [
				...extensionsFor(file.path, true),
				unifiedMergeView({
					original: file.before ?? '',
					mergeControls: false,
					highlightChanges: false,
					collapseUnchanged: { margin: 3, minSize: 6 }
				})
			]
		});
		return { destroy: () => view.destroy() };
	}
</script>

{#each files as file (file.path)}
	<details class="file" open>
		<summary>
			<code>{file.path}</code>
			<Badge value={file.status} tone={TONES[file.status]} />
		</summary>
		{#if file.hidden}
			<p class="muted note">
				{file.path === 'secrets.env' ? 'Encrypted, so the values are not shown.' : 'Binary or too large to show.'}
			</p>
		{:else}
			<div class="diff" use:diff={file}></div>
		{/if}
	</details>
{:else}
	<p class="muted">No file changes.</p>
{/each}

<style>
	.file {
		border: 1px solid var(--border);
		border-radius: 6px;
		overflow: hidden;
	}
	.file + .file {
		margin-top: 0.6rem;
	}
	summary {
		display: flex;
		align-items: center;
		gap: 0.6rem;
		padding: 0.45rem 0.75rem;
		background: var(--panel-alt);
		cursor: pointer;
	}
	summary code {
		background: none;
		padding: 0;
	}
	.diff {
		border-top: 1px solid var(--border);
	}
	.note {
		margin: 0;
		padding: 0.6rem 0.75rem;
		border-top: 1px solid var(--border);
	}
</style>
