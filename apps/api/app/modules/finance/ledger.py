"""Double-entry posting. Every function here runs in platform RLS context (the ledger is the
platform's books) and restores the caller's context afterwards."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import func, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.db import platform_scope
from app.core.errors import InvalidState
from app.modules.finance.models import JournalEntry, JournalLine, LedgerAccount

# key -> (kind, normal side, Persian name, allow_negative)
PLATFORM_ACCOUNTS: dict[str, tuple[str, str, str, bool]] = {
    "gateway_clearing": ("asset", "debit", "وجوه در راه درگاه پرداخت", True),
    "bank": ("asset", "debit", "حساب بانکی تراول‌نت", True),
    "unearned": ("liability", "credit", "وجوه دریافتی رزروهای قطعی‌نشده", False),
    "commission_revenue": ("revenue", "credit", "درآمد کمیسیون تراول‌نت", True),
    "refunds_payable": ("liability", "credit", "بازپرداخت‌های در انتظار", False),
    "subscription_revenue": ("revenue", "credit", "درآمد اشتراک", True),
    "vat_payable": ("liability", "credit", "مالیات بر ارزش افزوده پرداختنی", False),
}


def _get_or_create(db: Session, code: str, **values: object) -> LedgerAccount:
    with platform_scope(db):
        db.execute(
            pg_insert(LedgerAccount)
            .values(id=uuid.uuid4(), code=code, **values)
            .on_conflict_do_nothing(index_elements=["code"])
        )
        return db.execute(select(LedgerAccount).where(LedgerAccount.code == code)).scalar_one()


def platform_account(db: Session, key: str, currency: str = "IRR") -> LedgerAccount:
    kind, side, name, neg = PLATFORM_ACCOUNTS[key]
    return _get_or_create(
        db,
        f"platform:{key}:{currency}",
        name_fa=name,
        kind=kind,
        normal_side=side,
        owner="platform",
        currency=currency,
        allow_negative=neg,
    )


def agency_wallet(db: Session, agency_id: uuid.UUID, currency: str = "IRR") -> LedgerAccount:
    return _get_or_create(
        db,
        f"agency:{agency_id}:wallet:{currency}",
        name_fa="کیف پول آژانس",
        kind="liability",
        normal_side="credit",
        owner="agency",
        agency_id=agency_id,
        currency=currency,
        allow_negative=False,
    )


def supplier_payable(db: Session, supplier_id: uuid.UUID, currency: str = "IRR") -> LedgerAccount:
    # May go negative: a refund after a payout leaves the supplier owing TravelNet, which is
    # netted against later payouts. Payouts themselves are limited to the available balance.
    return _get_or_create(
        db,
        f"supplier:{supplier_id}:payable:{currency}",
        name_fa="بستانکاری تأمین‌کننده",
        kind="liability",
        normal_side="credit",
        owner="supplier",
        supplier_id=supplier_id,
        currency=currency,
        allow_negative=True,
    )


def find_account(db: Session, code: str) -> LedgerAccount | None:
    """Read in the caller's own context (RLS decides visibility)."""
    return db.execute(select(LedgerAccount).where(LedgerAccount.code == code)).scalar_one_or_none()


def balance(db: Session, account: LedgerAccount) -> int:
    """Balance on the account's normal side, in minor units."""
    sign = (
        JournalLine.credit - JournalLine.debit
        if account.normal_side == "credit"
        else JournalLine.debit - JournalLine.credit
    )
    with platform_scope(db):
        return int(
            db.execute(
                select(func.coalesce(func.sum(sign), 0)).where(JournalLine.account_id == account.id)
            ).scalar_one()
        )


def lock(db: Session, account: LedgerAccount) -> None:
    with platform_scope(db):
        db.execute(select(LedgerAccount.id).where(LedgerAccount.id == account.id).with_for_update())


@dataclass(frozen=True)
class Line:
    account: LedgerAccount
    debit: int = 0
    credit: int = 0


def _delta(line: Line) -> int:
    return (
        line.credit - line.debit
        if line.account.normal_side == "credit"
        else line.debit - line.credit
    )


def post(
    db: Session,
    *,
    kind: str,
    source_key: str,
    memo: str,
    lines: list[Line],
    currency: str = "IRR",
    booking_id: uuid.UUID | None = None,
    payment_id: uuid.UUID | None = None,
    is_sandbox: bool = False,
    actor: uuid.UUID | None = None,
) -> JournalEntry:
    """Post one balanced entry, once per ``source_key`` (a repeat returns the first entry)."""
    lines = [ln for ln in lines if ln.debit or ln.credit]
    if len(lines) < 2:
        raise ValueError("A journal entry needs at least two lines")
    for ln in lines:
        if ln.debit < 0 or ln.credit < 0 or (ln.debit and ln.credit):
            raise ValueError("Each line is either a positive debit or a positive credit")
        if ln.account.currency != currency:
            raise ValueError("Line currency differs from the entry currency")
    if sum(ln.debit for ln in lines) != sum(ln.credit for ln in lines):
        raise ValueError("Unbalanced journal entry")

    with platform_scope(db):
        existing = db.execute(
            select(JournalEntry).where(JournalEntry.source_key == source_key)
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        ids = sorted({ln.account.id for ln in lines})
        accounts = {
            a.id: a
            for a in db.execute(
                select(LedgerAccount)
                .where(LedgerAccount.id.in_(ids))
                .order_by(LedgerAccount.id)
                .with_for_update()
            ).scalars()
        }
        deltas: dict[uuid.UUID, int] = {}
        for ln in lines:
            deltas[ln.account.id] = deltas.get(ln.account.id, 0) + _delta(ln)
        for acc_id, delta in deltas.items():
            acc = accounts[acc_id]
            if (
                delta < 0
                and not acc.allow_negative
                and balance(db, acc) + delta + acc.credit_limit < 0
            ):
                raise InvalidState(
                    "Insufficient funds",
                    code="insufficient_funds",
                    details={"account": acc.code.split(":")[0]},
                )
        entry = JournalEntry(
            id=uuid.uuid4(),
            reference="JE-" + secrets.token_hex(5).upper(),
            kind=kind,
            source_key=source_key,
            booking_id=booking_id,
            payment_id=payment_id,
            currency=currency,
            memo=memo[:300],
            is_sandbox=is_sandbox,
            created_by=actor,
        )
        db.add(entry)
        db.flush()
        db.execute(
            insert(JournalLine),
            [
                {
                    "id": uuid.uuid4(),
                    "entry_id": entry.id,
                    "account_id": ln.account.id,
                    "debit": ln.debit,
                    "credit": ln.credit,
                }
                for ln in lines
            ],
        )
        # Run the deferred balance/floor checks now so a violation surfaces here, not at commit.
        db.execute(text("SET CONSTRAINTS journal_lines_balanced, journal_lines_floor IMMEDIATE"))
        db.execute(text("SET CONSTRAINTS journal_lines_balanced, journal_lines_floor DEFERRED"))
        return entry
