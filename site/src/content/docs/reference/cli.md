---
title: Command line
description: The kelpie command and its subcommands.
---

The image's entry point is `kelpie`. Run a subcommand in a running server container with
`docker exec`, or in a throwaway one:

```sh
docker run --rm ghcr.io/denniedev/kelpie generate-key
```

| Command | |
| --- | --- |
| `kelpie server [--host HOST] [--port PORT] [--no-migrate]` | Run the web server. `--no-migrate` skips database migrations on start. |
| `kelpie agent [--port PORT]` | Run the node agent, or an edge agent when `KELPIE_EDGE_KEY` is set. |
| `kelpie migrate [REVISION]` | Apply database migrations, up to `head` by default. |
| `kelpie create-admin [--username NAME] [--password-stdin]` | Create an admin user. Asks for the password unless it comes from standard input. |
| `kelpie set-password USERNAME [--password-stdin]` | Set a local user's password. |
| `kelpie generate-key` | Print a new value for `KELPIE_SECRET_KEY`. |
| `kelpie generate-age-key` | Print a new value for `KELPIE_AGE_KEY`, with its public key in a comment line. |
| `kelpie version` | Print the version. |

To reset a password on a running install:

```sh
docker exec -it "$(docker ps -q -f name=kelpie_server)" \
  kelpie set-password admin
```
