// SPDX-License-Identifier: AGPL-3.0-or-later
import { expect, it } from 'vitest';
import { parseDotenv, referenced, writeDotenv } from './dotenv';

it('parses the usual .env forms', () => {
	const source = [
		'# comment',
		'PLAIN=value',
		'export EXPORTED=1',
		'SPACED = with spaces # trailing comment',
		"SINGLE='a $literal # not a comment'",
		'DOUBLE="line\\nbreak \\"quoted\\""',
		'EMPTY=',
		'PLAIN=later wins'
	].join('\n');
	expect(parseDotenv(source)).toEqual({
		PLAIN: 'later wins',
		EXPORTED: '1',
		SPACED: 'with spaces',
		SINGLE: 'a $literal # not a comment',
		DOUBLE: 'line\nbreak "quoted"',
		EMPTY: ''
	});
});

it('keeps comments and untouched lines when writing', () => {
	const source = '# settings\nKEEP="same"\nCHANGE=old\nDROP=x\n';
	expect(writeDotenv(source, { KEEP: 'same', CHANGE: 'new', ADDED: 'y' })).toBe(
		'# settings\nKEEP="same"\nCHANGE=new\nADDED=y\n'
	);
	expect(writeDotenv('', {})).toBe('');
});

it('quotes values so they read back the same', () => {
	const values = {
		URL: 'https://example.com/a?b=c',
		SPACE: 'two words',
		DOLLAR: 'pa$$word',
		HASH: 'a #b',
		BOTH: `it's "x" \\ $y`,
		MULTI: 'one\ntwo'
	};
	const written = writeDotenv('', values);
	expect(parseDotenv(written)).toEqual(values);
	expect(written).toContain("DOLLAR='pa$$word'");
});

it('finds references in a compose file', () => {
	const compose = 'environment:\n  A: ${LOG_LEVEL}\n  B: $PORT\n  C: ${HOST:-x}\n  D: $$ESCAPED';
	expect(referenced(compose, 'LOG_LEVEL')).toBe(true);
	expect(referenced(compose, 'PORT')).toBe(true);
	expect(referenced(compose, 'HOST')).toBe(true);
	expect(referenced(compose, 'ESCAPED')).toBe(false);
	expect(referenced(compose, 'LOG')).toBe(false);
});
