"""Shop-specific keyboard builders."""
from __future__ import annotations

from app.platform.base import InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, KeyboardRow
from app.keyboards.builders import build_main_menu, build_user_menu, build_admin_menu


def build_shop_main_keyboard():
    """Main reply keyboard for shop users."""
    return ReplyKeyboardMarkup(rows=[
        [KeyboardButton(text="🏪 محصولات")],
        [KeyboardButton(text="🛒 سبد خرید"), KeyboardButton(text="📋 سفارش‌های من")],
        [KeyboardButton(text="👤 پروفایل"), KeyboardButton(text="💬 پشتیبانی")],
    ])


def build_shop_menu():
    """Inline main menu callback keyboard."""
    return InlineKeyboardMarkup(rows=[
        [KeyboardButton(text="🏪 مشاهده محصولات", callback_data="menu:catalog")],
        [KeyboardButton(text="🛒 سبد خرید", callback_data="menu:cart")],
        [KeyboardButton(text="📋 سفارش‌های من", callback_data="menu:orders")],
        [KeyboardButton(text="👤 پروفایل", callback_data="menu:profile")],
        [KeyboardButton(text="💬 پشتیبانی", callback_data="menu:support")],
    ]) if False else build_main_menu()


__all__ = [
    "build_main_menu",
    "build_user_menu",
    "build_admin_menu",
    "build_shop_main_keyboard",
    "build_shop_menu",
]
