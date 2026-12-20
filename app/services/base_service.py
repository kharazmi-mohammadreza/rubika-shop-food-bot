"""
base_service.py — Base service class for business logic.
Provides common patterns for all domain services.
"""
from abc import ABC, abstractmethod
from typing import Optional, List, Any, Dict
from dataclasses import dataclass
import logging

from app.models.base import BaseModel, BaseService as ModelBaseService
from app.db.session import get_db
from app.utils.security import sanitize_input


logger = logging.getLogger(__name__)


class BaseService:
    """Shared helpers for domain services (audit log, user bookkeeping).

    Deliberately NOT abstract: domain services in this project (catalog, cart,
    inventory, orders, payment) expose their own domain-specific API instead of
    a generic CRUD contract, so inheriting abstract create/get/update/delete/list
    would make them uninstantiable.
    """

    def __init__(self, db=None):
        self._db = db

    @property
    def db(self):
        if self._db is None:
            self._db = get_db()
        return self._db

    @db.setter
    def db(self, value):
        self._db = value

    async def log_admin_action(
        self,
        admin_id: int,
        action: str,
        target_user_id: Optional[int] = None,
        details: Optional[str] = None
    ):
        """Log admin action for audit trail."""
        try:
            await self.db.execute(
                """
                INSERT INTO admin_logs (admin_id, action, target_user_id, details)
                VALUES (?, ?, ?, ?)
                """,
                (admin_id, action, target_user_id, details)
            )
        except Exception as e:
            logger.warning(f"Failed to log admin action: {e}")

    async def get_or_create_user(
        self,
        user_id: int,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get existing user or create new one."""
        user = await self.db.fetchone(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,)
        )

        if user:
            return dict(user)

        await self.db.execute(
            """
            INSERT INTO users (user_id, username, first_name, last_name)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, username, first_name, last_name)
        )

        return await self.db.fetchone(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,)
        )

    async def is_user_banned(self, user_id: int) -> bool:
        """Check if user is banned."""
        user = await self.db.fetchone(
            "SELECT is_banned FROM users WHERE user_id = ?",
            (user_id,)
        )
        return bool(user and user["is_banned"])

    async def ban_user(self, user_id: int, admin_id: int, reason: str = "") -> bool:
        """Ban a user."""
        try:
            await self.db.execute(
                "UPDATE users SET is_banned = TRUE WHERE user_id = ?",
                (user_id,)
            )
            await self.log_admin_action(admin_id, "ban_user", user_id, reason)
            return True
        except Exception:
            return False

    async def unban_user(self, user_id: int, admin_id: int) -> bool:
        """Unban a user."""
        try:
            await self.db.execute(
                "UPDATE users SET is_banned = FALSE WHERE user_id = ?",
                (user_id,)
            )
            await self.log_admin_action(admin_id, "unban_user", user_id)
            return True
        except Exception:
            return False


@dataclass
class ServiceResult:
    """Standardized service operation result."""
    success: bool
    data: Any = None
    error: Optional[str] = None
    message: Optional[str] = None

    @classmethod
    def ok(cls, data: Any = None, message: str = None) -> "ServiceResult":
        return cls(success=True, data=data, message=message)

    @classmethod
    def fail(cls, error: str, message: str = None) -> "ServiceResult":
        return cls(success=False, error=error, message=message)


class PaginatedResult:
    """Paginated list result."""

    def __init__(
        self,
        items: List[Any],
        total: int,
        page: int,
        page_size: int
    ):
        self.items = items
        self.total = total
        self.page = page
        self.page_size = page_size
        self.total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0

    @property
    def has_next(self) -> bool:
        return self.page < self.total_pages

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "items": [item.to_dict() if hasattr(item, "to_dict") else item for item in self.items],
            "total": self.total,
            "page": self.page,
            "page_size": self.page_size,
            "total_pages": self.total_pages,
            "has_next": self.has_next,
            "has_prev": self.has_prev,
        }


async def paginate_query(
    service: BaseService,
    query: str,
    count_query: str,
    params: tuple = (),
    count_params: tuple = (),
    page: int = 1,
    page_size: int = 20
) -> PaginatedResult:
    """Execute paginated query."""
    offset = (page - 1) * page_size

    # Get total count
    total_row = await service.db.fetchone(count_query, count_params)
    total = total_row[0] if total_row else 0

    # Get page items
    paginated_query = f"{query} LIMIT ? OFFSET ?"
    rows = await service.db.fetchall(paginated_query, params + (page_size, offset))

    return PaginatedResult(
        items=[dict(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size
    )