"""Import every model so Alembic autogenerate and metadata see all tables."""

from app.modules.agencies.models import Agency, AgencyBranch, AgencyDocument, AgencyUser
from app.modules.bookings.models import Booking, BookingEvent, BookingItem, BookingPassenger
from app.modules.catalog.models import (
    BusDetails,
    FlightDetails,
    HotelDetails,
    Inventory,
    InventoryHistory,
    PricingRule,
    TourDetails,
    TrainDetails,
    TransferDetails,
    TravelProduct,
)
from app.modules.crm.models import CrmActivity, CrmContact, CrmCustomer
from app.modules.finance.models import (
    JournalEntry,
    JournalLine,
    LedgerAccount,
    Payment,
    Refund,
    SupplierPayout,
)
from app.modules.identity.models import (
    LoginEvent,
    OtpRequest,
    Permission,
    Role,
    RolePermission,
    User,
    UserIdentity,
    UserPlatformRole,
    UserSession,
)
from app.modules.marketplace.models import (
    Notification,
    OfferRevision,
    Partnership,
    PriceLock,
    Rfq,
    RfqOffer,
)
from app.modules.notifications.models import NotificationDelivery
from app.modules.reference.models import City, Province
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionInvoice,
    SubscriptionPlan,
)
from app.modules.suppliers.models import (
    ProviderConnection,
    Supplier,
    SupplierCapability,
    SupplierContract,
    SupplierDocument,
    SupplierUser,
)
from app.modules.support.models import Dispute, DisputeEvidence, SupportMessage, SupportTicket
from app.modules.system.models import AuditLog

__all__ = [
    "Agency",
    "AgencyBranch",
    "AgencyDocument",
    "AgencyUser",
    "AuditLog",
    "Booking",
    "BookingEvent",
    "BookingItem",
    "BookingPassenger",
    "BusDetails",
    "City",
    "CrmActivity",
    "CrmContact",
    "CrmCustomer",
    "Dispute",
    "DisputeEvidence",
    "FlightDetails",
    "HotelDetails",
    "Inventory",
    "InventoryHistory",
    "JournalEntry",
    "JournalLine",
    "LedgerAccount",
    "LoginEvent",
    "Notification",
    "NotificationDelivery",
    "OfferRevision",
    "OtpRequest",
    "Partnership",
    "Payment",
    "Permission",
    "PriceLock",
    "PricingRule",
    "ProviderConnection",
    "Province",
    "Refund",
    "Rfq",
    "RfqOffer",
    "Role",
    "RolePermission",
    "Subscription",
    "SubscriptionInvoice",
    "SubscriptionPlan",
    "Supplier",
    "SupplierCapability",
    "SupplierContract",
    "SupplierDocument",
    "SupplierPayout",
    "SupplierUser",
    "SupportMessage",
    "SupportTicket",
    "TourDetails",
    "TrainDetails",
    "TransferDetails",
    "TravelProduct",
    "User",
    "UserIdentity",
    "UserPlatformRole",
    "UserSession",
]
