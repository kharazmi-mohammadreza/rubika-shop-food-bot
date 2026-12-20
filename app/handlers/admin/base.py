"""
base.py — Base admin handlers for domain-specific bots.
Extends with product management, user management, etc. in specialized bots.
"""
from typing import Optional
from app.config import settings
from app.services.base_service import BaseService, ServiceResult
from app.middlewares.auth import admin_auth
from app.utils.helpers import build_keyboard, keyboard_button, row
from app.utils.security import sanitize_input, redact_sensitive


class AdminHandlers:
    """Base admin handlers - extend in specialized bots."""

    def __init__(self, bot, service: BaseService):
        self.bot = bot
        self.service = service

    def _check_admin(self, user_id: int) -> bool:
        """Verify admin access."""
        return admin_auth.is_admin(user_id)

    async def handle_admin_panel(self, user_id: int):
        """Handle /admin command - main admin dashboard."""
        if not self._check_admin(user_id):
            await self.bot.send_message(user_id, "⛔ دسترسی نداشتید")
            return

        text = (
            "🔐 پنل مدیریت\n\n"
            "انتخاب کنید:\n"
        )

        keyboard = build_keyboard([
            row(
                keyboard_button("📊 آمار", callback_data="admin:stats"),
                keyboard_button("👥 کاربران", callback_data="admin:users"),
            ),
            row(
                keyboard_button("⚙️ تنظیمات", callback_data="admin:settings"),
                keyboard_button("📝 لاگ‌ها", callback_data="admin:logs"),
            ),
            row(keyboard_button("🔙 بازگشت", callback_data="main_menu")),
        ])

        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_stats(self, user_id: int):
        """Show bot statistics."""
        if not self._check_admin(user_id):
            return

        # Fetch stats from database
        user_count = await self.service.db.fetchone(
            "SELECT COUNT(*) as cnt FROM users"
        )
        total_users = user_count["cnt"] if user_count else 0

        banned_count = await self.service.db.fetchone(
            "SELECT COUNT(*) as cnt FROM users WHERE is_banned = TRUE"
        )
        total_banned = banned_count["cnt"] if banned_count else 0

        admin_count = len(admin_auth.get_admins())

        stats_text = (
            "📊 آمار ربات:\n\n"
            f"👥 کاربران: {total_users}\n"
            f"🚫 محروم‌شده: {total_banned}\n"
            f"🔐 ادمین‌ها: {admin_count}\n"
        )

        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="admin:panel")),
        ])

        await self.bot.send_message(user_id, stats_text, keyboard=keyboard)

    async def handle_users(self, user_id: int, page: int = 1):
        """Show user list."""
        if not self._check_admin(user_id):
            return

        page_size = 10
        offset = (page - 1) * page_size

        # Get total
        total_row = await self.service.db.fetchone(
            "SELECT COUNT(*) as cnt FROM users"
        )
        total = total_row["cnt"] if total_row else 0

        # Get users
        users = await self.service.db.fetchall(
            "SELECT user_id, username, first_name, is_admin, is_banned, created_at FROM users LIMIT ? OFFSET ?",
            (page_size, offset)
        )

        lines = ["👥 لیست کاربران:\n"]
        for user in users:
            badge = "🔐" if user["is_admin"] else "👤"
            status = " 🚫" if user["is_banned"] else ""
            name = user["first_name"] or user["username"] or f"User {user['user_id']}"
            lines.append(f"{badge} {name} (ID: {user['user_id']}){status}")

        if not lines:
            lines.append("کاربری یافت نشد.")

        text = "\n".join(lines)

        # Navigation
        total_pages = (total + page_size - 1) // page_size
        nav_buttons = []
        if page > 1:
            nav_buttons.append(keyboard_button("⬅️ قبلی", callback_data=f"admin:users:{page - 1}"))
        if page < total_pages:
            nav_buttons.append(keyboard_button("بعدی ➡️", callback_data=f"admin:users:{page + 1}"))
        nav_buttons.append(keyboard_button("🔙 بازگشت", callback_data="admin:panel"))

        keyboard = build_keyboard([
            row(*nav_buttons[:2]),
            row(*nav_buttons[2:]) if len(nav_buttons) > 2 else row(),
        ])

        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_logs(self, user_id: int, limit: int = 20):
        """Show admin action logs."""
        if not self._check_admin(user_id):
            return

        logs = await self.service.db.fetchall(
            "SELECT action, target_user_id, details, created_at FROM admin_logs ORDER BY created_at DESC LIMIT ?",
            (limit,)
        )

        lines = ["📝 لاگ اقدامات ادمین:\n"]
        for log in logs:
            timestamp = log["created_at"]
            action = log["action"]
            target = f"→ کاربر {log['target_user_id']}" if log["target_user_id"] else ""
            details = f" ({log['details']})" if log["details"] else ""
            lines.append(f"• {timestamp} | {action} {target}{details}")

        if len(lines) == 1:
            lines.append("لاگ‌ای یافت نشد.")

        text = "\n".join(lines)

        keyboard = build_keyboard([
            row(keyboard_button("🔙 بازگشت", callback_data="admin:panel")),
        ])

        await self.bot.send_message(user_id, text, keyboard=keyboard)

    async def handle_callback(self, user_id: int, callback_data: str):
        """Handle admin callback queries."""
        parts = callback_data.split(":")
        if len(parts) < 2:
            return

        action = parts[1]
        arg = parts[2] if len(parts) > 2 else None

        if action == "panel":
            await self.handle_admin_panel(user_id)
        elif action == "stats":
            await self.handle_stats(user_id)
        elif action == "users":
            await self.handle_users(user_id, int(arg) if arg else 1)
        elif action == "logs":
            await self.handle_logs(user_id)
        else:
            await self.bot.send_message(user_id, "❓ دستور ناشناس")


def register_admin_handlers(bot, service: BaseService):
    """Register admin handlers with bot."""
    handlers = AdminHandlers(bot, service)

    bot.admin_handlers = {
        "admin_panel": handlers.handle_admin_panel,
        "stats": handlers.handle_stats,
        "users": handlers.handle_users,
        "logs": handlers.handle_logs,
        "callback": handlers.handle_callback,
    }

    return handlers