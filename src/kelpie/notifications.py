# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sends events to webhook, Slack, Discord, and email channels."""

import asyncio
import hashlib
import hmac
import json
import logging
import smtplib
import ssl
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from kelpie.config import Settings
from kelpie.crypto import Cipher
from kelpie.models import (
    Branding,
    ChannelKind,
    EventType,
    NotificationChannel,
    NotificationSubscription,
)

log = logging.getLogger(__name__)


# Discord embed limits.
DISCORD_DESCRIPTION = 4096
DISCORD_TITLE = 256
DISCORD_FIELD = 1024
# Slack section text limit.
SLACK_TEXT = 3000

RED, ORANGE, BLUE, GREEN = 0xD9363E, 0xE8912D, 0x3B82F6, 0x2EA44F

COLORS = {
    EventType.DEPLOY_SUCCEEDED: GREEN,
    EventType.DEPLOY_FAILED: RED,
    EventType.APPROVAL_NEEDED: BLUE,
    EventType.DRIFT: ORANGE,
    EventType.UPDATE_AVAILABLE: BLUE,
    EventType.UPDATE_COMMITTED: GREEN,
    EventType.UPDATE_PR: BLUE,
    EventType.UPDATE_FAILED: RED,
    EventType.CVE_FOUND: RED,
    EventType.NODE_DOWN: RED,
    EventType.AGENT_UNREACHABLE: RED,
    EventType.ENDPOINT_DOWN: RED,
    EventType.DISK_FULL: RED,
    EventType.DISK_RECOVERED: GREEN,
    EventType.FORGE_TOKEN: ORANGE,
}


class DeliveryError(Exception):
    pass


@dataclass
class Event:
    type: EventType
    title: str
    text: str = ""
    stack_id: uuid.UUID | None = None
    stack_name: str | None = None
    # Path in the Kelpie UI, such as /deployments/<id>.
    link: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Shown as labelled values in chat messages.
    fields: list[tuple[str, str]] = field(default_factory=list)
    # Command output or a list of differences, shown in a code block.
    preformatted: bool = False


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def _body(event: Event, limit: int) -> str:
    if not event.text:
        return ""
    if event.preformatted:
        text = event.text.replace("```", "` ` `")
        return "```\n" + _clip(text, limit - 8) + "\n```"
    return _clip(event.text, limit)


def _fields(event: Event) -> list[tuple[str, str]]:
    fields = [("Stack", event.stack_name)] if event.stack_name else []
    return fields + [(k, v) for k, v in event.fields if v]


