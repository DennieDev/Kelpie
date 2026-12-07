# SPDX-License-Identifier: AGPL-3.0-or-later
"""ORM models. Import every model module here so Alembic sees all tables."""

from kelpie.db import Base
from kelpie.models.access import (
    AuditEntry,
    Group,
    GroupMapping,
    GroupMember,
    LoginState,
    OidcProvider,
    Outcome,
    Role,
    RoleBinding,
)
from kelpie.models.branding import Branding
from kelpie.models.notification import (
    STACK_EVENTS,
    ChannelKind,
    DiskAlert,
    EventType,
    NotificationChannel,
    NotificationSubscription,
)
from kelpie.models.registry import ImageCheck, Registry
from kelpie.models.scan import ImageScan, ServiceImage
from kelpie.models.stack import (
    Deployment,
    DeploymentEvent,
    DeploymentStatus,
    DeployMode,
    EditMode,
    Endpoint,
    GitAuth,
    Repository,
    Revision,
    Stack,
    StackType,
)
from kelpie.models.user import ApiToken, Session, User

__all__ = [
    "STACK_EVENTS",
    "ApiToken",
    "AuditEntry",
    "Base",
    "Branding",
    "ChannelKind",
    "DeployMode",
    "Deployment",
    "DeploymentEvent",
    "DeploymentStatus",
    "DiskAlert",
    "EditMode",
    "Endpoint",
    "EventType",
    "GitAuth",
    "Group",
    "GroupMapping",
    "GroupMember",
    "ImageCheck",
    "ImageScan",
    "LoginState",
    "NotificationChannel",
    "NotificationSubscription",
    "OidcProvider",
    "Outcome",
    "Registry",
    "Repository",
    "Revision",
    "Role",
    "RoleBinding",
    "ServiceImage",
    "Session",
    "Stack",
    "StackType",
    "User",
]
