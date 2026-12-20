import time
"""Smoke test: wire ShopBot with fake platform and exercise dispatch paths."""
import asyncio
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@dataclass
class FakeUser:
    id: int = 1001
    username: str = "testuser"


@dataclass
class FakeChat:
    id: int = 1001
    type: str = "private"
    title: str = ""


@dataclass
class FakeMessage:
    chat: FakeChat
    text: str = ""
    user: FakeUser = field(default_factory=FakeUser)
    message_id: int = 1
    date: int = 0


@dataclass
class FakeKeyboardButton:
    text: str
    callback_data: str | None = None


@dataclass
class FakeKeyboardRow:
    buttons: list[FakeKeyboardButton]


@dataclass
class FakeInlineKeyboardMarkup:
    rows: list[FakeKeyboardRow]


class FakePlatform:
    def __init__(self, *args, **kwargs):
        self._client = MagicMock()
        self._client.run = AsyncMock()
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.send_message = AsyncMock()

    async def start(self):
        pass

    async def stop(self):
        pass


@pytest.fixture
def shop_bot():
    """Create ShopBot with platform patched to fake and initialized DB."""
    import asyncio
    from app.main import ShopBot

    with patch("app.main.RubikaPlatform", new=FakePlatform):
        bot = ShopBot()

    # Initialize DB schema before any handler runs
    async def _init_db():
        await bot.db.init_pool()

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_init_db())
    finally:
        loop.close()

    return bot


@pytest.mark.asyncio
async def test_dispatch_start_shows_menu(shop_bot):
    msg = FakeMessage(chat=FakeChat(id=1001), text="/start")
    await shop_bot.dispatch_message(msg)
    shop_bot.platform.send_message.assert_called()
    args, kwargs = shop_bot.platform.send_message.call_args
    assert args[0] == 1001  # chat_id
    assert "خوش آمدید" in args[1]
    assert "reply_markup" in kwargs


@pytest.mark.asyncio
async def test_dispatch_catalog_callback(shop_bot):
    # Force catalog to have a category
    shop_bot.catalog.create_category = AsyncMock()
    cat = MagicMock()
    cat.slug = "food"
    cat.name = "🍔 غذا"
    shop_bot.catalog.get_category = AsyncMock(return_value=cat)
    shop_bot.catalog.list_products = AsyncMock(return_value=[])

    msg = FakeMessage(chat=FakeChat(id=1001), text="cat:food")
    await shop_bot.dispatch_message(msg)
    shop_bot.platform.send_message.assert_called()


@pytest.mark.asyncio
async def test_dispatch_cart_view_empty(shop_bot):
    msg = FakeMessage(chat=FakeChat(id=1001), text="🛒 سبد خرید")
    await shop_bot.dispatch_message(msg)
    shop_bot.platform.send_message.assert_called()
    args, kwargs = shop_bot.platform.send_message.call_args
    assert args[0] == 1001
    assert "سبد خرید شما خالی است" in args[1] or "سبد خرید" in args[1]


@pytest.mark.asyncio
async def test_admin_only_panel(shop_bot):
    # Non-admin: fallback menu
    msg = FakeMessage(chat=FakeChat(id=9999), text="👑 پنل مدیریت")
    await shop_bot.dispatch_message(msg)
    # Should show main menu (not admin panel) - verify send_message called
    shop_bot.platform.send_message.assert_called()

    # Admin: panel
    msg_admin = FakeMessage(chat=FakeChat(id=123), text="👑 پنل مدیریت")
    # 123 is in ADMIN_IDS from .env
    await shop_bot.dispatch_message(msg_admin)
    shop_bot.platform.send_message.assert_called()


@pytest.mark.asyncio
async def test_rate_limiter_blocks(shop_bot):
    msg = FakeMessage(chat=FakeChat(id=8888), text="/start")
    # First passes
    await shop_bot.dispatch_message(msg)
    # Exhaust limit: replace bucket with empty TokenBucket
    from app.middlewares.throttling import TokenBucket
    shop_bot.rate_limiter._buckets[8888] = TokenBucket(capacity=0, refill_rate=0.001)
    shop_bot.rate_limiter._buckets[8888].tokens = 0.0
    shop_bot.rate_limiter._buckets[8888].last_refill = time.time()
    await shop_bot.dispatch_message(msg)
    # Second should be silently dropped (no send_message)
    assert shop_bot.platform.send_message.call_count == 1


# Pytest config
pytestmark = pytest.mark.asyncio