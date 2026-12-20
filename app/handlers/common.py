"""
common.py — Common handlers for all bots (start, help, etc.)
"""
from typing import Optional
from app.config import settings
from app.utils.helpers import build_keyboard, keyboard_button, row
from app.utils.security import sanitize_input
from app.middlewares.auth import admin_auth
from app.services.base_service import BaseService


class CommonHandlers:
    """Common bot handlers shared across all domains."""

    def __init__(self, bot, db_service: BaseService):
        self.bot = bot
        self.service = db_service

    async def handle_start(self, user_id: int, username: str = None, first_name: str = None, last_name: str = None):
        """Handle /start command."""
        # Get or create user
        user = await self.service.get_or_create_user(
            user_id=user_id,
            username=username,
            first_name=first_name,
            last_name=last_name
        )

        is_admin = admin_auth.is_admin(user_id)

        # Build welcome message
        name = first_name or username or f"User {user_id}"
        welcome_text = (
            f"👋 سلام {name}!\n\n"
            f"به ربات خوش آمدید.\n"
            f"شناسه کاربری: {user_id}\n"
        )

        if is_admin:
            welcome_text += "\n🔐 شما دسترسی ادمین دارید."

        # Main menu keyboard
        keyboard = build_keyboard([
            row(
                keyboard_button("📋 منوی اصلی", callback_data="main_menu"),
                keyboard_button("ℹ️ راهنما", callback_data="help"),
            ),
            row(
                keyboard_button("👤 پروفایل", callback_data="profile"),
            ),
        ])

        await self.bot.send_message(user_id, welcome_text, keyboard=keyboard)

    async def handle_help(self, user_id: int):
        """Handle /help command."""
        help_text = (
            "📖 راهنمای ربات:\n\n"
            "🔹 /start - شروع و منوی اصلی\n"
            "🔹 /help - این راهنما\n"
            "🔹 /profile - مشاهده پروفایل\n"
            "🔹 /settings - تنظیمات\n"
        )

        if admin_auth.is_admin(user_id):
            help_text += (
                "\n🔐 دستورات ادمین:\n"
                "🔹 /admin - پنل مدیریت\n"
                "🔹 /stats - آمار ربات\n"
                "🔹 /users - مدیریت کاربران\n"
            )

        await self.bot.send_message(user_id, help_text)

    async def handle_profile(self, user_id: int):
        """Handle /profile command."""
        user = await self.service.get_or_create_user(user_id)
        is_admin = admin_auth.is_admin(user_id)

        profile_text = (
            "👤 پروفایل شما:\n\n"
            f"🆔 شناسه: {user.get('user_id', user_id)}\n"
            f"👤 نام: {user.get('first_name', '')} {user.get('last_name', '')}\n"
            f"📛 نام کاربری: @{user.get('username', 'تعیین نشده')}\n"
            f"🔐 سطح دسترسی: {'ادمین' if is_admin else 'کاربر'}\n"
            f"📅 ثبت نام: {user.get('created_at', 'نامشخص')}\n"
        )

        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])

        await self.bot.send_message(user_id, profile_text, keyboard=keyboard)

    async def handle_settings(self, user_id: int):
        """Handle /settings command."""
        settings_text = (
            "⚙️ تنظیمات:\n\n"
            "این بخش در حال توسعه است.\n"
            "به زودی قابلیت‌های بیشتر اضافه خواهد شد."
        )

        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])

        await self.bot.send_message(user_id, settings_text, keyboard=keyboard)

    async def handle_callback(self, user_id: int, callback_data: str):
        """Handle callback queries."""
        if callback_data == "main_menu":
            await self.handle_start(user_id)
        elif callback_data == "help":
            await self.handle_help(user_id)
        elif callback_data == "profile":
            await self.handle_profile(user_id)
        else:
            await self.bot.send_message(user_id, "❓ دستور ناشناس")


def register_common_handlers(bot, db_service: BaseService):
    """Register common handlers with bot."""
    handlers = CommonHandlers(bot, db_service)

    # Register command handlers (platform-specific implementation needed)
    # This is a template - actual registration depends on the bot framework
    bot.handlers = {
        "start": handlers.handle_start,
        "help": handlers.handle_help,
        "profile": handlers.handle_profile,
        "settings": handlers.handle_settings,
        "callback": handlers.handle_callback,
    }

    return handlers