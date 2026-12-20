"""Rubika (rubpy) platform adapter.

Maps the abstract BotPlatform interface to rubpy's BotClient API.
All Rubika-specific code lives here so other platform adapters can be swapped in.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from rubpy import BotClient
from rubpy.bot.enums import UpdateTypeEnum
from rubpy.bot.models import (
    Button,
    ButtonTypeEnum,
    ChatKeypadTypeEnum,
    Keypad,
    KeypadRow,
    ParseMode,
)

from app.platform.base import (
    BotPlatform,
    CallbackQuery,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardRow,
    Message,
    ReplyKeyboardMarkup,
    User,
)

logger = logging.getLogger(__name__)


class RubikaPlatform(BotPlatform):
    """Platform adapter for Rubika using rubpy BotClient."""

    def __init__(
        self,
        token: str,
        rate_limit: float = 0.5,
        use_webhook: bool = False,
        webhook_url: str | None = None,
        webhook_secret: str | None = None,
    ):
        self._client = BotClient(
            token=token,
            rate_limit=rate_limit,
            use_webhook=use_webhook,
            timeout=10,
        )
        self._running = False
        self._me: User | None = None
        self._webhook_url = webhook_url
        self._webhook_secret = webhook_secret
        self._message_handlers: list[Any] = []
        self._callback_handlers: list[Any] = []

    # ── BotPlatform abstract methods ─────────────────────────────────────────

    async def start(self) -> None:
        self._running = True
        if self._webhook_url:
            self._client.update_bot_endpoints(
                webhook_url=self._webhook_url,
                webhook_secret=self._webhook_secret,
            )
        logger.info("Rubika bot started (webhook=%s)", self._webhook_url)

    async def stop(self) -> None:
        self._running = False
        logger.info("Rubika bot stopped")

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
        parse_mode: str | None = None,
        disable_notification: bool = False,
    ) -> Any:
        keypad = self._to_rubpy_keypad(reply_markup)
        pm = self._to_rubpy_parse_mode(parse_mode)
        msg = await self._client.send_message(
            chat_id=str(chat_id),
            text=text,
            chat_keypad=keypad,
            chat_keypad_type=ChatKeypadTypeEnum.NEW if keypad else ChatKeypadTypeEnum.NONE,
            disable_notification=disable_notification,
            parse_mode=pm,
        )
        return msg

    async def edit_message(
        self,
        chat_id: int,
        message_id: str,
        text: str,
        reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None,
        parse_mode: str | None = None,
    ) -> Any:
        pm = self._to_rubpy_parse_mode(parse_mode)
        await self._client.edit_message_text(
            chat_id=str(chat_id),
            message_id=str(message_id),
            text=text,
            parse_mode=pm,
        )
        if reply_markup:
            keypad = self._to_rubpy_keypad(reply_markup)
            if keypad:
                await self._client.edit_message_keypad(
                    chat_id=str(chat_id),
                    message_id=str(message_id),
                    inline_keypad=keypad,
                )

    async def answer_callback(
        self,
        callback_query_id: str,
        text: str | None = None,
        show_alert: bool = False,
    ) -> None:
        try:
            await self._client.process_update(Update=callback_query_id)
        except Exception as e:
            logger.debug("answer_callback: %s", e)

    def on_message(self, handler: Any) -> None:
        self._message_handlers.append(handler)
        self._client.add_handler(handler, filter_type=UpdateTypeEnum.NEW_MESSAGE)

    def on_callback(self, handler: Any) -> None:
        self._callback_handlers.append(handler)
        # Callbacks in rubpy come through the same update stream;
        # filter by update type when dispatching.
        self._client.add_handler(handler, filter_type=UpdateTypeEnum.NEW_MESSAGE)

    def get_me(self) -> User:
        if self._me is None:
            # Fallback: use token-based ID lookup after start()
            self._me = User(id=0, username="bot", first_name="Bot")
        return self._me

    @property
    def is_running(self) -> bool:
        return self._running

    # ── Internal helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _to_rubpy_keypad(
        markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None,
    ) -> Keypad | None:
        if markup is None:
            return None
        rows = []
        for row in markup.rows:
            buttons = []
            for btn in row.buttons:
                if btn.url:
                    buttons.append(
                        Button(
                            id=str(abs(hash(btn.url))),
                            type=ButtonTypeEnum.LINK,
                            button_link=type("ButtonLink", (), {"url": btn.url})(),
                        )
                    )
                else:
                    buttons.append(
                        Button(
                            id=str(abs(hash(btn.callback_data or ""))),
                            type=ButtonTypeEnum.SIMPLE,
                            button_text=btn.text,
                        )
                    )
            rows.append(KeypadRow(buttons=buttons))
        return Keypad(rows=rows, resize_keyboard=True, on_time_keyboard=False)

    @staticmethod
    def _to_rubpy_parse_mode(pm: str | None) -> ParseMode | None:
        if pm is None:
            return None
        mapping = {"markdown": ParseMode.MARKDOWN, "html": ParseMode.HTML}
        return mapping.get(pm.lower())