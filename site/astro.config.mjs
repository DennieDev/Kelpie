// SPDX-License-Identifier: AGPL-3.0-or-later
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import starlightOpenAPI, { openAPISidebarGroups } from 'starlight-openapi';

export default defineConfig({
	site: 'https://kelpie.run',
	integrations: [
		starlight({
			title: 'Kelpie',
			description: 'Git-driven management UI for Docker Swarm stacks and Docker Compose projects.',
			logo: {
				light: './src/assets/logo-light.svg',
				dark: './src/assets/logo-dark.svg',
			},
			favicon: '/favicon.svg',
			social: [
				{ icon: 'github', label: 'GitHub', href: 'https://github.com/DennieDev/kelpie' },
			],
			editLink: {
				baseUrl: 'https://github.com/DennieDev/kelpie/edit/main/site/',
			},
			customCss: ['./src/styles/theme.css'],
			expressiveCode: {
				defaultProps: { wrap: true },
			},
			plugins: [
				starlightOpenAPI([
					{
						base: 'api',
						schema: './openapi.json',
						sidebar: { label: 'API reference', operations: { badges: true } },
					},
				]),
			],
			sidebar: [
				{
					label: 'Start here',
					items: ['introduction', 'install', 'first-stack'],
				},
				{
					label: 'Stacks',
					items: [
						'stacks/repository',
						'stacks/settings',
						'stacks/variables-and-secrets',
						'stacks/deploys',
						'stacks/editing',
						'stacks/image-updates',
						'stacks/vulnerabilities',
						'stacks/adopting',
					],
				},
				{
					label: 'Running Kelpie',
					items: [
						'operations/endpoints',
						'operations/node-usage',
						'operations/access',
						'operations/notifications',
						'operations/branding',
						'operations/webhooks',
						'operations/keys-and-backups',
						'operations/upgrading',
						'operations/self-managed',
					],
				},
				{
					label: 'Reference',
					items: ['reference/configuration', 'reference/cli', 'reference/api', 'architecture'],
				},
				...openAPISidebarGroups,
			],
		}),
	],
});
