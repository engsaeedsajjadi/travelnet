"""DEMONSTRATION provider. Generates deterministic, clearly labeled fake offers.

It exists so the booking flow can be exercised end to end before any real supplier is
connected. Every offer carries is_sandbox=True and a "[DEMO]" title prefix; the provider
cannot be loaded when ALLOW_SANDBOX_PROVIDERS is false (always false in production).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.core.ratelimit import get_redis
from app.integrations.travel.base import (
    ConnectionConfig,
    Offer,
    OfferExpired,
    Operation,
    ProviderBooking,
    ProviderError,
    SearchQuery,
    ServiceType,
    TravelProvider,
    register,
)

_BASE_PRICE = {  # IRR per adult, demo only
    ServiceType.FLIGHT: 45_000_000,
    ServiceType.TRAIN: 12_000_000,
    ServiceType.BUS: 6_000_000,
    ServiceType.HOTEL: 30_000_000,
    ServiceType.TOUR: 150_000_000,
    ServiceType.TRANSFER: 8_000_000,
}


@register
class SandboxTravelProvider(TravelProvider):
    code = "sandbox_demo"
    display_name = "Sandbox demo provider (NOT REAL INVENTORY)"
    services = frozenset(ServiceType)
    capabilities = frozenset(Operation)
    is_sandbox = True

    def __init__(self, config: ConnectionConfig) -> None:
        if not get_settings().allow_sandbox_providers or not config.is_sandbox:
            raise ProviderError("Sandbox providers are disabled in this environment")
        super().__init__(config)

    def health_check(self) -> bool:
        return True

    def search(self, query: SearchQuery) -> list[Offer]:
        pax = query.adults + query.children
        offers = []
        for i in range(3):
            seed = f"{query.service}|{query.origin}|{query.destination}|{query.depart_date}|{i}"
            h = int(hashlib.sha256(seed.encode()).hexdigest()[:6], 16)
            unit = _BASE_PRICE[query.service] + (h % 40) * 250_000
            offers.append(
                Offer(
                    provider=self.code,
                    offer_id=f"demo-{hashlib.sha1(seed.encode()).hexdigest()[:16]}",  # noqa: S324
                    service=query.service,
                    title=(
                        f"[DEMO] {query.service.value} {query.origin or ''}"
                        f"→{query.destination} #{i + 1}"
                    ),
                    amount=unit * max(pax, 1),
                    currency="IRR",
                    expires_at=datetime.now(UTC) + timedelta(minutes=15),
                    is_sandbox=True,
                    details={"demo": True, "unit_amount": unit, "passengers": pax},
                )
            )
        return offers

    def revalidate_price(self, offer_id: str) -> Offer:
        if not offer_id.startswith("demo-"):
            raise OfferExpired("Unknown demo offer")
        return Offer(
            self.code,
            offer_id,
            ServiceType.FLIGHT,
            "[DEMO] revalidated",
            0,
            "IRR",
            datetime.now(UTC) + timedelta(minutes=15),
            True,
            {"demo": True},
            True,
        )

    def check_availability(self, offer_id: str, quantity: int) -> bool:
        return offer_id.startswith("demo-") and quantity <= 9

    def _store(self, ref: str, status: str) -> ProviderBooking:
        get_redis().set(f"sandbox-booking:{ref}", status, ex=86_400)
        return ProviderBooking(self.code, ref, status, True)

    def _idem(self, key: str, make: Any) -> ProviderBooking:
        r = get_redis()
        existing = r.get(f"sandbox-idem:{key}")
        if existing:
            return ProviderBooking(
                self.code,
                str(existing),
                str(r.get(f"sandbox-booking:{existing!s}") or "pending"),
                True,
            )
        booking: ProviderBooking = make()
        r.set(f"sandbox-idem:{key}", booking.provider_ref, ex=86_400)
        return booking

    def hold_inventory(self, offer_id: str, quantity: int, idempotency_key: str) -> ProviderBooking:
        return self._idem(
            idempotency_key, lambda: self._store(f"DEMO-{uuid.uuid4().hex[:10]}", "held")
        )

    def create_booking(
        self, offer_id: str, passengers: list[dict[str, Any]], idempotency_key: str
    ) -> ProviderBooking:
        return self._idem(
            idempotency_key, lambda: self._store(f"DEMO-{uuid.uuid4().hex[:10]}", "pending")
        )

    def confirm_booking(self, provider_ref: str, idempotency_key: str) -> ProviderBooking:
        return self._store(provider_ref, "confirmed")

    def cancel_booking(self, provider_ref: str, idempotency_key: str) -> ProviderBooking:
        return self._store(provider_ref, "cancelled")

    def get_booking_status(self, provider_ref: str) -> ProviderBooking:
        status = get_redis().get(f"sandbox-booking:{provider_ref}")
        if status is None:
            raise ProviderError("Unknown demo booking")
        return ProviderBooking(self.code, provider_ref, str(status), True)

    def retrieve_documents(self, provider_ref: str) -> list[dict[str, Any]]:
        return [
            {
                "type": "voucher",
                "title": "[DEMO] Not a valid travel document",
                "provider_ref": provider_ref,
            }
        ]
