"""SMS / e-mail delivery of in-app notifications.

``enqueue`` runs inside the business transaction that created the notification, so a message
is queued only if the business change commits. ``dispatch_due`` sends outside any database
transaction (a slow provider never holds locks) and retries with backoff. Recipients are
resolved at send time: the customer, or the owner of the agency / supplier.
"""

from __future__ import annotations

import fnmatch
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import DbContext, apply_context, get_sessionmaker
from app.integrations.email.base import EmailDeliveryError, get_email_provider
from app.integrations.sms.base import SmsDeliveryError, get_sms_provider
from app.integrations.templating import csv_values, fill_text
from app.modules.identity.models import Role, User
from app.modules.identity.rbac import AGENCY_OWNER_ROLE, SUPPLIER_OWNER_ROLE
from app.modules.marketplace.models import Notification
from app.modules.notifications.models import NotificationDelivery

log = structlog.get_logger("notifications")

BACKOFF_MINUTES = (1, 5, 30, 120, 360, 720)
STALE_SENDING = timedelta(minutes=10)

DEFAULT_SMS = "تراول‌نت: {title}\n{link}"
DEFAULT_SUBJECT = "{title} | تراول‌نت"
DEFAULT_EMAIL = "{title}\n\n{body}\n\nمشاهده: {link}\n\n— تراول‌نت"


def _now() -> datetime:
    return datetime.now(UTC)


def outbound_kind(kind: str) -> bool:
    patterns = csv_values(get_settings().notify_outbound_kinds)
    return any(fnmatch.fnmatchcase(kind, p) for p in patterns)


def enqueue(db: Session, notification_id: uuid.UUID, kind: str) -> None:
    s = get_settings()
    if not outbound_kind(kind):
        return
    channels = [
        c for c, on in (("sms", s.notify_sms_enabled), ("email", s.notify_email_enabled)) if on
    ]
    for channel in channels:
        db.execute(
            insert(NotificationDelivery).values(
                id=uuid.uuid4(), notification_id=notification_id, channel=channel
            )
        )


# ---------------------------------------------------------------- rendering


@dataclass(frozen=True)
class Recipient:
    mobile: str | None
    email: str | None


def _owner(db: Session, table: Any, column: str, tenant_id: uuid.UUID, role: str) -> Recipient:
    row = db.execute(
        select(User.mobile, User.email)
        .join(table, table.user_id == User.id)
        .join(Role, Role.id == table.role_id)
        .where(getattr(table, column) == tenant_id, table.status == "active", Role.code == role)
        .order_by(table.created_at)
        .limit(1)
    ).one_or_none()
    return Recipient(row.mobile, row.email) if row else Recipient(None, None)


def resolve(db: Session, n: Notification) -> Recipient:
    from app.modules.agencies.models import AgencyUser  # noqa: PLC0415
    from app.modules.suppliers.models import SupplierUser  # noqa: PLC0415

    if n.user_id:
        u = db.get(User, n.user_id)
        return Recipient(u.mobile, u.email) if u and u.status == "active" else Recipient(None, None)
    if n.agency_id:
        return _owner(db, AgencyUser, "agency_id", n.agency_id, AGENCY_OWNER_ROLE)
    if n.supplier_id:
        return _owner(db, SupplierUser, "supplier_id", n.supplier_id, SUPPLIER_OWNER_ROLE)
    return Recipient(None, None)


def _templates() -> dict[str, dict[str, str]]:
    raw = get_settings().notify_templates
    data = json.loads(raw) if raw else {}
    return data if isinstance(data, dict) else {}


def render(n: Notification) -> dict[str, str]:
    s = get_settings()
    base = s.web_app_url if n.user_id else s.agency_app_url
    link = f"{base.rstrip('/')}{n.link}" if n.link else base
    params = {"title": n.title, "body": n.body or "", "link": link}
    custom = _templates().get(n.kind, {})
    return {
        "sms": fill_text(custom.get("sms", DEFAULT_SMS), params),
        "subject": fill_text(custom.get("subject", DEFAULT_SUBJECT), params),
        "email": fill_text(custom.get("email", DEFAULT_EMAIL), params),
    }


def mask(address: str) -> str:
    if "@" in address:
        name, _, domain = address.partition("@")
        return f"{name[:1]}***@{domain}"[:64]
    return f"{address[:6]}***{address[-3:]}"


# ---------------------------------------------------------------- dispatch


@dataclass
class DispatchResult:
    sent: int = 0
    failed: int = 0
    retry: int = 0
    skipped: int = 0


def _claim(limit: int) -> list[uuid.UUID]:
    now = _now()
    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        ids = list(
            db.execute(
                select(NotificationDelivery.id)
                .where(
                    NotificationDelivery.next_attempt_at <= now,
                    or_(
                        NotificationDelivery.status == "pending",
                        and_(
                            NotificationDelivery.status == "sending",
                            NotificationDelivery.updated_at < now - STALE_SENDING,
                        ),
                    ),
                )
                .order_by(NotificationDelivery.next_attempt_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).scalars()
        )
        if ids:
            db.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.id.in_(ids))
                .values(status="sending", attempts=NotificationDelivery.attempts + 1)
            )
    return ids


def _finish(delivery_id: uuid.UUID, **values: Any) -> None:
    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        db.execute(
            update(NotificationDelivery)
            .where(NotificationDelivery.id == delivery_id)
            .values(**values)
        )


def _deliver_one(delivery_id: uuid.UUID, result: DispatchResult) -> None:
    s = get_settings()
    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        d = db.get(NotificationDelivery, delivery_id)
        if d is None:
            return
        n = db.get(Notification, d.notification_id)
        if n is None:
            return
        channel, attempts = d.channel, d.attempts
        who = resolve(db, n)
        texts = render(n)
    enabled = s.notify_sms_enabled if channel == "sms" else s.notify_email_enabled
    address = who.mobile if channel == "sms" else who.email
    if not enabled or not address:
        result.skipped += 1
        _finish(
            delivery_id,
            status="skipped",
            last_error="channel disabled" if not enabled else "recipient has no address",
        )
        return
    try:
        if channel == "sms":
            sms = get_sms_provider()
            sms.send_text(address, texts["sms"])
            provider, sandbox = sms.name, sms.is_sandbox
        else:
            mail = get_email_provider()
            mail.send(address, texts["subject"], texts["email"])
            provider, sandbox = mail.name, mail.is_sandbox
    except (SmsDeliveryError, EmailDeliveryError, RuntimeError) as exc:
        final = attempts >= s.notify_max_attempts
        delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
        log.warning("notification_failed", channel=channel, attempts=attempts, final=final)
        if final:
            result.failed += 1
        else:
            result.retry += 1
        _finish(
            delivery_id,
            status="failed" if final else "pending",
            next_attempt_at=_now() + timedelta(minutes=delay),
            last_error=str(exc)[:300],
        )
        return
    result.sent += 1
    _finish(
        delivery_id,
        status="sent",
        sent_at=_now(),
        recipient_masked=mask(address),
        provider=provider,
        is_sandbox=sandbox,
        last_error=None,
    )


def dispatch_due(limit: int = 100) -> DispatchResult:
    result = DispatchResult()
    for delivery_id in _claim(limit):
        _deliver_one(delivery_id, result)
    return result


def counts(db: Session) -> dict[str, int]:
    from sqlalchemy import func  # noqa: PLC0415

    rows = db.execute(
        select(NotificationDelivery.status, func.count()).group_by(NotificationDelivery.status)
    ).all()
    return {str(k): int(v) for k, v in rows}
