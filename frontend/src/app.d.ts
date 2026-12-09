// SPDX-License-Identifier: AGPL-3.0-or-later
declare global {
	namespace App {
		interface PageState {
			// Set when the editor returns to the stack page after a commit.
			saved?: { commit: string; branch: string; queued: number };
		}
	}
}

export {};
