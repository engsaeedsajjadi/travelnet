"""Travel provider adapter framework (flight, rail, bus, hotel, tour, transfer).

Every adapter declares which normalized operations it supports. Callers must check
`supports()` — not every provider can hold inventory or cancel online. Errors are mapped to
`ProviderError` subclasses so the booking engine can decide on retry vs. compensation.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any, ClassVar, TypeVar

from app.core.ratelimit import get_redis


class ServiceType(StrEnum):
    FLIGHT = "flight"
    TRAIN = "train"
    BUS = "bus"
    HOTEL = "hotel"
    TOUR = "tour"
    TRANSFER = "transfer"


class Operation(StrEnum):
    HEALTH_CHECK = "health_check"
    SEARCH = "search"
    GET_OFFER = "get_offer"
    CHECK_AVAILABILITY = "check_availability"
    REVALIDATE_PRICE = "revalidate_price"
    HOLD_INVENTORY = "hold_inventory"
    CREATE_BOOKING = "create_booking"
    CONFIRM_BOOKING = "confirm_booking"
    CANCEL_BOOKING = "cancel_booking"
    GET_BOOKING_STATUS = "get_booking_status"
    RETRIEVE_DOCUMENTS = "retrieve_documents"


# Operations that are safe to retry automatically (no side effects at the provider).
IDEMPOTENT_OPS = {
    Operation.HEALTH_CHECK,
    Operation.SEARCH,
    Operation.GET_OFFER,
    Operation.CHECK_AVAILABILITY,
    Operation.REVALIDATE_PRICE,
    Operation.GET_BOOKING_STATUS,
    Operation.RETRIEVE_DOCUMENTS,
}


class ProviderError(Exception):
    retryable = False
    code = "provider_error"


class ProviderUnavailable(ProviderError):
    retryable = True
    code = "provider_unavailable"


class ProviderTimeout(ProviderError):
    retryable = True
    code = "provider_timeout"


class OfferExpired(ProviderError):
    code = "offer_expired"


class SoldOut(ProviderError):
    code = "sold_out"


class PriceChanged(ProviderError):
    code = "price_changed"

    def __init__(self, new_amount: int, currency: str) -> None:
        super().__init__(f"Price changed to {new_amount} {currency}")
        self.new_amount = new_amount
        self.currency = currency


class UnsupportedOperation(ProviderError):
    code = "unsupported_operation"


class CircuitOpen(ProviderError):
    retryable = True
    code = "circuit_open"


@dataclass(frozen=True)
class SearchQuery:
    service: ServiceType
    destination: str
    depart_date: date
    origin: str | None = None
    return_date: date | None = None
    adults: int = 1
    children: int = 0
    infants: int = 0
    rooms: int = 1


@dataclass(frozen=True)
class Offer:
    provider: str
    offer_id: str
    service: ServiceType
    title: str
    amount: int  # total, integer minor units
    currency: str
    expires_at: datetime  # price validity; after this, revalidate before selling
    is_sandbox: bool
    details: dict[str, Any] = field(default_factory=dict)
    availability_confirmed: bool = False  # True only right after a live check


@dataclass(frozen=True)
class ProviderBooking:
    provider: str
    provider_ref: str
    status: str  # held | pending | confirmed | cancelled | failed
    is_sandbox: bool
    amount: int | None = None
    currency: str | None = None


@dataclass(frozen=True)
class ConnectionConfig:
    """Resolved provider_connections row (credentials already decrypted, never logged)."""

    connection_id: str
    provider_code: str
    base_url: str | None
    credentials: dict[str, Any]
    is_sandbox: bool
    settings: dict[str, Any] = field(default_factory=dict)

    def __repr__(self) -> str:  # keep secrets out of logs/tracebacks
        return f"ConnectionConfig({self.provider_code!r}, sandbox={self.is_sandbox})"


class TravelProvider(ABC):
    code: ClassVar[str]
    display_name: ClassVar[str]
    services: ClassVar[frozenset[ServiceType]]
    capabilities: ClassVar[frozenset[Operation]]
    is_sandbox: ClassVar[bool] = False
    required_credentials: ClassVar[tuple[str, ...]] = ()

    def __init__(self, config: ConnectionConfig) -> None:
        missing = [k for k in self.required_credentials if not config.credentials.get(k)]
        if missing:
            raise ProviderError(f"Missing credentials: {', '.join(missing)}")
        self.config = config

    def supports(self, op: Operation) -> bool:
        return op in self.capabilities

    def _require(self, op: Operation) -> None:
        if not self.supports(op):
            raise UnsupportedOperation(f"{self.code} does not support {op}")

    @abstractmethod
    def health_check(self) -> bool: ...

    def search(self, query: SearchQuery) -> list[Offer]:
        raise UnsupportedOperation(Operation.SEARCH)

    def revalidate_price(self, offer_id: str) -> Offer:
        raise UnsupportedOperation(Operation.REVALIDATE_PRICE)

    def check_availability(self, offer_id: str, quantity: int) -> bool:
        raise UnsupportedOperation(Operation.CHECK_AVAILABILITY)

    def hold_inventory(self, offer_id: str, quantity: int, idempotency_key: str) -> ProviderBooking:
        raise UnsupportedOperation(Operation.HOLD_INVENTORY)

    def create_booking(
        self, offer_id: str, passengers: list[dict[str, Any]], idempotency_key: str
    ) -> ProviderBooking:
        raise UnsupportedOperation(Operation.CREATE_BOOKING)

    def confirm_booking(self, provider_ref: str, idempotency_key: str) -> ProviderBooking:
        raise UnsupportedOperation(Operation.CONFIRM_BOOKING)

    def cancel_booking(self, provider_ref: str, idempotency_key: str) -> ProviderBooking:
        raise UnsupportedOperation(Operation.CANCEL_BOOKING)

    def get_booking_status(self, provider_ref: str) -> ProviderBooking:
        raise UnsupportedOperation(Operation.GET_BOOKING_STATUS)

    def retrieve_documents(self, provider_ref: str) -> list[dict[str, Any]]:
        raise UnsupportedOperation(Operation.RETRIEVE_DOCUMENTS)


# ------------------------------------------------------------------ registry

_REGISTRY: dict[str, type[TravelProvider]] = {}

P = TypeVar("P", bound=type[TravelProvider])


def register[P: type[TravelProvider]](cls: P) -> P:
    _REGISTRY[cls.code] = cls
    return cls


def provider_classes() -> dict[str, type[TravelProvider]]:
    return dict(_REGISTRY)


def get_provider_class(code: str) -> type[TravelProvider]:
    try:
        return _REGISTRY[code]
    except KeyError as exc:
        raise ProviderError(f"Unknown provider adapter {code!r}") from exc


# ------------------------------------------------------------------ resilience

T = TypeVar("T")


class CircuitBreaker:
    """Redis-backed breaker shared by all API/worker processes.

    Opens after `threshold` consecutive failures; stays open `cooldown` seconds, then lets
    one trial call through (half-open).
    """

    def __init__(self, name: str, threshold: int = 5, cooldown: int = 30) -> None:
        self.name, self.threshold, self.cooldown = name, threshold, cooldown

    def _k(self, suffix: str) -> str:
        return f"cb:{self.name}:{suffix}"

    def is_open(self) -> bool:
        r = get_redis()
        return bool(r.exists(self._k("open")))

    def record_success(self) -> None:
        get_redis().delete(self._k("fails"), self._k("open"))

    def record_failure(self) -> None:
        r = get_redis()
        fails = int(r.incr(self._k("fails")))
        r.expire(self._k("fails"), self.cooldown * 4)
        if fails >= self.threshold:
            r.set(self._k("open"), "1", ex=self.cooldown)
            r.delete(self._k("fails"))


def call_provider[T](
    breaker: CircuitBreaker,
    op: Operation,
    fn: Callable[[], T],
    *,
    retries: int = 2,
    backoff_seconds: float = 0.2,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run a provider call with circuit breaking and retries (idempotent operations only)."""
    if breaker.is_open():
        raise CircuitOpen(f"{breaker.name} circuit is open")
    attempts = 1 + (retries if op in IDEMPOTENT_OPS else 0)
    for attempt in range(1, attempts + 1):
        try:
            result = fn()
        except ProviderError as exc:
            if exc.retryable:
                breaker.record_failure()
                if attempt < attempts and not breaker.is_open():
                    sleep(backoff_seconds * 2 ** (attempt - 1))
                    continue
            raise
        breaker.record_success()
        return result
    raise ProviderUnavailable("unreachable")  # pragma: no cover
