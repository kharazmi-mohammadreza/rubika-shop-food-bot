"""User-facing order handler: view order history, order details, payment."""
from __future__ import annotations

import logging

from app.platform.base import Message, BotPlatform, InlineKeyboardMarkup, KeyboardRow, KeyboardButton
from app.services.orders import OrderService, OrderStatus
from app.services.payment import PaymentService
from app.utils.helpers import format_currency, format_number

logger = logging.getLogger(__name__)


class OrderHandlers:
    def __init__(
        self,
        platform: BotPlatform,
        orders: OrderService,
        payment: PaymentService | None = None,
    ):
        self.platform = platform
        self.orders = orders
        self.payment = payment

    async def handle_my_orders(self, msg: Message) -> None:
        """Shows user's recent orders."""
        user_orders = await self.orders.get_user_orders(msg.chat.id, limit=10)

        if not user_orders:
            await self.platform.send_message(
                msg.chat.id,
                "📋 شما هنوز سفارشی ثبت نکرده‌اید.\n\n🏪 برای خرید به منو مراجعه کنید.",
            )
            return

        lines = ["📋 **سفارش‌های من**\n"]
        rows = []
        for order in user_orders:
            status_icon = {
                OrderStatus.PENDING: "⏳",
                OrderStatus.PAID: "✅",
                OrderStatus.PREPARING: "🔄",
                OrderStatus.DELIVERED: "📦",
                OrderStatus.CANCELLED: "❌",
                OrderStatus.REFUNDED: "↩️",
            }.get(order.status, "📋")

            lines.append(
                f"{status_icon} `{order.order_number}` — {order.status} — {format_currency(order.total, 'ریال')}"
            )
            rows.append([
                KeyboardButton(text=f"📋 جزئیات {order.order_number}", callback_data=f"order:view:{order.id}"),
            ])

        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id,
            "\n".join(lines),
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_order_detail(self, msg: Message, order_id: int) -> None:
        """Shows a single order's details."""
        order = await self.orders.get_order_by_id(order_id)
        if not order:
            await self.platform.send_message(msg.chat.id, "❌ سفارش یافت نشد.")
            return

        if order.user_id != msg.chat.id:
            await self.platform.send_message(msg.chat.id, "❌ این سفارش متعلق به شما نیست.")
            return

        items = await self.orders.get_order_items(order.id)
        lines = [
            f"📋 **سفارش {order.order_number}**",
            f"وضعیت: {order.status}",
            f"مبلغ کل: {format_currency(order.total, 'ریال')}",
            f"تاریخ: {order.created_at}",
            "",
            f"مشتری: {order.customer_name}",
            f"تلفن: {order.customer_phone}",
        ]
        if order.customer_address:
            lines.append(f"آدرس: {order.customer_address}")
        if order.customer_city:
            lines.append(f"شهر: {order.customer_city}")
        if order.notes:
            lines.append(f"یادداشت: {order.notes}")

        lines.append("\n**اقلام سفارش:**")
        for item in items:
            lines.append(
                f"{item.quantity} × {item.product_name} — {format_currency(item.subtotal, 'ریال')}"
            )

        rows = []
        if self.payment and order.status == OrderStatus.PENDING:
            rows.append([KeyboardButton(text="💳 پرداخت آنلاین", callback_data=f"pay:{order.id}")])
        rows.append([KeyboardButton(text="⬅️ سفارش‌های من", callback_data="orders:my")])

        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id,
            "\n".join(lines),
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_pay_order(self, msg: Message, order_id: int) -> None:
        """Initiates Zarinpal payment for an order."""
        if not self.payment:
            await self.platform.send_message(
                msg.chat.id,
                "❌ درگاه پرداخت پیکربندی نشده است. لطفاً با پشتیبانی تماس بگیرید.",
            )
            return

        order = await self.orders.get_order_by_id(order_id)
        if not order:
            await self.platform.send_message(msg.chat.id, "❌ سفارش یافت نشد.")
            return

        if order.user_id != msg.chat.id:
            await self.platform.send_message(msg.chat.id, "❌ این سفارش متعلق به شما نیست.")
            return

        if order.status != OrderStatus.PENDING:
            await self.platform.send_message(
                msg.chat.id,
                f"❌ سفارش شما در وضعیت «{order.status}» است و قابل پرداخت نیست.",
            )
            return

        result = await self.payment.initiate_payment_for_order(order_id)
        if not result.ok:
            await self.platform.send_message(msg.chat.id, f"❌ خطا: {result.error}")
            return

        start_url = result.data
        keyboard = InlineKeyboardMarkup(rows=[
            [KeyboardButton(text="🔗 پرداخت در زرین‌پال", url=start_url)],
        ])
        await self.platform.send_message(
            msg.chat.id,
            f"💳 **پرداخت سفارش {order.order_number}**\n"
            f"مبلغ: {format_currency(order.total, 'ریال')}\n\n"
            f"برای پرداخت روی دکمه زیر کلیک کنید:",
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_cancel_order(self, msg: Message, order_id: int) -> None:
        """Cancels a pending order."""
        order = await self.orders.get_order_by_id(order_id)
        if not order:
            await self.platform.send_message(msg.chat.id, "❌ سفارش یافت نشد.")
            return

        if order.user_id != msg.chat.id:
            await self.platform.send_message(msg.chat.id, "❌ این سفارش متعلق به شما نیست.")
            return

        result = await self.orders.transition_status(order_id, OrderStatus.CANCELLED)
        if result.ok:
            await self.platform.send_message(
                msg.chat.id,
                f"✅ سفارش {order.order_number} لغو شد.",
            )
        else:
            await self.platform.send_message(msg.chat.id, f"❌ {result.error}")