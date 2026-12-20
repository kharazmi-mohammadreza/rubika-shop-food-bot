"""
builders.py — Keyboard builder utilities.
"""
from typing import List, Dict, Any
from app.utils.helpers import build_keyboard, keyboard_button, row


def build_main_menu() -> Dict[str, Any]:
    """Build main menu keyboard."""
    return build_keyboard([
        row(
            keyboard_button("📋 منو", callback_data="main_menu"),
            keyboard_button("📖 راهنما", callback_data="help"),
        ),
        row(
            keyboard_button("👤 پروفایل", callback_data="profile"),
            keyboard_button("⚙️ تنظیمات", callback_data="settings"),
        ),
        row(
            keyboard_button("📞 پشتیبانی", callback_data="support"),
        ),
    ])


def build_user_menu() -> Dict[str, Any]:
    """Build user-specific menu."""
    return build_keyboard([
        row(
            keyboard_button("📦 کاتالوگ", callback_data="catalog"),
            keyboard_button("🛒 سبد", callback_data="cart"),
        ),
        row(
            keyboard_button("📋 سفارش‌ها", callback_data="orders"),
            keyboard_button("📞 پشتیبانی", callback_data="support"),
        ),
    ])


def build_admin_menu() -> Dict[str, Any]:
    """Build admin menu."""
    return build_keyboard([
        row(
            keyboard_button("📊 آمار", callback_data="admin:stats"),
            keyboard_button("👥 کاربران", callback_data="admin:users"),
        ),
        row(
            keyboard_button("📝 لاگ‌ها", callback_data="admin:logs"),
            keyboard_button("⚙️ تنظیمات", callback_data="admin:settings"),
        ),
        row(
            keyboard_button("🔙 بازگشت", callback_data="main_menu"),
        ),
    ])


def build_confirmation(message_id: int = None, callback_prefix: str = "confirm") -> Dict[str, Any]:
    """Build confirmation keyboard."""
    buttons = [
        keyboard_button("✅ بله", callback_data=f"{callback_prefix}:yes"),
        keyboard_button("❌ خیر", callback_data=f"{callback_prefix}:no"),
    ]
    return build_keyboard([
        row(*buttons),
    ])


def build_pagination(page: int, total_pages: int, callback_prefix: str = "page") -> Dict[str, Any]:
    """Build pagination keyboard."""
    buttons = []

    if page > 1:
        buttons.append(keyboard_button("⬅️ قبلی", callback_data=f"{callback_prefix}:{page - 1}"))

    if page < total_pages:
        buttons.append(keyboard_button("بعدی ➡️", callback_data=f"{callback_prefix}:{page + 1}"))

    keyboard = build_keyboard([
        row(*buttons) if buttons else row(),
    ])

    # Add page indicator
    keyboard["page_info"] = f"صفحه {page} از {total_pages}"

    return keyboard