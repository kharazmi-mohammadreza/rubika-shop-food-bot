"""Abstract Bot Platform interface for platform-agnostic bot logic."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class User:
    """Platform-agnostic user representation."""
    id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None


@dataclass
class Chat:
    """Platform-agnostic chat representation."""
    id: int
    type: str = "private"
    title: Optional[str] = None


@dataclass
class Message:
    """Platform-agnostic message representation."""
    message_id: str
    chat: Chat
    from_user: User
    text: Optional[str] = None
    date: int = 0


@dataclass
class CallbackQuery:
    """Platform-agnostic callback query representation."""
    id: str
    from_user: User
    data: str
    message: Optional[Message] = None


@dataclass
class KeyboardButton:
    """Platform-agnostic keyboard button."""
    text: str
    callback_data: Optional[str] = None
    url: Optional[str] = None


@dataclass
class KeyboardRow:
    """Platform-agnostic keyboard row."""
    buttons: list[KeyboardButton]


@dataclass
class InlineKeyboardMarkup:
    """Platform-agnostic inline keyboard."""
    rows: list[KeyboardRow]


@dataclass
class ReplyKeyboardMarkup:
    """Platform-agnostic reply keyboard."""
    rows: list[KeyboardRow]
    resize_keyboard: bool = True
    one_time_keyboard: bool = False


class BotPlatform(ABC):
    """Abstract base class for platform adapters."""

    @abstractmethod
    async def start(self) -> None:
        """Start the bot client and begin listening for updates."""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """Stop the bot client gracefully."""
        ...

    @abstractmethod
    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
        parse_mode: Optional[str] = None,
        disable_notification: bool = False,
    ) -> Any:
        """Send a text message. Returns platform-specific message object."""
        ...

    @abstractmethod
    async def edit_message(
        self,
        chat_id: int,
        message_id: str,
        text: str,
        reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
        parse_mode: Optional[str] = None,
    ) -> Any:
        """Edit an existing message."""
        ...

    @abstractmethod
    async def answer_callback(
        self,
        callback_query_id: str,
        text: Optional[str] = None,
        show_alert: bool = False,
    ) -> None:
        """Answer a callback query (inline button press)."""
        ...

    @abstractmethod
    def on_message(self, handler: Callable[[Message], Any]) -> None:
        """Register a handler for incoming messages."""
        ...

    @abstractmethod
    def on_callback(self, handler: Callable[[CallbackQuery], Any]) -> None:
        """Register a handler for callback queries."""
        ...

    @abstractmethod
    def get_me(self) -> User:
        """Get bot's own user info."""
        ...

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Whether the bot is currently running."""
        ...