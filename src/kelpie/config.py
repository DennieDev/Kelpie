# SPDX-License-Identifier: AGPL-3.0-or-later
import re
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SWARM_SECRETS_DIR = Path("/run/secrets")

LogLevel = Literal["debug", "info", "warning", "error"]

_DURATION = re.compile(r"(\d+)([smhdw])")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days", "w": "weeks"}


def _parse_duration(value: Any) -> Any:
    """Accepts `90`, `30s`, `5m`, `6h`, `90d`, `2w`, and combinations such as `1h30m`.

    Anything else is left to pydantic, which also reads ISO 8601 (`PT6H`) and `HH:MM:SS`.
    """
    if not isinstance(value, str):
        return value
    text = value.strip().lower()
    if text.isdigit():
        return timedelta(seconds=int(text))
    parts = _DURATION.findall(text)
    if parts and "".join(n + u for n, u in parts) == text:
        return sum((timedelta(**{_UNITS[u]: int(n)}) for n, u in parts), timedelta())
    return value


Duration = Annotated[timedelta, BeforeValidator(_parse_duration)]


class Settings(BaseSettings):
    """Configuration from `KELPIE_*` environment variables, `.env`, and Swarm secrets.

    A Swarm secret named after the variable in lower case (`kelpie_database_url`) works too.
    """

    model_config = SettingsConfigDict(
        env_prefix="KELPIE_",
        env_file=".env",
        secrets_dir=SWARM_SECRETS_DIR if SWARM_SECRETS_DIR.is_dir() else None,
        extra="ignore",
    )

    database_url: SecretStr = SecretStr("postgresql+asyncpg://kelpie:kelpie@localhost:5432/kelpie")
    migrate_on_start: bool = True

    host: str = "0.0.0.0"
    port: int = 8000
    log_level: LogLevel = "info"
    static_dir: Path | None = None
    # External URL, such as https://kelpie.example.com. Used for OIDC redirect URIs; without
    # it they are built from the request.
    public_url: str | None = None
    # Comma-separated IPs or CIDRs whose X-Forwarded-For/-Proto headers are trusted.
    trusted_proxies: str = "127.0.0.1"

    # Unset means the usual resolution: DOCKER_HOST, then the local socket.
    docker_host: str | None = None

    initial_admin_username: str = "admin"
    initial_admin_password: SecretStr | None = None
    session_idle_timeout: Duration = timedelta(hours=8)
    session_max_age: Duration = timedelta(days=7)
    session_cookie: str = "kelpie_session"

    # Encrypts git and registry credentials in the database. Generate one with
    # `kelpie generate-key`. Without it, repositories can only use public URLs.
    secret_key: SecretStr | None = None
    # age secret key (AGE-SECRET-KEY-...) for SOPS-encrypted secrets.env files. Generate one
    # with `kelpie generate-age-key` and add its public key to each repository's .sops.yaml.
    age_key: SecretStr | None = None
    sops_binary: str = "sops"

    @field_validator("secret_key")
    @classmethod
    def _fernet_key(cls, value: SecretStr | None) -> SecretStr | None:
        from cryptography.fernet import Fernet

        if value is not None and value.get_secret_value():
            try:
                Fernet(value.get_secret_value().encode())
            except ValueError:
                raise ValueError(
                    "not a valid key; generate one with `kelpie generate-key`"
                ) from None
        return value

    @field_validator("age_key")
    @classmethod
    def _age_key(cls, value: SecretStr | None) -> SecretStr | None:
        from kelpie.sops import age_recipient

        if value is not None and value.get_secret_value():
            try:
                age_recipient(value.get_secret_value())
            except ValueError:
                raise ValueError(
                    "not an age secret key; generate one with `kelpie generate-age-key`"
                ) from None
        return value

    # Identity for commits Kelpie makes; the author is the logged-in user.
    commit_name: str = "Kelpie"
    commit_email: str = "kelpie@localhost"
    # Git checkouts and SSH known_hosts live here.
    data_dir: Path = Path("/var/lib/kelpie")
    # Set to false to run the API without the git poller and deploy worker.
    background_jobs: bool = True
    # Allow file:// and plain-path repository URLs. Off by default, since they read the
    # server's own filesystem.
    allow_local_repositories: bool = False
    # How often services with an x-updates policy are checked for newer images.
    update_interval: Duration = timedelta(hours=6)
    # How often running Swarm services are compared with what was last deployed.
    drift_interval: Duration = timedelta(minutes=5)
    # Announce a node's filesystem once it is this full (percent of usable space); 0 turns
    # the alert off. It counts as recovered 5 points below.
    disk_alert_percent: float = Field(default=90, ge=0, le=100)
    # How often running images are scanned for vulnerabilities with Trivy; 0 turns scanning off.
    scan_interval: Duration = timedelta(hours=24)
    trivy_binary: str = "trivy"
    # Send cve.found for new vulnerabilities of this severity or worse.
    scan_notify_severity: Literal["critical", "high", "medium", "low", "none"] = "critical"
    # Outgoing mail for email notification channels.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # starttls, tls (implicit, usually port 465), or none
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_from: str = "kelpie@localhost"
    deploy_timeout: Duration = timedelta(minutes=5)
    # A Swarm deploy succeeds only once its services have run this long without a task failing.
    deploy_stable_for: Duration = timedelta(seconds=15)
    command_timeout: Duration = timedelta(minutes=2)
    # Refuse to let someone approve, or deploy on an approve-mode stack, a revision they
    # authored. Authors are matched on the commit's email address.
    separate_approver: bool = False
    # Finished deployments and their logs older than this are deleted, but each stack keeps at
    # least `keep_deployments` of them. Revisions without deployments age out the same way.
    # 0d keeps everything.
    deployment_retention: Duration = timedelta(days=90)
    keep_deployments: int = 20
    audit_retention: Duration = timedelta(days=365)

    # Shared between server and agents; agents refuse to start without it.
    agent_token: SecretStr | None = None
    agent_port: int = 9001
    # How the server finds agents: a Swarm DNS name that resolves to every agent task
    # (`tasks.agent` inside the Kelpie stack), or a fixed comma-separated list of URLs.
    agent_dns: str | None = None
    agent_urls: str | None = None
    # Set on agents outside Kelpie's own Swarm: the key from the endpoint's page in Kelpie.
    # The agent then connects out to the server instead of listening.
    edge_key: SecretStr | None = None
    # Where the agent sees the host's root filesystem (mounted read-only).
    host_root: Path = Path("/host")


@lru_cache
def get_settings() -> Settings:
    return Settings()
