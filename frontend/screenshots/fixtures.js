// SPDX-License-Identifier: AGPL-3.0-or-later
// Made-up API responses for the screenshots. The browser's clock is fixed at `now`, so the
// images only change when the UI does.

export const now = Date.parse('2026-11-30T14:35:00Z');
const minutes = (n) => new Date(now - n * 60_000).toISOString();
const hours = (n) => minutes(n * 60);
const days = (n) => hours(n * 24);

const id = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const sha = (seed) => {
	let out = '';
	let x = seed;
	while (out.length < 40) {
		x = (x * 1103515245 + 12345) % 2147483648;
		out += x.toString(16);
	}
	return out.slice(0, 40);
};

export const ids = {
	auth: id(1),
	blog: id(2),
	monitoring: id(3),
	shop: id(4),
	traefik: id(5),
	repo: id(10),
	running: id(20)
};

const repository = { id: ids.repo, name: 'infra' };

function revision(n, message, author, at) {
	return {
		id: id(100 + n),
		commit: sha(n),
		tree: sha(n + 1000),
		message,
		author,
		committed_at: at,
		created_at: at
	};
}

const rev = {
	auth: revision(1, 'Raise Keycloak memory limit to 1 GiB', 'Jamie Hughes', days(3)),
	blog: revision(2, 'Update ghost to 6.4.1', 'kelpie', hours(3)),
	monitoringOld: revision(3, 'Add alert for disk usage above 85%', 'Oliver Bennett', days(2)),
	monitoring: revision(4, 'Scrape the shop API metrics endpoint', 'Oliver Bennett', minutes(40)),
	shopOld: revision(5, 'Add Redis for sessions', 'Emma Clarke', days(1)),
	shop: revision(6, 'Run three API replicas', 'Emma Clarke', minutes(3)),
	traefik: revision(7, 'Enable HTTP/3', 'Jamie Hughes', days(6))
};

function deployment(n, stack, revision, status, trigger, startedAt, finishedAt, stage = null) {
	return {
		id: n === 'running' ? ids.running : id(200 + n),
		stack_id: ids[stack],
		stack_name: stack,
		revision,
		status,
		stage,
		trigger,
		error: null,
		created_at: startedAt,
		started_at: startedAt,
		finished_at: finishedAt,
		prune: true,
		pull_images: true
	};
}

const deploys = {
	shop: deployment('running', 'shop', rev.shop, 'running', 'approved', minutes(2), null, 'converge'),
	blog: deployment(1, 'blog', rev.blog, 'succeeded', 'image update', hours(3), hours(3)),
	monitoring: deployment(2, 'monitoring', rev.monitoringOld, 'succeeded', 'manual', days(2), days(2)),
	auth: deployment(3, 'auth', rev.auth, 'succeeded', 'git', days(3), days(3)),
	traefik: deployment(4, 'traefik', rev.traefik, 'succeeded', 'git', days(6), days(6)),
	shopOld: deployment(5, 'shop', rev.shopOld, 'succeeded', 'approved', days(1), days(1)),
	monitoringFailed: deployment(6, 'monitoring', rev.monitoringOld, 'failed', 'git', days(2), days(2), 'preflight')
};
deploys.monitoringFailed.error =
	'Bind mount /srv/prometheus/rules does not exist on worker-2.';

function stack(name, fields) {
	return {
		id: ids[name],
		name,
		path: `stacks/${name}`,
		repository,
		type: 'swarm',
		endpoint: null,
		deploy_mode: 'auto',
		edit_mode: 'commit',
		config_error: null,
		removed_at: null,
		drift: [],
		drift_checked_at: minutes(4),
		...fields
	};
}

const stacks = [
	stack('auth', {
		latest_revision: rev.auth,
		last_good_revision: rev.auth,
		last_deployment: deploys.auth,
		drift: ['keycloak: replicas 2 → 1']
	}),
	stack('blog', {
		type: 'compose',
		endpoint: 'edge-01',
		latest_revision: rev.blog,
		last_good_revision: rev.blog,
		last_deployment: deploys.blog
	}),
	stack('monitoring', {
		deploy_mode: 'manual',
		latest_revision: rev.monitoring,
		last_good_revision: rev.monitoringOld,
		last_deployment: deploys.monitoring
	}),
	stack('shop', {
		deploy_mode: 'approve',
		edit_mode: 'pr',
		latest_revision: rev.shop,
		last_good_revision: rev.shopOld,
		last_deployment: deploys.shop
	}),
	stack('traefik', {
		latest_revision: rev.traefik,
		last_good_revision: rev.traefik,
		last_deployment: deploys.traefik
	})
];

