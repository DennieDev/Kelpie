# Kelpie

Git-driven management UI for Docker Swarm stacks and Docker Compose projects.

Kelpie deploys stacks from a git repository, shows exactly what is running and why something
isn't, and writes changes made in the UI back to git. A failed deploy never changes what's in
git: it is marked failed, and rolling back is a deploy of an older revision you ask for.

It is free software under the AGPL-3.0, with every feature in the one image, including OIDC
login, roles per stack, and the audit log. No paid edition, no account, no telemetry.

> Early development. Nothing here is ready for use yet.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/screenshots/stack-dark.png">
  <img src="site/src/assets/screenshots/stack-light.png" alt="A stack in Kelpie: the running revision, a newer one in git, and its services">
</picture>

<details>
<summary>More screenshots</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/screenshots/deploy-dark.png">
  <img src="site/src/assets/screenshots/deploy-light.png" alt="A deploy in progress">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/screenshots/conflict-dark.png">
  <img src="site/src/assets/screenshots/conflict-light.png" alt="A 3-way diff after git moved during an edit">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/screenshots/overview-dark.png">
  <img src="site/src/assets/screenshots/overview-light.png" alt="The overview page">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/screenshots/editor-dark.png">
  <img src="site/src/assets/screenshots/editor-light.png" alt="Editing a stack">
</picture>

</details>

