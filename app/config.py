"""Shop bot configuration extending base settings."""
from __future__ import annotations

from pathlib import Path
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).parent.parent.parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # === Required (no defaults) ===
    RUBIKA_TOKEN: str = Field(..., description="Bot token from Rubika @BotFather")
    ADMIN_IDS: List[int] = Field(..., description="Comma-separated admin user IDs")

    # === Database ===
    DB_PATH: str = Field("data/shop.db", description="SQLite database file path")

    # === Rate limiting (base compatibility) ===
    RATE_LIMIT_PER_MINUTE: int = Field(30, ge=1, le=300)
    FLOOD_LIMIT_PER_SECOND: int = Field(5, ge=1, le=50)

    # === Logging ===
    LOG_LEVEL: str = Field("INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")

    # === Webhook (optional) ===
    USE_WEBHOOK: bool = Field(False, description="Use webhook mode instead of polling")
    WEBHOOK_URL: str | None = Field(None, description="Public HTTPS URL for webhook mode")
    WEBHOOK_SECRET: str | None = Field(None, description="Secret for webhook verification")
    WEBHOOK_PORT: int = Field(8000, ge=1, le=65535)

    # === File upload ===
    MAX_FILE_SIZE_MB: int = Field(10, ge=1, le=100)

    # === Shop settings ===
    SHOP_NAME: str = Field("فروشگاه روبیکا", description="Display name for the shop")
    CURRENCY: str = Field("ریال", description="Currency display unit")
    CURRENCY_CODE: str = Field("IRR", pattern="^(IRR|IRT)$", description="ISO currency code for payments (IRR=Rial, IRT=Toman)")

    # === Zarinpal payment ===
    ZARINPAL_MERCHANT_ID: str | None = Field(None, description="36-char merchant ID from Zarinpal")
    ZARINPAL_SANDBOX: bool = Field(True, description="Use Zarinpal sandbox for testing")
    ZARINPAL_CALLBACK_PATH: str = Field("/payment/callback", description="Callback URL path for payment verification")
    ZARINPAL_MIN_AMOUNT: int = Field(10000, description="Minimum payment amount in Rial")

    # === Callbacks ===
    CALLBACK_BASE_URL: str | None = Field(None, description="Public base URL for payment callbacks (e.g. https://example.com)")

    # === Inventory ===
    INVENTORY_RESERVATION_MINUTES: int = Field(15, ge=1, le=120, description="Minutes to reserve stock during checkout")

    # === Optional monitoring ===
    SENTRY_DSN: str | None = Field(None, description="Sentry DSN for error tracking")

    # === Backup ===
    BACKUP_CRON: str = Field("0 3 * * *", description="Cron expression for daily DB backup (UTC)")

    def is_admin(self, user_id: int) -> bool:
        """Check if user is admin."""
        return user_id in self.ADMIN_IDS


# Global settings instance
settings = Settings()


# Convenience properties (module-level for easy import)
def get_zarinpal_callback_url() -> str | None:
    if settings.CALLBACK_BASE_URL and settings.ZARINPAL_CALLBACK_PATH:
        return f"{settings.CALLBACK_BASE_URL.rstrip('/')}{settings.ZARINPAL_CALLBACK_PATH}"
    return None


def get_zarinpal_base_url() -> str:
    return "https://sandbox.zarinpal.com/pg/v4" if settings.ZARINPAL_SANDBOX else "https://payment.zarinpal.com/pg/v4"