const health = {
	[ids.auth]: { state: 'healthy', problems: [] },
	[ids.blog]: { state: 'healthy', problems: [] },
	[ids.monitoring]: { state: 'healthy', problems: [] },
	[ids.shop]: { state: 'degraded', problems: ['api: 2/3 running'] },
	[ids.traefik]: { state: 'healthy', problems: [] }
};

const nodes = [
	['manager-1', 'manager', true, '10.0.0.11'],
	['worker-1', 'worker', false, '10.0.0.21'],
	['worker-2', 'worker', false, '10.0.0.22']
].map(([hostname, role, leader, address], i) => ({
	id: `node${i + 1}abcdef0123456789`,
	hostname,
	role,
	availability: 'active',
	state: 'ready',
	message: null,
	address,
	leader,
	manager_reachability: role === 'manager' ? 'reachable' : null,
	engine_version: '29.1.2',
	os: 'linux',
	architecture: 'x86_64',
	cpus: role === 'manager' ? 4 : 8,
	memory_bytes: (role === 'manager' ? 8 : 32) * 1024 ** 3,
	labels: {},
	engine_labels: {}
}));

const port = (published, target) => ({ published, target, protocol: 'tcp', mode: 'ingress' });

function service(stackName, name, image, desired, running, ports = [], mode = 'replicated') {
	return {
		id: `svc-${stackName}-${name}`,
		name: `${stackName}_${name}`,
		stack: stackName,
		image,
		mode,
		replicas_desired: desired,
		replicas_running: running,
		ports,
		update_status: null,
		created_at: days(30),
		updated_at: days(2)
	};
}

const services = [
	service('auth', 'keycloak', 'quay.io/keycloak/keycloak:26.4', 1, 1),
	service('auth', 'postgres', 'postgres:18-alpine', 1, 1),
	service('monitoring', 'alertmanager', 'prom/alertmanager:v0.29.0', 1, 1),
	service('monitoring', 'grafana', 'grafana/grafana:12.2.1', 1, 1),
	service('monitoring', 'node-exporter', 'prom/node-exporter:v1.10.2', 3, 3, [], 'global'),
	service('monitoring', 'prometheus', 'prom/prometheus:v3.7.3', 1, 1),
	service('shop', 'api', 'ghcr.io/acme/shop-api:2.14.0', 3, 2),
	service('shop', 'redis', 'redis:8-alpine', 1, 1),
	service('shop', 'web', 'ghcr.io/acme/shop-web:2.14.0', 2, 2),
	service('traefik', 'traefik', 'traefik:v3.6', 1, 1, [port(80, 80), port(443, 443)])
];
services.find((s) => s.name === 'shop_api').update_status = {
	state: 'updating',
	message: 'update in progress',
	started_at: minutes(2),
	completed_at: null
};

function container(service, slot, node, image, fields = {}) {
	return {
		ref: `task-${service}-${slot}`,
		name: `${service}.${slot}`,
		container_id: sha(slot * 31 + service.length).slice(0, 12),
		node,
		node_id: nodes.find((n) => n.hostname === node).id,
		state: 'running',
		desired_state: 'running',
		status: 'Up 2 days',
		health: null,
		error: null,
		image,
		updated_at: days(2),
		current: true,
		...fields
	};
}

function serviceRow(summary, containers) {
	const { name, image, mode, replicas_desired, replicas_running, ports, update_status } = summary;
	return {
		name: name.split('_').slice(1).join('_'),
		full_name: name,
		service_id: summary.id,
		image,
		mode,
		replicas_desired,
		replicas_running,
		ports,
		update_status,
		containers
	};
}

const svc = (name) => services.find((s) => s.name === name);

const monitoringContainers = {
	type: 'swarm',
	endpoint: null,
	agents: true,
	health: { state: 'healthy', problems: [] },
	services: [
		serviceRow(svc('monitoring_alertmanager'), [
			container('monitoring_alertmanager', 1, 'worker-1', 'prom/alertmanager:v0.29.0')
		]),
		serviceRow(svc('monitoring_grafana'), [
			container('monitoring_grafana', 1, 'worker-2', 'grafana/grafana:12.2.1', {
				health: 'healthy'
			})
		]),
		serviceRow(
			svc('monitoring_node-exporter'),
			nodes.map((n, i) =>
				container('monitoring_node-exporter', i + 1, n.hostname, 'prom/node-exporter:v1.10.2')
			)
		),
		serviceRow(svc('monitoring_prometheus'), [
			container('monitoring_prometheus', 1, 'worker-1', 'prom/prometheus:v3.7.3', {
				health: 'healthy'
			})
		])
	]
};