Documentation, including the API reference, is at [kelpie.run](https://kelpie.run).
The design notes are in [docs/design.md](docs/design.md).

## Running on Docker Swarm

[deploy/docker-compose.yml](deploy/docker-compose.yml) runs the server, an agent on every node,
and Postgres, behind Traefik. Keys and the database URL are Swarm secrets; see
[Installing](https://kelpie.run/install/).

The agent mounts the Docker socket and the host filesystem read-only. It answers only to the
server (shared token, encrypted overlay network) and gives Kelpie what a manager can't see on
its own: container logs and terminals on every node, bind mount checks before a deploy,
per-node CPU, memory, and disk usage, and image and volume details.

## Other hosts and clusters

Kelpie deploys to the Swarm it runs on, and to any other Docker host or Swarm cluster with an
agent that connects back to it. Add an endpoint under Endpoints; Kelpie shows a key and the
command that starts the agent:

```sh
docker run -d --name kelpie-agent --restart always \
  -v /var/run/docker.sock:/var/run/docker.sock -v /:/host:ro \
  -e KELPIE_EDGE_KEY=... ghcr.io/denniedev/kelpie:latest agent
```

The host needs no open ports, only a way to reach Kelpie. Point a stack at the endpoint in its
`kelpie.yaml`:

```yaml
endpoint: edge-01
type: compose
```

The key gives full Docker access to that host, so keep it secret. Set `KELPIE_PUBLIC_URL` when
Kelpie is behind a proxy, so the key carries the external address.

## Secrets

Kelpie reads SOPS-encrypted `secrets.env` files with an age key. Generate one with
`kelpie generate-age-key`, give it to Kelpie as `KELPIE_AGE_KEY` (or the
`kelpie_age_key` Swarm secret), and list its public key in the repository's `.sops.yaml` next
to your own:

```yaml
creation_rules:
  - path_regex: secrets\.env$
    age: >-
      age1kelpie...,
      age1yourownkey...
```

Reference a value from a compose file with `secrets: name: environment: KEY`. Kelpie turns it
into a Swarm secret whose name includes a hash of the value, so rotating a secret is a normal
rolling update.

## Image updates

Add an `x-updates` block to a service to have Kelpie look for newer images:

```yaml
services:
  api:
    image: ghcr.io/acme/api:2.4.1
    x-updates:
      mode: version   # or digest, to follow a moving tag
      allow: minor    # patch, minor, or major
      action: pr      # commit, pr, notify, or none
```

Updates are commits or pull requests like any other change, so the stack's deploy mode decides
what happens next. Credentials for private registries go under Registries; Kelpie also uses
them to check images before a deploy and passes them to Swarm.

## Vulnerability scans

Kelpie scans the images running services use with Trivy, which is in the image, every 24 hours
and after each deploy. A stack's Vulnerabilities tab lists what was found per service, and new
critical vulnerabilities are sent as `cve.found` notifications. Trivy's database (about 2 GB) is
kept in `KELPIE_DATA_DIR`; `KELPIE_SCAN_INTERVAL=0` turns scanning off.

## Notifications and drift

Under Notifications, send deploy results, approval requests, image updates, vulnerabilities,
drift, node, agent, or endpoint outages, and disks that are almost full
(`KELPIE_DISK_ALERT_PERCENT`, 90 by default) to a webhook, Slack, Discord, or email. Email needs
an SMTP server:

```sh
KELPIE_SMTP_HOST=smtp.example.com
KELPIE_SMTP_PORT=587
KELPIE_SMTP_USERNAME=kelpie
KELPIE_SMTP_PASSWORD=...        # or the kelpie_smtp_password Swarm secret
KELPIE_SMTP_FROM=kelpie@example.com
```

After each deploy Kelpie remembers how the Swarm services looked and flags a stack as drifted
when someone changes them by hand. Deploying again puts them back.

## Login and roles

The first admin logs in with a password. Add an OpenID Connect provider under Access → Login
providers; the page shows the redirect URI to register with the provider. Behind a proxy, set
`KELPIE_PUBLIC_URL` (for example `https://kelpie.example.com`) so the redirect URI uses the
external address.

Users from a provider start without roles. Map values of the provider's groups claim to Kelpie
groups, then give the groups a role, either on everything or on single stacks:

- viewer: stacks, services, logs, history
- operator: also deploy, approve, roll back, restart, and open terminals
- editor: also edit files and secrets
- admin: everything, including repositories and access

Logins, changes, secret reveals, terminal sessions, and refused attempts end up in the audit log.

Set `KELPIE_SEPARATE_APPROVER=true` to stop people from approving their own changes on stacks
in `approve` mode.

## History

Finished deployments and unused revisions are deleted after 90 days, keeping at least the newest 20
per stack. Audit entries are kept for a year. Change this with `KELPIE_DEPLOYMENT_RETENTION`,
`KELPIE_KEEP_DEPLOYMENTS`, and `KELPIE_AUDIT_RETENTION` (for example `30d`, or `0d` to keep
everything).

## Development

Requirements: [uv](https://docs.astral.sh/uv/), Docker, and Node.js 22+ for the frontend.

```sh
docker compose -f compose.dev.yaml up -d   # Postgres on localhost:5432
cp .env.example .env
uv sync
uv run kelpie migrate
uv run kelpie create-admin
uv run kelpie server --reload
```

The API is then available on http://localhost:8000 (`/api/docs` for the OpenAPI UI). Kelpie
talks to the Docker daemon from `KELPIE_DOCKER_HOST`, `DOCKER_HOST`, or the local socket, and
needs a Swarm manager for the Swarm views.

Copy `.env.example` to `.env` first. It sets a local data directory (git mirrors live there) and
has a slot for `KELPIE_SECRET_KEY`, which encrypts repository credentials; generate one with
`uv run kelpie generate-key`.

Instead of `create-admin`, set `KELPIE_INITIAL_ADMIN_PASSWORD` (at least 12 characters) to have
the server create an `admin` user on first start, when no users exist yet.

Frontend, with the dev server proxying `/api` to the backend:

```sh
cd frontend
npm install
npm run dev
```

Screenshots for the README and the docs come from made-up data in `frontend/screenshots/`.
After a frontend build, `npm run screenshots` renders them again with Playwright.

Checks:

```sh
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

Tests marked `postgres` run when `KELPIE_TEST_DATABASE_URL` is set, for example
`postgresql+asyncpg://kelpie:kelpie@localhost:5432/kelpie_test`.

The integration tests in `tests/integration` deploy to a real three-node Swarm running in
Docker-in-Docker containers (Linux only):

```sh
docker build -t kelpie:dev .
KELPIE_SWARM_AGENT_IMAGE=kelpie:dev tests/integration/swarm.sh up > .swarm.env
set -a; . ./.swarm.env; set +a
uv run pytest tests/integration
tests/integration/swarm.sh down
```

Without `KELPIE_SWARM_AGENT_IMAGE` the Swarm runs without agents and the tests that need them
are skipped.

Frontend tests: `npm test` in `frontend` runs the unit and component tests. With the test Swarm
and Postgres from above, `frontend/e2e/run.sh` builds the frontend, starts a server, and runs
the Playwright suite against it.

### Site

The site at kelpie.run lives in `site` (Astro Starlight). The API reference is built from
the server's OpenAPI document, so export that first:

```sh
cd site
npm install
npm run openapi
npm run dev
```

The release workflow publishes the site to GitHub Pages after each release. Run the Site
workflow by hand to publish a docs fix in between.

### Releasing

Set the version in `pyproject.toml` (for example `0.2.0`, or `0.2.0rc1` for a pre-release), run
`uv lock`, and change the image tags in the docs to match (a test fails until they do). Commit,
and push a matching annotated tag (`v0.2.0`, or `v0.2.0-rc.1`). The tag's
message becomes the release notes, above the generated changelog. The release workflow runs CI,
publishes `ghcr.io/denniedev/kelpie` for amd64 and arm64, and creates the GitHub release.
Pre-releases don't move `latest`.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), and
[SECURITY.md](SECURITY.md) for reporting security problems.

## License

AGPL-3.0-or-later. See [LICENSE](LICENSE).
