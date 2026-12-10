"""Permission catalog and system roles.

The migration that seeds these is a frozen copy; ``tests/test_rbac_catalog.py`` fails if
code and database drift apart, which forces a new migration when the catalog changes.
"""

from __future__ import annotations

from enum import StrEnum


class P(StrEnum):
    # agency scope
    AGENCY_READ = "agency.read"
    AGENCY_UPDATE = "agency.update"
    AGENCY_MEMBERS_READ = "agency.members.read"
    AGENCY_MEMBERS_MANAGE = "agency.members.manage"
    AGENCY_BRANCHES_MANAGE = "agency.branches.manage"
    AGENCY_DOCUMENTS_MANAGE = "agency.documents.manage"
    AGENCY_AUDIT_READ = "agency.audit.read"
    AGENCY_FINANCE_READ = "agency.finance.read"
    AGENCY_FINANCE_MANAGE = "agency.finance.manage"
    AGENCY_BOOKINGS_MANAGE = "agency.bookings.manage"
    AGENCY_CRM_MANAGE = "agency.crm.manage"
    AGENCY_MARKETPLACE_READ = "agency.marketplace.read"
    AGENCY_PARTNERSHIPS_MANAGE = "agency.partnerships.manage"
    AGENCY_RFQ_MANAGE = "agency.rfq.manage"
    AGENCY_SUBSCRIPTION_MANAGE = "agency.subscription.manage"
    AGENCY_SUPPORT_MANAGE = "agency.support.manage"
    # supplier scope
    SUPPLIER_READ = "supplier.read"
    SUPPLIER_UPDATE = "supplier.update"
    SUPPLIER_MEMBERS_MANAGE = "supplier.members.manage"
    SUPPLIER_PRODUCTS_MANAGE = "supplier.products.manage"
    SUPPLIER_INVENTORY_MANAGE = "supplier.inventory.manage"
    SUPPLIER_PRICING_MANAGE = "supplier.pricing.manage"
    SUPPLIER_CONNECTIONS_MANAGE = "supplier.connections.manage"
    SUPPLIER_DOCUMENTS_MANAGE = "supplier.documents.manage"
    SUPPLIER_PARTNERSHIPS_MANAGE = "supplier.partnerships.manage"
    SUPPLIER_OFFERS_MANAGE = "supplier.offers.manage"
    SUPPLIER_BOOKINGS_MANAGE = "supplier.bookings.manage"
    SUPPLIER_FINANCE_READ = "supplier.finance.read"
    SUPPLIER_SUBSCRIPTION_MANAGE = "supplier.subscription.manage"
    SUPPLIER_SUPPORT_MANAGE = "supplier.support.manage"
    # platform scope
    ADMIN_USERS_READ = "admin.users.read"
    ADMIN_USERS_MANAGE = "admin.users.manage"
    ADMIN_AGENCIES_READ = "admin.agencies.read"
    ADMIN_AGENCIES_VERIFY = "admin.agencies.verify"
    ADMIN_AUDIT_READ = "admin.audit.read"
    ADMIN_ROLES_MANAGE = "admin.roles.manage"
    ADMIN_FINANCE_MANAGE = "admin.finance.manage"
    ADMIN_SUPPLIERS_READ = "admin.suppliers.read"
    ADMIN_SUPPLIERS_VERIFY = "admin.suppliers.verify"
    ADMIN_CATALOG_MODERATE = "admin.catalog.moderate"
    ADMIN_CONTRACTS_MANAGE = "admin.contracts.manage"
    ADMIN_INTEGRATIONS_READ = "admin.integrations.read"
    ADMIN_MARKETPLACE_READ = "admin.marketplace.read"
    ADMIN_BOOKINGS_READ = "admin.bookings.read"
    ADMIN_PLANS_MANAGE = "admin.plans.manage"
    ADMIN_SUPPORT_MANAGE = "admin.support.manage"
    ADMIN_DISPUTES_MANAGE = "admin.disputes.manage"


PLATFORM_PERMISSIONS = {p for p in P if p.value.startswith("admin.")}
SUPPLIER_PERMISSIONS = {p for p in P if p.value.startswith("supplier.")}
AGENCY_PERMISSIONS = set(P) - PLATFORM_PERMISSIONS - SUPPLIER_PERMISSIONS


def scope_of(p: P) -> str:
    if p in PLATFORM_PERMISSIONS:
        return "platform"
    return "supplier" if p in SUPPLIER_PERMISSIONS else "agency"


_ALL_AGENCY = sorted(AGENCY_PERMISSIONS)

