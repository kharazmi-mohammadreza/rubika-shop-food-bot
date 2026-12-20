"""
base.py — Base SQLAlchemy-like models using dataclasses.
Provides common model structure for all bots.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Any
from abc import ABC


@dataclass
class BaseModel(ABC):
    """Base model with common fields."""
    id: Optional[int] = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            k: v.isoformat() if isinstance(v, datetime) else v
            for k, v in self.__dict__.items()
        }

    @classmethod
    def from_row(cls, row) -> "BaseModel":
        """Create instance from database row."""
        data = dict(row) if row else {}
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class User(BaseModel):
    """User model."""
    user_id: int = 0
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    is_admin: bool = False
    is_banned: bool = False
    language_code: str = "fa"

    @property
    def full_name(self) -> str:
        parts = [self.first_name or "", self.last_name or ""]
        return " ".join(p for p in parts if p).strip() or f"User {self.user_id}"


@dataclass
class AdminLog(BaseModel):
    """Admin action log model."""
    admin_id: int = 0
    action: str = ""
    target_user_id: Optional[int] = None
    details: Optional[str] = None


@dataclass
class BotSetting(BaseModel):
    """Bot setting model."""
    key: str = ""
    value: str = ""


# Abstract base service
from abc import abstractmethod


class BaseService(ABC):
    """Base service class with common CRUD operations."""

    def __init__(self):
        self.db = None  # Will be set by get_db()

    async def _get_db(self):
        """Lazy load database manager."""
        if self.db is None:
            from app.db.session import get_db
            self.db = get_db()
        return self.db

    @abstractmethod
    async def create(self, **kwargs) -> BaseModel:
        """Create new record."""
        pass

    @abstractmethod
    async def get(self, id: int) -> Optional[BaseModel]:
        """Get record by ID."""
        pass

    @abstractmethod
    async def update(self, id: int, **kwargs) -> Optional[BaseModel]:
        """Update record."""
        pass

    @abstractmethod
    async def delete(self, id: int) -> bool:
        """Delete record."""
        pass

    @abstractmethod
    async def list(self, limit: int = 100, offset: int = 0) -> list[BaseModel]:
        """List records with pagination."""
        pass