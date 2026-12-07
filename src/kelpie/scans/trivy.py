# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scanning images for known vulnerabilities with the `trivy` binary."""

import json
import tempfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kelpie.process import CommandTimeout, run

SEVERITIES = ("critical", "high", "medium", "low", "unknown")
TIMEOUT = 900


class ScanError(Exception):
    pass


@dataclass
class Report:
    findings: list[dict[str, Any]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        found = Counter(f["severity"] for f in self.findings)
        return {s: found.get(s, 0) for s in SEVERITIES}


def severity(value: object) -> str:
    text = str(value or "").lower()
    return text if text in SEVERITIES else "unknown"


def parse(output: str) -> Report:
    try:
        data = json.loads(output)
    except json.JSONDecodeError as exc:
        raise ScanError(f"trivy printed something other than JSON: {exc}") from exc
    findings = []
    seen = set()
    for result in data.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            key = (vuln.get("VulnerabilityID"), vuln.get("PkgName"), vuln.get("InstalledVersion"))
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                {
                    "id": str(vuln.get("VulnerabilityID") or ""),
                    "severity": severity(vuln.get("Severity")),
                    "package": str(vuln.get("PkgName") or ""),
                    "installed": str(vuln.get("InstalledVersion") or ""),
                    "fixed": vuln.get("FixedVersion") or None,
                    "title": (vuln.get("Title") or "")[:300] or None,
                    "url": vuln.get("PrimaryURL") or None,
                    "target": str(result.get("Target") or ""),
                }
            )
    order = {s: i for i, s in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: (order[str(f["severity"])], str(f["id"]), str(f["package"])))
    return Report(findings)


async def scan(binary: str, image: str, cache_dir: Path, env: Mapping[str, str]) -> Report:
    """Scan an image straight from its registry. `env` carries DOCKER_CONFIG for logins."""
    with tempfile.TemporaryDirectory(prefix="kelpie-trivy-") as tmp:
        output = Path(tmp) / "report.json"
        await _run(binary, image, cache_dir, env, output)
        try:
            return parse(output.read_text())
        except OSError as exc:
            raise ScanError(f"trivy wrote no report: {exc}") from exc


async def _run(
    binary: str, image: str, cache_dir: Path, env: Mapping[str, str], output: Path
) -> None:
    args = [
        binary,
        "image",
        "--quiet",
        "--format",
        "json",
        "--scanners",
        "vuln",
        "--image-src",
        "remote",
        "--cache-dir",
        str(cache_dir),
        "--timeout",
        f"{TIMEOUT}s",
        "--skip-version-check",
        "--disable-telemetry",
        "--output",
        str(output),
        image,
    ]
    try:
        result = await run(args, env=env, timeout=TIMEOUT + 60, check=False)
    except CommandTimeout as exc:
        raise ScanError(str(exc)) from exc
    except FileNotFoundError as exc:
        raise ScanError(f"{binary} is not installed.") from exc
    if not result.ok:
        raise ScanError(result.summary())
