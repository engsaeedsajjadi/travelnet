"""Hand-off of paid TravelNet invoices for electronic invoicing (سامانه مودیان).

Direct submission to the tax portal needs the company's registered memory ID, a signing key
and the portal's current API rules, which only the company and its accountant can provide
(BLOCKERS B-07). Until then ``EINVOICE_MODE=export`` writes each paid invoice as a JSON file
(TravelNet's own documented format, not the portal's schema) that the accountant imports
into their Moodian software or uploads manually. Each invoice is exported exactly once.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import DbContext, apply_context, get_sessionmaker
from app.core.jalali import to_jalali
from app.modules.agencies.models import Agency
from app.modules.subscriptions.models import SubscriptionInvoice
from app.modules.suppliers.models import Supplier

FORMAT = "travelnet-einvoice-v1"


def _jalali(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    y, m, d = to_jalali(dt.astimezone(ZoneInfo("Asia/Tehran")).date())
    return f"{y:04d}/{m:02d}/{d:02d}"


def _buyer(db: Session, inv: SubscriptionInvoice) -> dict[str, Any]:
    party: Any = (
        db.get(Agency, inv.agency_id) if inv.agency_id else db.get(Supplier, inv.supplier_id)
    )
    return {
        "type": "agency" if inv.agency_id else "supplier",
        "id": str(party.id) if party else None,
        "legal_name": getattr(party, "legal_name", None) or getattr(party, "name_fa", None),
        "national_id": getattr(party, "national_id", None),
        "phone": getattr(party, "phone", None),
    }


def document(db: Session, inv: SubscriptionInvoice) -> dict[str, Any]:
    s = get_settings()
    return {
        "format": FORMAT,
        "notice": "TravelNet export for the accountant; not the tax portal's own schema.",
        "invoice_number": inv.number,
        "issued_at": inv.issued_at.isoformat(),
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
        "paid_at_jalali": _jalali(inv.paid_at),
        "currency": inv.currency,
        "seller": {
            "legal_name": s.seller_legal_name,
            "national_id": s.seller_national_id,
            "economic_code": s.seller_economic_code,
            "postal_code": s.seller_postal_code,
            "address": s.seller_address,
            "phone": s.seller_phone,
        },
        "buyer": _buyer(db, inv),
        "lines": [
            {
                "description": f"اشتراک {inv.plan_name_fa}",
                "service_code": inv.plan_code,
                "period_start": inv.period_start.isoformat(),
                "period_end": inv.period_end.isoformat(),
                "quantity": 1,
                "unit_price": inv.amount,
                "net_amount": inv.amount,
                "vat_rate_bps": inv.tax_rate_bps,
                "vat_amount": inv.tax_amount,
                "total": inv.total,
            }
        ],
        "totals": {"net": inv.amount, "vat": inv.tax_amount, "total": inv.total},
        "payment_method": inv.payment_method,
    }


def export_pending(out_dir: str | None = None, limit: int = 500) -> int:
    """Write pending paid invoices as JSON files and mark them exported. Returns the count.
    A file is written before its row is marked, and its name is the invoice number, so a
    crash in between only rewrites the same file on the next run."""
    target = Path(out_dir or get_settings().einvoice_export_dir)
    target.mkdir(parents=True, exist_ok=True)
    done = 0
    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        rows = (
            db.execute(
                select(SubscriptionInvoice)
                .where(SubscriptionInvoice.einvoice_status == "pending")
                .order_by(SubscriptionInvoice.paid_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        for inv in rows:
            path = target / f"{inv.number}.json"
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(document(db, inv), ensure_ascii=False, indent=2), "utf-8")
            tmp.replace(path)
            inv.einvoice_status = "exported"
            inv.einvoice_ref = path.name
            inv.einvoice_at = datetime.now(UTC)
            done += 1
    return done
