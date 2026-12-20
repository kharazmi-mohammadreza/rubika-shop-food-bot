"""
auth.py — Authentication and authorization middlewares.
Handles admin verification, user roles, and access control.
"""
from typing import List, Set, Optional, Callable, Awaitable
from functools import wraps
import logging

from app.config import settings

logger = logging.getLogger(__name__)


class AdminAuth:
    """Admin authorization checker."""

    def __init__(self, admin_ids: List[int] = None):
        self._admin_ids: Set[int] = set(admin_ids or settings.ADMIN_IDS)

    def is_admin(self, user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in self._admin_ids

    def add_admin(self, user_id: int) -> bool:
        """Add admin (runtime)."""
        if user_id not in self._admin_ids:
            self._admin_ids.add(user_id)
            return True
        return False

    def remove_admin(self, user_id: int) -> bool:
        """Remove admin (runtime)."""
        if user_id in self._admin_ids:
            self._admin_ids.discard(user_id)
            return True
        return False

    def get_admins(self) -> List[int]:
        """Get list of admin IDs."""
        return list(self._admin_ids)

    def require_admin(self, user_id: int) -> bool:
        """Require admin access, raise if not admin."""
        if not self.is_admin(user_id):
            raise PermissionError("Admin access required")
        return True


class RoleBasedAuth:
    """Role-based access control."""

    ROLES = {
        "owner": 100,
        "admin": 80,
        "moderator": 60,
        "manager": 40,
        "user": 10,
        "banned": 0,
    }

    def __init__(self):
        self._user_roles: dict[int, str] = {}

    def set_role(self, user_id: int, role: str) -> bool:
        """Set user role."""
        if role in self.ROLES:
            self._user_roles[user_id] = role
            return True
        return False

    def get_role(self, user_id: int) -> str:
        """Get user role."""
        return self._user_roles.get(user_id, "user")

    def get_role_level(self, user_id: int) -> int:
        """Get numeric role level."""
        role = self.get_role(user_id)
        return self.ROLES.get(role, 10)

    def has_permission(self, user_id: int, required_role: str) -> bool:
        """Check if user has required role or higher."""
        user_level = self.get_role_level(user_id)
        required_level = self.ROLES.get(required_role, 10)
        return user_level >= required_level

    def require_permission(self, user_id: int, required_role: str) -> bool:
        """Require permission, raise if not allowed."""
        if not self.has_permission(user_id, required_role):
            raise PermissionError(f"Role '{required_role}' or higher required")
        return True


class AccessControl:
    """Feature-level access control."""

    def __init__(self):
        self._feature_flags: dict[str, bool] = {
            "registration": True,
            "orders": True,
            "payments": True,
            "chat": True,
            "file_upload": True,
        }
        self._user_restrictions: dict[int, Set[str]] = {}

    def is_feature_enabled(self, feature: str) -> bool:
        """Check if feature is globally enabled."""
        return self._feature_flags.get(feature, True)

    def enable_feature(self, feature: str) -> bool:
        """Enable feature globally."""
        if feature in self._feature_flags:
            self._feature_flags[feature] = True
            return True
        return False

    def disable_feature(self, feature: str) -> bool:
        """Disable feature globally."""
        if feature in self._feature_flags:
            self._feature_flags[feature] = False
            return True
        return False

    def restrict_user(self, user_id: int, feature: str) -> bool:
        """Restrict specific feature for user."""
        if user_id not in self._user_restrictions:
            self._user_restrictions[user_id] = set()
        self._user_restrictions[user_id].add(feature)
        return True

    def allow_user(self, user_id: int, feature: str) -> bool:
        """Allow specific feature for user."""
        if user_id in self._user_restrictions:
            self._user_restrictions[user_id].discard(feature)
            return True
        return True

    def can_access(self, user_id: int, feature: str) -> bool:
        """Check if user can access feature."""
        if not self.is_feature_enabled(feature):
            return False
        if user_id in self._user_restrictions:
            return feature not in self._user_restrictions[user_id]
        return True


# Global instances
admin_auth = AdminAuth()
role_auth = RoleBasedAuth()
access_control = AccessControl()


# Decorators for handler functions
def require_admin(func: Callable[..., Awaitable]) -> Callable[..., Awaitable]:
    """Decorator to require admin access."""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        # Extract user_id from args/kwargs (depends on bot framework)
        user_id = kwargs.get("user_id") or (args[0] if args else None)
        if user_id is None:
            raise ValueError("user_id not found in handler arguments")

        if not admin_auth.is_admin(user_id):
            raise PermissionError("Admin access required")

        return await func(*args, **kwargs)
    return wrapper


def require_permission(role: str):
    """Decorator to require specific role."""
    def decorator(func: Callable[..., Awaitable]) -> Callable[..., Awaitable]:
        @wraps(func)
        async def wrapper(*args, **kwargs):
            user_id = kwargs.get("user_id") or (args[0] if args else None)
            if user_id is None:
                raise ValueError("user_id not found in handler arguments")

            if not role_auth.has_permission(user_id, role):
                raise PermissionError(f"Role '{role}' or higher required")

            return await func(*args, **kwargs)
        return wrapper
    return decorator


def require_feature(feature: str):
    """Decorator to require feature flag."""
    def decorator(func: Callable[..., Awaitable]) -> Callable[..., Awaitable]:
        @wraps(func)
        async def wrapper(*args, **kwargs):
            user_id = kwargs.get("user_id") or (args[0] if args else None)
            if user_id is None:
                raise ValueError("user_id not found in handler arguments")

            if not access_control.can_access(user_id, feature):
                raise PermissionError(f"Feature '{feature}' is disabled")

            return await func(*args, **kwargs)
        return wrapper
    return decorator