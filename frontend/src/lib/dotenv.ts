// SPDX-License-Identifier: AGPL-3.0-or-later

export const VARIABLE_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;
const ASSIGNMENT = /^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$/;

function unquote(raw: string): string {
	const value = raw.trim();
	if (value.startsWith("'")) {
		const end = value.indexOf("'", 1);
		return end < 0 ? value.slice(1) : value.slice(1, end);
	}
	if (value.startsWith('"')) {
		let out = '';
		for (let i = 1; i < value.length; i++) {
			const c = value[i];
			if (c === '"') break;
			if (c === '\\' && i + 1 < value.length) {
				const next = value[++i];
				out += next === 'n' ? '\n' : next;
			} else out += c;
		}
		return out;
	}
	return value.replace(/\s+#.*$/, '');
}

/** The variables in a .env file; a later assignment wins, as in python-dotenv and Compose. */
export function parseDotenv(source: string): Record<string, string> {
	const values: Record<string, string> = {};
	for (const line of source.split('\n')) {
		const match = ASSIGNMENT.exec(line);
		if (match) values[match[1]] = unquote(match[2]);
	}
	return values;
}

function quote(value: string): string {
	if (/^[\w./:@,+?=&%-]*$/.test(value)) return value;
	// Single quotes keep $ literal: python-dotenv expands ${VAR} inside double quotes.
	if (!value.includes("'") && !value.includes('\n')) return `'${value}'`;
	return `"${value.replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n')}"`;
}

/** Rewrite a .env file with new values, keeping comments, order and untouched lines. */
export function writeDotenv(source: string, values: Record<string, string>): string {
	const seen = new Set<string>();
	const lines: string[] = [];
	for (const line of source === '' ? [] : source.replace(/\n$/, '').split('\n')) {
		const match = ASSIGNMENT.exec(line);
		if (!match) {
			lines.push(line);
			continue;
		}
		const key = match[1];
		if (!(key in values) || seen.has(key)) continue;
		seen.add(key);
		lines.push(unquote(match[2]) === values[key] ? line : `${key}=${quote(values[key])}`);
	}
	for (const [key, value] of Object.entries(values)) {
		if (!seen.has(key)) lines.push(`${key}=${quote(value)}`);
	}
	return lines.length ? lines.join('\n') + '\n' : '';
}

/** Whether a compose file refers to a variable as $NAME or ${NAME...}. */
export function referenced(compose: string, name: string): boolean {
	return new RegExp(`(?<!\\$)\\$(?:\\{${name}(?![A-Za-z0-9_])|${name}(?![A-Za-z0-9_]))`).test(compose);
}
