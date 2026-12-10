"""Import every model so Alembic autogenerate and metadata see all tables."""

from app.modules.agencies.models import Agency, AgencyBranch, AgencyDocument, AgencyUser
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
from app.modules.system.models import AuditLog

__all__ = [
    "Agency",
    "AgencyBranch",
    "AgencyDocument",
    "AgencyUser",
    "AuditLog",
    "LoginEvent",
    "OtpRequest",
    "Permission",
    "Role",
    "RolePermission",
    "User",
    "UserIdentity",
    "UserPlatformRole",
    "UserSession",
]