# role code -> (scope, fa name, en name, permissions)
SYSTEM_ROLES: dict[str, tuple[str, str, str, list[P]]] = {
    "agency_owner": ("agency", "مدیرعامل آژانس", "Agency owner", _ALL_AGENCY),
    "agency_manager": (
        "agency",
        "مدیر",
        "Manager",
        [
            P.AGENCY_READ,
            P.AGENCY_UPDATE,
            P.AGENCY_MEMBERS_READ,
            P.AGENCY_MEMBERS_MANAGE,
            P.AGENCY_BRANCHES_MANAGE,
            P.AGENCY_DOCUMENTS_MANAGE,
            P.AGENCY_BOOKINGS_MANAGE,
            P.AGENCY_CRM_MANAGE,
            P.AGENCY_FINANCE_READ,
            P.AGENCY_FINANCE_MANAGE,
            P.AGENCY_MARKETPLACE_READ,
            P.AGENCY_PARTNERSHIPS_MANAGE,
            P.AGENCY_RFQ_MANAGE,
            P.AGENCY_SUBSCRIPTION_MANAGE,
            P.AGENCY_SUPPORT_MANAGE,
        ],
    ),
    "agency_agent": (
        "agency",
        "کارشناس فروش",
        "Sales agent",
        [
            P.AGENCY_READ,
            P.AGENCY_MEMBERS_READ,
            P.AGENCY_BOOKINGS_MANAGE,
            P.AGENCY_CRM_MANAGE,
            P.AGENCY_MARKETPLACE_READ,
            P.AGENCY_RFQ_MANAGE,
            P.AGENCY_SUPPORT_MANAGE,
        ],
    ),
    "agency_accountant": (
        "agency",
        "حسابدار",
        "Accountant",
        [
            P.AGENCY_READ,
            P.AGENCY_MEMBERS_READ,
            P.AGENCY_FINANCE_READ,
            P.AGENCY_FINANCE_MANAGE,
            P.AGENCY_SUBSCRIPTION_MANAGE,
            P.AGENCY_SUPPORT_MANAGE,
        ],
    ),
    "platform_super_admin": (
        "platform",
        "مدیر ارشد سامانه",
        "Platform super admin",
        sorted(PLATFORM_PERMISSIONS),
    ),
    "platform_operator": (
        "platform",
        "اپراتور سامانه",
        "Platform operator",
        [
            P.ADMIN_USERS_READ,
            P.ADMIN_AGENCIES_READ,
            P.ADMIN_AGENCIES_VERIFY,
            P.ADMIN_AUDIT_READ,
            P.ADMIN_SUPPLIERS_READ,
            P.ADMIN_SUPPLIERS_VERIFY,
            P.ADMIN_CATALOG_MODERATE,
            P.ADMIN_INTEGRATIONS_READ,
            P.ADMIN_MARKETPLACE_READ,
            P.ADMIN_BOOKINGS_READ,
            P.ADMIN_SUPPORT_MANAGE,
        ],
    ),
    "platform_finance": (
        "platform",
        "مالی سامانه",
        "Platform finance",
        [
            P.ADMIN_AGENCIES_READ,
            P.ADMIN_FINANCE_MANAGE,
            P.ADMIN_AUDIT_READ,
            P.ADMIN_SUPPLIERS_READ,
            P.ADMIN_CONTRACTS_MANAGE,
            P.ADMIN_PLANS_MANAGE,
            P.ADMIN_DISPUTES_MANAGE,
            P.ADMIN_BOOKINGS_READ,
        ],
    ),
    "platform_support": (
        "platform",
        "پشتیبانی سامانه",
        "Platform support",
        [
            P.ADMIN_USERS_READ,
            P.ADMIN_AGENCIES_READ,
            P.ADMIN_SUPPLIERS_READ,
            P.ADMIN_MARKETPLACE_READ,
            P.ADMIN_BOOKINGS_READ,
            P.ADMIN_SUPPORT_MANAGE,
        ],
    ),
    "supplier_owner": (
        "supplier",
        "مدیر تامین‌کننده",
        "Supplier owner",
        sorted(SUPPLIER_PERMISSIONS),
    ),
    "supplier_manager": (
        "supplier",
        "مدیر محصولات",
        "Supplier manager",
        [
            P.SUPPLIER_READ,
            P.SUPPLIER_UPDATE,
            P.SUPPLIER_PRODUCTS_MANAGE,
            P.SUPPLIER_INVENTORY_MANAGE,
            P.SUPPLIER_PRICING_MANAGE,
            P.SUPPLIER_DOCUMENTS_MANAGE,
            P.SUPPLIER_PARTNERSHIPS_MANAGE,
            P.SUPPLIER_OFFERS_MANAGE,
            P.SUPPLIER_BOOKINGS_MANAGE,
            P.SUPPLIER_FINANCE_READ,
            P.SUPPLIER_SUBSCRIPTION_MANAGE,
            P.SUPPLIER_SUPPORT_MANAGE,
        ],
    ),
    "supplier_operator": (
        "supplier",
        "کارشناس موجودی",
        "Inventory operator",
        [
            P.SUPPLIER_READ,
            P.SUPPLIER_INVENTORY_MANAGE,
            P.SUPPLIER_BOOKINGS_MANAGE,
            P.SUPPLIER_SUPPORT_MANAGE,
        ],
    ),
}

AGENCY_OWNER_ROLE = "agency_owner"
SUPPLIER_OWNER_ROLE = "supplier_owner"
