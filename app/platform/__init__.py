"""Platform adapters."""
from app.platform.base import (
    BotPlatform,
    CallbackQuery,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardRow,
    Message,
    ReplyKeyboardMarkup,
    User,
    Chat,
)
from app.platform.rubika import RubikaPlatform

__all__ = [
    "BotPlatform",
    "CallbackQuery",
    "InlineKeyboardMarkup",
    "KeyboardButton",
    "KeyboardRow",
    "Message",
    "ReplyKeyboardMarkup",
    "User",
    "Chat",
    "RubikaPlatform",
]
