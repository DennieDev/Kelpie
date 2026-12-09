// SPDX-License-Identifier: AGPL-3.0-or-later
import { fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, expect, it } from 'vitest';
import type { ContainerRow, ServiceRow, StackContainers } from '../types';
import StackServices from './StackServices.svelte';

afterEach(() => {
	document.body.innerHTML = '';
});

function task(name: string, state: string, current = true): ContainerRow {
	return {
		ref: name,
		name,
		container_id: null,
		node: 'node1',
		node_id: 'n1',
		state,
		desired_state: current ? 'running' : 'shutdown',
		status: null,
		health: null,
		error: null,
		image: 'app:2',
		updated_at: new Date().toISOString(),
		current
	};
}

function service(name: string, containers: ContainerRow[]): ServiceRow {
	return {
		name,
		full_name: `shop_${name}`,
		service_id: name,
		image: 'app:2',
		mode: 'replicated',
		replicas_desired: 1,
		replicas_running: 1,
		ports: [],
		update_status: null,
		containers
	};
}

function stack(...services: ServiceRow[]): StackContainers {
	return {
		type: 'swarm',
		endpoint: null,
		agents: true,
		health: { state: 'healthy', problems: [] },
		services
	};
}

const healthy = () =>
	stack(service('api', [task('api.1', 'running')]), service('web', [task('web.1', 'running')]));

function show(data: StackContainers, deploying = false) {
	return render(StackServices, {
		props: { stackId: 's1', data, operator: false, deploying, onchange: () => {} }
	});
}

it('keeps healthy services closed outside a deploy', () => {
	show(healthy());
	expect(screen.queryByText('api.1')).toBeNull();
	expect(screen.getByLabelText('Show the tasks of every service')).toBeTruthy();
});

it('opens every service during a deploy', () => {
	show(healthy(), true);
	expect(screen.getByText('api.1')).toBeTruthy();
	expect(screen.getByText('web.1')).toBeTruthy();
	expect(screen.getByLabelText('Hide the tasks of every service')).toBeTruthy();
});

it('shows starting tasks next to the ones they replace', () => {
	const data = stack(
		service('api', [task('api.1', 'starting'), task('api.1 old', 'running', false)]),
		service('web', [task('web.1', 'running')])
	);
	show(data);
	expect(screen.getByText('1 starting')).toBeTruthy();
	expect(screen.getByText('api.1')).toBeTruthy();
	expect(screen.getByText('api.1 old')).toBeTruthy();
	expect(screen.queryByText('web.1')).toBeNull();
});

it('expands and collapses all services', async () => {
	show(healthy());
	await fireEvent.click(screen.getByLabelText('Show the tasks of every service'));
	expect(screen.getByText('api.1')).toBeTruthy();
	expect(screen.getByText('web.1')).toBeTruthy();
	await fireEvent.click(screen.getByLabelText('Hide the tasks of every service'));
	expect(screen.queryByText('api.1')).toBeNull();
});

it('marks the services that drifted from the last deploy', () => {
	render(StackServices, {
		props: {
			stackId: 's1',
			data: healthy(),
			operator: false,
			drift: ['web: replicas changed from 1 to 3', 'cache: service was removed'],
			onchange: () => {}
		}
	});
	expect(screen.getAllByText('drifted')).toHaveLength(1);
	expect(screen.getByText('drifted').closest('tr')?.textContent).toContain('web');
});

it('offers scaling only for replicated services', () => {
	const global = { ...service('agent', [task('agent.1', 'running')]), mode: 'global' };
	render(StackServices, {
		props: {
			stackId: 's1',
			data: stack(service('api', [task('api.1', 'running')]), global),
			operator: true,
			onchange: () => {}
		}
	});
	expect(screen.getByTitle('Scale api')).toBeTruthy();
	expect(screen.queryByTitle('Scale agent')).toBeNull();
	expect(screen.getByTitle('Remove api')).toBeTruthy();
	expect(screen.getByTitle('Remove agent')).toBeTruthy();
});

it('leaves scaling and removing to operators', () => {
	show(healthy());
	expect(screen.queryByTitle('Scale api')).toBeNull();
	expect(screen.queryByTitle('Remove api')).toBeNull();
});
