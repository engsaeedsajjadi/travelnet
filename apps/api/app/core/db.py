"""Engine/session management and per-transaction tenant context for PostgreSQL RLS."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, future=True)


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)


@dataclass(frozen=True)
class DbContext:
    """Values exposed to RLS policies via ``current_setting('app.*')``.

    They are only ever derived from the authenticated principal on the server side.
    """

    user_id: uuid.UUID | None = None
    agency_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    is_platform: bool = False


_SET_CONTEXT_SQL = text(
    "SELECT set_config('app.user_id', :u, true), "
    "set_config('app.agency_id', :a, true), "
    "set_config('app.supplier_id', :s, true), "
    "set_config('app.is_platform', :p, true)"
)


def _params(ctx: DbContext) -> dict[str, str]:
    return {
        "u": str(ctx.user_id) if ctx.user_id else "",
        "a": str(ctx.agency_id) if ctx.agency_id else "",
        "s": str(ctx.supplier_id) if ctx.supplier_id else "",
        "p": "on" if ctx.is_platform else "off",
    }


@event.listens_for(Session, "after_begin")
def _reapply_context(session: Session, _tx: object, connection: Connection) -> None:
    """Every new transaction re-applies the session's context (SET LOCAL dies at commit)."""
    ctx = session.info.get("db_ctx")
    if isinstance(ctx, DbContext):
        connection.execute(_SET_CONTEXT_SQL, _params(ctx))


def apply_context(session: Session, ctx: DbContext) -> None:
    """Bind ``ctx`` to the session and apply it to the current transaction."""
    session.info["db_ctx"] = ctx
    session.execute(_SET_CONTEXT_SQL, _params(ctx))


def get_db() -> Iterator[Session]:
    """One session per request. Commit on success, rollback on error."""
    session = get_sessionmaker()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def platform_scope(session: Session) -> Iterator[None]:
    """Temporarily switch the transaction to platform RLS context (ADR-015, ADR-016).

    Only for narrowly scoped cross-tenant work (moving a supplier's inventory, posting to the
    platform ledger) whose preconditions the caller checked in its own context. The caller's
    context is restored afterwards; on error the transaction is aborted anyway.
    """
    prev = session.info.get("db_ctx")
    base = prev if isinstance(prev, DbContext) else DbContext()
    apply_context(
        session,
        DbContext(
            user_id=base.user_id,
            agency_id=base.agency_id,
            supplier_id=base.supplier_id,
            is_platform=True,
        ),
    )
    try:
        yield
    except BaseException:
        session.info["db_ctx"] = base
        raise
    apply_context(session, base)