class Notifier:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        cipher: Cipher,
        http: httpx.AsyncClient,
    ) -> None:
        self.settings = settings
        self.sessionmaker = sessionmaker
        self.cipher = cipher
        self.http = http
        self._pending: set[asyncio.Task[None]] = set()

    def emit(self, event: Event) -> None:
        """Deliver in the background, so a slow channel never holds up a deploy."""
        task = asyncio.create_task(self.deliver(event), name=f"notify-{event.type}")
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def drain(self) -> None:
        while self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    async def _name(self) -> str:
        try:
            async with self.sessionmaker() as db:
                branding = await db.get(Branding, 1)
        except Exception:
            log.exception("Reading the branding failed")
            return "Kelpie"
        return (branding.title if branding else None) or "Kelpie"

    def _web_link(self, event: Event) -> str | None:
        link = self._link(event)
        return link if link and link.startswith("http") else None

    def _link(self, event: Event) -> str | None:
        if not event.link:
            return None
        base = (self.settings.public_url or "").rstrip("/")
        return f"{base}{event.link}" if base else event.link

    async def deliver(self, event: Event) -> None:
        try:
            async with self.sessionmaker() as db:
                matching = or_(
                    NotificationSubscription.stack_id.is_(None),
                    NotificationSubscription.stack_id == event.stack_id,
                )
                channels = await db.scalars(
                    select(NotificationChannel)
                    .options(selectinload(NotificationChannel.subscriptions))
                    .where(
                        NotificationChannel.enabled,
                        NotificationChannel.id.in_(
                            select(NotificationSubscription.channel_id).where(
                                NotificationSubscription.event.in_([event.type.value, "*"]),
                                matching,
                            )
                        ),
                    )
                )
                for channel in channels:
                    try:
                        await self.send(channel, event)
                    except DeliveryError as exc:
                        log.warning("Notification to %s failed: %s", channel.name, exc)
                        channel.last_error = str(exc)[:2000]
                    else:
                        channel.last_sent_at = datetime.now(UTC)
                        channel.last_error = None
                await db.commit()
        except Exception:
            log.exception("Delivering %s failed", event.type)

    async def send(self, channel: NotificationChannel, event: Event) -> None:
        try:
            url = self.cipher.decrypt(channel.url) if channel.url else None
            secret = self.cipher.decrypt(channel.signing_secret) if channel.signing_secret else None
        except (ValueError, RuntimeError) as exc:
            raise DeliveryError(f"Stored channel settings can't be decrypted: {exc}") from exc
        if channel.kind == ChannelKind.EMAIL:
            await self._email(channel, event)
            return
        if not url:
            raise DeliveryError("The channel has no URL.")
        if channel.kind == ChannelKind.SLACK:
            await self._slack(url, event)
        elif channel.kind == ChannelKind.DISCORD:
            await self._discord(url, event)
        else:
            await self._webhook(url, secret, event)

    async def _post(self, url: str, body: bytes, headers: dict[str, str]) -> None:
        try:
            response = await self.http.post(
                url, content=body, headers={"Content-Type": "application/json", **headers}
            )
        except httpx.HTTPError as exc:
            raise DeliveryError(f"Can't reach the endpoint: {exc}") from exc
        if response.status_code >= 300:
            raise DeliveryError(f"The endpoint answered HTTP {response.status_code}.")

    async def _webhook(self, url: str, secret: str | None, event: Event) -> None:
        body = json.dumps(
            {
                "event": event.type.value,
                "title": event.title,
                "text": event.text,
                "stack": {"id": str(event.stack_id), "name": event.stack_name}
                if event.stack_id
                else None,
                "link": self._link(event),
                "data": event.data,
                "at": event.at.isoformat(),
            },
            default=str,
        ).encode()
        headers = {"X-Kelpie-Event": event.type.value}
        if secret:
            headers["X-Kelpie-Signature"] = _sign(secret, body)
        await self._post(url, body, headers)

    async def _slack(self, url: str, event: Event) -> None:
        link = self._web_link(event)
        title = f"<{link}|{event.title}>" if link else event.title
        blocks: list[dict[str, Any]] = [
            {"type": "section", "text": {"type": "mrkdwn", "text": _clip(f"*{title}*", SLACK_TEXT)}}
        ]
        if body := _body(event, SLACK_TEXT):
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": body}})
        if fields := _fields(event):
            blocks.append(
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": _clip(f"*{k}*\n{v}", 2000)}
                        for k, v in fields[:10]
                    ],
                }
            )
        stamp = int(event.at.timestamp())
        when = f"<!date^{stamp}^{{date_short_pretty}} {{time}}|{event.at:%Y-%m-%d %H:%M} UTC>"
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"{await self._name()} · {when}"}],
            }
        )
        payload = {
            # Used in notifications and by clients that can't show blocks.
            "text": event.title,
            "attachments": [{"color": f"#{COLORS.get(event.type, BLUE):06x}", "blocks": blocks}],
        }
        await self._post(url, json.dumps(payload).encode(), {})

    async def _discord(self, url: str, event: Event) -> None:
        name = await self._name()
        embed: dict[str, Any] = {
            "title": _clip(event.title, DISCORD_TITLE),
            "color": COLORS.get(event.type, BLUE),
            "timestamp": event.at.isoformat(),
            "footer": {"text": name},
        }
        if link := self._web_link(event):
            embed["url"] = link
        if body := _body(event, DISCORD_DESCRIPTION):
            embed["description"] = body
        if fields := _fields(event):
            embed["fields"] = [
                {"name": k, "value": _clip(v, DISCORD_FIELD), "inline": True}
                for k, v in fields[:25]
            ]
        payload = {"username": name, "embeds": [embed], "allowed_mentions": {"parse": []}}
        await self._post(url, json.dumps(payload).encode(), {})

    async def _email(self, channel: NotificationChannel, event: Event) -> None:
        settings = self.settings
        if not settings.smtp_host:
            raise DeliveryError("KELPIE_SMTP_HOST is not set.")
        recipients = [r.strip() for r in (channel.recipients or "").split(",") if r.strip()]
        if not recipients:
            raise DeliveryError("The channel has no recipients.")
        message = EmailMessage()
        message["Subject"] = f"[Kelpie] {event.title}"
        message["From"] = settings.smtp_from
        message["To"] = ", ".join(recipients)
        link = self._link(event)
        message.set_content("\n\n".join(p for p in (event.text, link) if p) or event.title)
        password = settings.smtp_password.get_secret_value() if settings.smtp_password else None

        def send() -> None:
            context = ssl.create_default_context()
            smtp_class = smtplib.SMTP_SSL if settings.smtp_security == "tls" else smtplib.SMTP
            kwargs: dict[str, Any] = {"timeout": 20}
            if settings.smtp_security == "tls":
                kwargs["context"] = context
            with smtp_class(settings.smtp_host or "", settings.smtp_port, **kwargs) as smtp:
                if settings.smtp_security == "starttls":
                    smtp.starttls(context=context)
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, password or "")
                smtp.send_message(message)

        try:
            await asyncio.to_thread(send)
        except (OSError, smtplib.SMTPException) as exc:
            raise DeliveryError(f"Sending mail failed: {exc}") from exc
