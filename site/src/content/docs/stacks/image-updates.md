---
title: Image updates
description: Have Kelpie look for newer images with an x-updates block.
---

An `x-updates` block on a service asks Kelpie to look for newer images:

```yaml title="stacks/app/compose.yaml"
services:
  api:
    image: ghcr.io/acme/api:2.4.1
    x-updates:
      mode: version
      allow: minor
      action: pr
```

| Key | Values | Default | Meaning |
| --- | --- | --- | --- |
| `mode` | `version`, `digest`, `none` | required | `version` looks for newer tags. `digest` follows a moving tag such as `latest` and reports when it points somewhere new. |
| `allow` | `patch`, `minor`, `major` | `minor` | For `version`: the largest step to take. `minor` allows `2.4.1` to `2.5.0` but not `3.0.0`. |
| `match` | a regular expression | inferred from the tag | Which tags count. `2.4.1-alpine` gives `^\d+\.\d+\.\d+-alpine$`, so `-alpine` stays `-alpine`. |
| `action` | `commit`, `pr`, `notify`, `none` | `notify` | Commit the new tag, open a pull request, only send a notification, or only show it in Kelpie. |

## When checks run

Every six hours (`KELPIE_UPDATE_INTERVAL`), and within a minute of any change to the stack in
git. Operators can also start a check from the stack page with **Check for updates now**, or
with `POST /api/stacks/{id}/updates/check`.

## How a check works

With `digest`, Kelpie asks the registry where the tag points now and compares that with the
digest pinned in the compose file. Without a pin, it compares with the digest the running service
or container uses. If Kelpie can't see one, for example before the first deploy or while the
endpoint is offline, it uses the last digest it saw running, or else takes where the tag points at
the first check as the starting point.

With `version`, Kelpie lists the repository's tags and picks the newest one that `match` and
`allow` permit. An image pinned to a digest stays pinned, to the new tag's digest.

Each service with a policy ends up in one of these states on the stack page:

| State | Meaning |
| --- | --- |
| current | No newer image. |
| available | A newer image was found. |
| error | The check failed, for example because the tag doesn't exist or the registry refused. The error is shown. |
| disabled | `mode: none`. |

Kelpie acts on each new image once. A later check that finds the same image doesn't commit, open
a pull request, or notify again. If the action failed, the next check tries again. Services set to
`commit` that update in the same check share one commit.

A failed check or action sends the `update.failed` [notification](/operations/notifications/),
once per error.

## What happens next

Updates go through git like every other change. A commit or merged pull request creates a
revision, and the stack's [deploy mode](/stacks/deploys/#deploy-modes) decides whether it deploys.
Pull requests need a forge set on the repository (GitHub, GitLab, or Gitea/Forgejo).

## Private registries

Add credentials under Registries. Kelpie uses them to look for updates, to check that images
exist before a deploy, and passes them to Swarm with `--with-registry-auth`.