const shopContainers = {
	type: 'swarm',
	endpoint: null,
	agents: true,
	health: health[ids.shop],
	services: [
		serviceRow(svc('shop_api'), [
			container('shop_api', 1, 'worker-1', 'ghcr.io/acme/shop-api:2.14.0', { health: 'healthy' }),
			container('shop_api', 2, 'worker-2', 'ghcr.io/acme/shop-api:2.14.0', { health: 'healthy' }),
			container('shop_api', 3, 'worker-1', 'ghcr.io/acme/shop-api:2.14.0', {
				state: 'starting',
				status: 'Starting',
				health: 'starting',
				updated_at: minutes(1)
			})
		]),
		serviceRow(svc('shop_redis'), [container('shop_redis', 1, 'worker-2', 'redis:8-alpine')]),
		serviceRow(svc('shop_web'), [
			container('shop_web', 1, 'worker-1', 'ghcr.io/acme/shop-web:2.14.0'),
			container('shop_web', 2, 'worker-2', 'ghcr.io/acme/shop-web:2.14.0')
		])
	]
};

const updates = [
	{
		stack_id: ids.monitoring,
		stack_name: 'monitoring',
		service: 'grafana',
		current_ref: 'grafana/grafana:12.2.1',
		candidate_ref: 'grafana/grafana:12.3.0',
		status: 'available',
		policy: { mode: 'version', allow: 'minor', action: 'pr' },
		error: null,
		checked_at: minutes(25),
		action_taken: 'pr_opened',
		action_ref: 'https://git.example.com/acme/infra/pulls/42'
	},
	{
		stack_id: ids.monitoring,
		stack_name: 'monitoring',
		service: 'prometheus',
		current_ref: 'prom/prometheus:v3.7.3',
		candidate_ref: null,
		status: 'current',
		policy: { mode: 'version', allow: 'patch', action: 'commit' },
		error: null,
		checked_at: minutes(25),
		action_taken: null,
		action_ref: null
	},
	{
		stack_id: ids.blog,
		stack_name: 'blog',
		service: 'ghost',
		current_ref: 'ghost:6.4.1',
		candidate_ref: null,
		status: 'current',
		policy: { mode: 'version', allow: 'minor', action: 'commit' },
		error: null,
		checked_at: minutes(25),
		action_taken: 'committed',
		action_ref: rev.blog.commit
	}
];

function scanned(stack_id, stack_name, service, image, counts) {
	const [critical, high, medium, low] = counts;
	return {
		stack_id,
		stack_name,
		service,
		image,
		digest: 'sha256:' + service.padEnd(64, '0').slice(0, 64),
		scanned_at: minutes(70),
		error: null,
		counts: { critical, high, medium, low, unknown: 0 },
		findings: null
	};
}

const scans = [
	scanned(ids.monitoring, 'monitoring', 'alertmanager', 'prom/alertmanager:v0.29.0', [0, 1, 3, 2]),
	scanned(ids.monitoring, 'monitoring', 'grafana', 'grafana/grafana:12.2.1', [1, 4, 9, 6]),
	scanned(ids.monitoring, 'monitoring', 'node-exporter', 'prom/node-exporter:v1.10.2', [0, 0, 2, 1]),
	scanned(ids.monitoring, 'monitoring', 'prometheus', 'prom/prometheus:v3.7.3', [0, 2, 4, 3]),
	scanned(ids.shop, 'shop', 'redis', 'redis:8-alpine', [0, 0, 1, 0])
];

const grafanaFindings = [
	finding('CVE-2026-31337', 'critical', 'golang.org/x/net', 'v0.38.0', 'v0.41.0', 'HTTP/2 server memory exhaustion via crafted frames'),
	finding('CVE-2026-20991', 'high', 'libcrypto3', '3.5.4-r0', '3.5.5-r0', 'openssl: out-of-bounds read in X.509 name checks'),
	finding('CVE-2026-18822', 'high', 'github.com/golang-jwt/jwt/v5', 'v5.2.1', 'v5.2.3', 'Excessive memory use when parsing headers'),
	finding('CVE-2026-11043', 'high', 'busybox', '1.37.0-r18', null, 'busybox: tar path traversal with crafted archives'),
	finding('CVE-2026-27410', 'high', 'stdlib', 'v1.24.6', 'v1.24.9', 'net/http: request smuggling with chunked encoding')
];

function finding(id, severity, pkg, installed, fixed, title) {
	return {
		id,
		severity,
		package: pkg,
		installed,
		fixed,
		title,
		url: `https://avd.aquasec.com/nvd/${id.toLowerCase()}`,
		target: 'usr/share/grafana/bin/grafana'
	};
}

