---
title: Vulnerability scans
description: Scan the images your services run for known vulnerabilities with Trivy.
---

Kelpie scans the image of every running service with [Trivy](https://trivy.dev), which ships in
the Kelpie image. Results are on the stack's Vulnerabilities tab, and services with critical
vulnerabilities are listed on the overview.

## What gets scanned

The images services actually run, as Docker reports them: by digest for Swarm services and for
Compose containers whose image came from a registry. Two services on the same image share one
scan. Trivy reads the image straight from the registry, using the credentials under Registries,
so nothing is pulled onto the server's Docker host.

Trivy looks at OS packages and at language packages installed in the image, such as Go
binaries, npm and Python packages, and Java archives. Images on a distribution release that is no longer
supported, such as Alpine 3.15, get no OS package findings: Trivy has no data for them, so an
empty result there doesn't mean the image is safe.

## When scans run

Every image is scanned again every 24 hours (`KELPIE_SCAN_INTERVAL`), since new vulnerabilities
are published all the time. A new image is scanned within five minutes of a deploy. Operators
can start a scan from the Vulnerabilities tab with **Scan again now**. A failed scan is tried
again after an hour, and the error is shown on the tab.

`KELPIE_SCAN_INTERVAL=0` turns scanning off.

## Notifications

When a scan finds vulnerabilities that weren't there before, Kelpie sends `cve.found`, one
message per stack listing what is new. By default only critical vulnerabilities count; set
`KELPIE_SCAN_NOTIFY_SEVERITY` to `high`, `medium`, `low`, or `none`. A vulnerability is announced
once per service.

The first scans after turning this on report everything that is already there.

## Vulnerability database

Trivy downloads its vulnerability database on the first scan and keeps it up to date. It is
about 2 GB, plus a Java database the first time an image contains Java archives, and is kept in
`KELPIE_DATA_DIR/trivy`, so keep that directory on a volume. Without internet access, or to use a mirror, set Trivy's own variables on the Kelpie
service, such as `TRIVY_DB_REPOSITORY`; every `TRIVY_*` variable is passed on to Trivy.
