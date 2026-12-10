from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.modules.system.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    actor_user_id: uuid.UUID | None,
    agency_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | str | None = None,
    data: dict[str, Any] | None = None,
    reason: str | None = None,
    category: str = "business",
    request_id: str | None = None,
    ip: str | None = None,
) -> None:
    """Append an audit record in the caller's transaction (commits/rolls back with it)."""
    # Core INSERT without RETURNING: the audit SELECT policy must not be needed to append.
    db.execute(
        insert(AuditLog).values(
            id=uuid.uuid4(),
            actor_user_id=actor_user_id,
            agency_id=agency_id,
            action=action,
            category=category,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            data=data or {},
            reason=reason,
            request_id=request_id,
            ip_address=ip,
        )
    )