const events = [
	[150, 'resolve', 'info', `Checking out stacks/shop at ${rev.shop.commit.slice(0, 12)}`],
	[146, 'validate', 'info', 'Validating compose.yaml'],
	[140, 'preflight', 'info', 'Checking images, mounts, and references'],
	[135, 'apply', 'info', 'Deploying stack shop'],
	[
		128,
		'apply',
		'info',
		'Updating service shop_web (id: 3hd8a0zpq1w7e5r9t2y4u6i8o)\n' +
			'Updating service shop_api (id: 7k2m9xq1z3c5v7b9n1m3l5k7j)\n' +
			'Updating service shop_redis (id: q9w2e4rt6y8u0i2o4p6a8s0d1)'
	],
	[125, 'converge', 'info', 'Waiting for the rollout.'],
	[118, 'converge', 'info', 'shop_api updating, shop_redis 1/1 running, shop_web updating'],
	[60, 'converge', 'info', 'shop_api updating, shop_redis 1/1 running, shop_web 2/2 running']
].map(([secondsAgo, stage, level, message], i) => ({
	id: i + 1,
	at: new Date(now - secondsAgo * 1000).toISOString(),
	stage,
	level,
	message
}));

const shopCompose = `services:
  web:
    image: ghcr.io/acme/shop-web:2.14.0
    deploy:
      replicas: 2
      labels:
        - traefik.enable=true
        - traefik.http.routers.shop.rule=Host(\`shop.example.com\`)
        - traefik.http.services.shop.loadbalancer.server.port=3000
    networks: [default, traefik]

  api:
    image: ghcr.io/acme/shop-api:2.14.0
    environment:
      DATABASE_URL: postgres://shop@db.internal/shop
      REDIS_URL: redis://redis:6379
    secrets: [stripe_key, session_secret]
    deploy:
      replicas: 3
      update_config:
        order: start-first
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://localhost:8080/healthz"]
      interval: 10s
    x-updates:
      mode: version
      allow: minor
      action: pr

  redis:
    image: redis:8-alpine
    volumes:
      - redis:/data

volumes:
  redis:

networks:
  traefik:
    external: true

secrets:
  stripe_key:
    environment: STRIPE_KEY
  session_secret:
    environment: SESSION_SECRET
`;

export const conflict = {
	detail: 'The stack changed in git while you were editing.',
	tip: sha(77),
	conflicts: [
		{
			path: 'compose.yaml',
			base: shopCompose,
			theirs: shopCompose.replace('shop-web:2.14.0', 'shop-web:2.15.0').replace('shop-api:2.14.0', 'shop-api:2.15.0'),
			yours: shopCompose.replace('replicas: 3', 'replicas: 4'),
			merged: shopCompose
				.replace('shop-web:2.14.0', 'shop-web:2.15.0')
				.replace('shop-api:2.14.0', 'shop-api:2.15.0')
				.replace('replicas: 3', 'replicas: 4'),
			clean: true
		}
	]
};

const revisions = {
	[ids.monitoring]: [rev.monitoring, rev.monitoringOld],
	[ids.shop]: [rev.shop, rev.shopOld]
};

const deploymentsByStack = {
	[ids.monitoring]: [deploys.monitoring, deploys.monitoringFailed],
	[ids.shop]: [deploys.shop, deploys.shopOld]
};

const recent = [deploys.shop, deploys.blog, deploys.monitoring, deploys.monitoringFailed, deploys.auth];

const me = {
	id: id(50),
	username: 'jamie',
	name: 'Jamie Hughes',
	email: 'jamie@example.com',
	local: false,
	global_role: 'admin',
	stack_roles: {},
	token: null
};

const system = {
	name: 'manager-1',
	docker_version: '29.1.2',
	os: 'Debian GNU/Linux 13 (trixie)',
	architecture: 'x86_64',
	cpus: 4,
	memory_bytes: 8 * 1024 ** 3,
	containers: 14,
	containers_running: 14,
	images: 23,
	swarm: {
		state: 'active',
		node_id: nodes[0].id,
		is_manager: true,
		cluster_id: 'k3j2h1g0f9e8d7c6',
		managers: 1,
		nodes: 3,
		error: null
	}
};

const GIB = 1024 ** 3;
const fs = (path, type, totalGib, percent, docker = false) => {
	const total = totalGib * GIB;
	const used = Math.round((total * percent) / 100);
	return { path, type, total, used, free: total - used, percent, docker };
};

