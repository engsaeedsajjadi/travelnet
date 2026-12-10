"""Import every model so Alembic autogenerate and metadata see all tables."""

from app.modules.agencies.models import Agency, AgencyBranch, AgencyDocument, AgencyUser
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
from app.modules.reference.models import City, Province
from app.modules.suppliers.models import (
    ProviderConnection,
    Supplier,
    SupplierCapability,
    SupplierContract,
    SupplierDocument,
    SupplierUser,
)
from app.modules.system.models import AuditLog

__all__ = [
    "Agency",
    "AgencyBranch",
    "AgencyDocument",
    "AgencyUser",
    "AuditLog",
    "BusDetails",
    "City",
    "FlightDetails",
    "HotelDetails",
    "Inventory",
    "InventoryHistory",
    "LoginEvent",
    "OtpRequest",
    "Permission",
    "PricingRule",
    "ProviderConnection",
    "Province",
    "Role",
    "RolePermission",
    "Supplier",
    "SupplierCapability",
    "SupplierContract",
    "SupplierDocument",
    "SupplierUser",
    "TourDetails",
    "TrainDetails",
    "TransferDetails",
    "TravelProduct",
    "User",
    "UserIdentity",
    "UserPlatformRole",
    "UserSession",
]
