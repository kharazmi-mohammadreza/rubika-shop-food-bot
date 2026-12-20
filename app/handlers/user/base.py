"""
base.py — Base user handlers for domain-specific bots.
Extends with catalog, cart, orders, etc. in specialized bots.
"""
from typing import Optional
from app.config import settings
from app.services.base_service import BaseService, ServiceResult
from app.utils.helpers import build_keyboard, keyboard_button, row
from app.utils.security import sanitize_input


class UserHandlers:
    """Base user handlers - extend in specialized bots."""

    def __init__(self, bot, service: BaseService):
        self.bot = bot
        self.service = service

    async def handle_catalog(self, user_id: int, page: int = 1):
        """Handle catalog browsing - to be implemented by subclass."""
        text = "📦 کاتالوگ محصولات\n\nاین بخش در ربات‌های تخصصی پیاده‌سازی می‌شود."
        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])
        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_cart(self, user_id: int):
        """Handle cart view - to be implemented by subclass."""
        text = "🛒 سبد خرید\n\nاین بخش در ربات‌های تخصصی پیاده‌سازی می‌شود."
        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])
        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_orders(self, user_id: int, page: int = 1):
        """Handle order history - to be implemented by subclass."""
        text = "📋 سفارش‌های من\n\nاین بخش در ربات‌های تخصصی پیاده‌سازی می‌شود."
        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])
        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_support(self, user_id: int):
        """Handle support/contact."""
        text = (
            "📞 پشتیبانی\n\n"
            "برای ارتباط با پشتیبانی:\n"
            "• ایمیل: support@example.com\n"
            "• تلگرام: @support\n\n"
            "سعی می‌کنیم در کمتر از ۲۴ ساعت پاسخ دهیم."
        )
        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])
        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_callback(self, user_id: int, callback_data: str):
        """Handle user callback queries."""
        if callback_data == "catalog":
            await self.handle_catalog(user_id)
        elif callback_data == "cart":
            await self.handle_cart(user_id)
        elif callback_data == "orders":
            await self.handle_orders(user_id)
        elif callback_data == "support":
            await self.handle_support(user_id)
        else:
            await self.bot.send_message(user_id, "❓ دستور ناشناس")


def register_user_handlers(bot, service: BaseService):
    """Register user handlers with bot."""
    handlers = UserHandlers(bot, service)

    bot.user_handlers = {
        "catalog": handlers.handle_catalog,
        "cart": handlers.handle_cart,
        "orders": handlers.handle_orders,
        "support": handlers.handle_support,
        "callback": handlers.handle_callback,
    }

    return handlers