function hostMetrics(node, i, filesystems, cpuBase, memory) {
	let x = 7 + i;
	const noise = () => {
		x = (x * 1103515245 + 12345) % 2147483648;
		return x / 2147483648 - 0.5;
	};
	const end = now / 1000;
	const disk = Math.max(...filesystems.map((f) => f.percent));
	const history = Array.from({ length: 120 }, (_, n) => ({
		at: end - (119 - n) * 30,
		cpu: Math.round((cpuBase + 9 * Math.sin(n / 8) + (n > 92 && n < 104 ? 28 : 0) + 6 * noise()) * 10) / 10,
		memory: Math.round((memory - 1.5 + n / 80 + noise()) * 10) / 10,
		disk: Math.round((disk - 0.4 + (n / 119) * 0.4) * 10) / 10
	}));
	const last = history[history.length - 1];
	return {
		key: node.id,
		name: node.hostname,
		node_id: node.id,
		endpoint_id: null,
		endpoint: null,
		at: end,
		error: null,
		history,
		stats: {
			cpus: node.cpus,
			cpu_percent: last.cpu,
			load: [0.42 * node.cpus * (last.cpu / 50), 0.38 * node.cpus * 0.4, 0.31 * node.cpus * 0.4].map(
				(v) => Math.round(v * 100) / 100
			),
			memory: {
				total: node.memory_bytes,
				used: Math.round((node.memory_bytes * last.memory) / 100),
				available: Math.round((node.memory_bytes * (100 - last.memory)) / 100),
				swap_total: 2 * GIB,
				swap_used: 0.1 * GIB
			},
			uptime: (23 * 24 + 5) * 3600 + 1260,
			filesystems
		}
	};
}

const metrics = {
	interval: 30,
	disk_alert_percent: 90,
	hosts: [
		hostMetrics(
			nodes[0],
			0,
			[fs('/', 'ext4', 40, 52.3), fs('/srv', 'xfs', 500, 34.1), fs('/var/lib/docker', 'xfs', 200, 91.2, true)],
			16,
			61
		),
		hostMetrics(nodes[1], 1, [fs('/', 'ext4', 250, 63.8, true)], 34, 72),
		hostMetrics(nodes[2], 2, [fs('/', 'ext4', 250, 48.5, true)], 27, 55)
	]
};

const nodeDisk = {
	filesystem: null,
	images: { count: 41, size: 23.4 * GIB, reclaimable: null },
	containers: { count: 18, size: 0.4 * GIB, reclaimable: null },
	volumes: { count: 12, size: 131.7 * GIB, reclaimable: null },
	build_cache: { count: 0, size: 0, reclaimable: null }
};

/** The response for a GET to `path` (without the /api prefix), or undefined. */
export function respond(path) {
	const stackMatch = path.match(/^stacks\/([^/]+)(?:\/(.+))?$/);
	if (stackMatch) {
		const [, stackId, rest] = stackMatch;
		const s = stacks.find((x) => x.id === stackId);
		if (!s) return undefined;
		if (!rest) return s;
		if (rest === 'revisions') return revisions[stackId] ?? [s.latest_revision];
		if (rest === 'deployments') return deploymentsByStack[stackId] ?? [s.last_deployment];
		if (rest === 'containers') return stackId === ids.shop ? shopContainers : monitoringContainers;
		if (rest === 'updates') return updates.filter((u) => u.stack_id === stackId);
		if (rest === 'vulnerabilities') {
			const services = scans
				.filter((x) => x.stack_id === stackId)
				.map((x) => ({ ...x, findings: x.service === 'grafana' ? grafanaFindings : [] }));
			return { enabled: true, reason: null, services };
		}
		if (rest === 'files') {
			return {
				commit: rev.shop.commit,
				has_secrets: true,
				files: [
					{ path: 'compose.yaml', content: shopCompose, binary: false, size: shopCompose.length },
					{
						path: 'kelpie.yaml',
						content: 'deploy: approve\nedits: pr\n',
						binary: false,
						size: 26
					}
				]
			};
		}
		return undefined;
	}
	if (path === `deployments/${ids.running}`) return { ...deploys.shop, events };
	const nodeMatch = path.match(/^nodes\/[^/]+\/(disk|images|volumes)$/);
	if (nodeMatch) return { disk: nodeDisk, images: [], volumes: [] }[nodeMatch[1]];
	return {
		'auth/me': me,
		branding: { title: null, logo_url: null },
		stacks,
		'stacks-health': health,
		unmanaged: [],
		system,
		services,
		nodes,
		metrics,
		tasks: [],
		deployments: recent,
		updates,
		vulnerabilities: { enabled: true, reason: null, services: scans }
	}[path];
}
