"""Admin handlers: product management, order management, stats."""
from __future__ import annotations

import logging
from typing import Optional

from app.platform.base import Message, BotPlatform, InlineKeyboardMarkup, KeyboardRow, KeyboardButton
from app.services.catalog import CatalogService
from app.services.inventory import InventoryService
from app.services.orders import OrderService, OrderStatus
from app.services.base_service import BaseService
from app.utils.helpers import format_currency, format_number

logger = logging.getLogger(__name__)


class AdminHandlers:
    def __init__(
        self,
        platform: BotPlatform,
        catalog: CatalogService,
        inventory: InventoryService,
        orders: OrderService,
        db=None,
    ):
        self.platform = platform
        self.catalog = catalog
        self.inventory = inventory
        self.orders = orders
        self.db = db

    # ── Admin panel ────────────────────────────────────────────────────────────

    async def handle_admin_panel(self, msg: Message) -> None:
        """Shows admin menu."""
        keyboard = InlineKeyboardMarkup(rows=[
            [KeyboardButton(text="📊 آمار", callback_data="admin:stats")],
            [KeyboardButton(text="📦 محصولات", callback_data="admin:products")],
            [KeyboardButton(text="📋 سفارش‌ها", callback_data="admin:orders")],
            [KeyboardButton(text="🏪 موجودی انبار", callback_data="admin:inventory")],
            [KeyboardButton(text="📈 گزارش فروش", callback_data="admin:sales")],
        ])
        await self.platform.send_message(
            msg.chat.id,
            "👑 **پنل مدیریت**\n\nلطفاً یکی از بخش‌های زیر را انتخاب کنید:",
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_admin_stats(self, msg: Message) -> None:
        """Shows basic shop statistics."""
        total_orders = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM orders"
        )
        total_revenue_row = await self.db.fetch_one(
            "SELECT COALESCE(SUM(total), 0) AS rev FROM orders WHERE status = 'PAID' OR status = 'PAID'"
        )
        total_users = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM users"
        ) if self.db else None
        total_products = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM products"
        )
        low_stock = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM products WHERE stock < 5 AND is_available = 1"
        )
        pending = await self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM orders WHERE status = 'PENDING'"
        )

        def val(row, key="total"):
            return format_number(row[key]) if row else "?"

        text = (
            "📊 **آمار فروشگاه**\n\n"
            f"📦 محصولات: {val(total_products)}\n"
            f"👥 کاربران: {val(total_users)}\n"
            f"📋 سفارش‌ها (کل): {val(total_orders)}\n"
            f"⏳ سفارش‌های معلق: {val(pending)}\n"
            f"⚠️ موجودی کم: {val(low_stock)}\n"
        )

        keyboard = InlineKeyboardMarkup(rows=[
            [KeyboardButton(text="⬅️ بازگشت", callback_data="admin:panel")],
        ])
        await self.platform.send_message(
            msg.chat.id, text, reply_markup=keyboard, parse_mode="markdown",
        )

    # ── Products admin ─────────────────────────────────────────────────────────

    async def handle_admin_products(self, msg: Message) -> None:
        products = await self.catalog.list_products(available_only=False, limit=15)
        if not products:
            await self.platform.send_message(msg.chat.id, "📦 محصولی ثبت نشده است.")
            return

        lines = ["📦 **مدیریت محصولات**\n"]
        rows = []
        for p in products[:10]:
            lines.append(f"{'✅' if p.is_available else '❌'} {p.name} — {format_currency(p.price, 'ریال')} (موجودی: {format_number(p.stock)})")
            rows.append([
                KeyboardButton(text=f"🔧 {p.name}", callback_data=f"admin:product:{p.id}"),
                KeyboardButton(text=f"🎚️ موجودی {format_number(p.stock)}", callback_data=f"admin:stock:{p.id}"),
            ])

        rows.append([KeyboardButton(text="➕ محصول جدید", callback_data="admin:product:new")])
        rows.append([KeyboardButton(text="⬅️ پنل مدیریت", callback_data="admin:panel")])

        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id, "\n".join(lines), reply_markup=keyboard, parse_mode="markdown",
        )

    async def handle_product_detail_admin(self, msg: Message, product_id: int) -> None:
        product = await self.catalog.get_product(product_id)
        if not product:
            await self.platform.send_message(msg.chat.id, "❌ محصول یافت نشد.")
            return

        lines = [
            f"🔧 **{product.name}**",
            f"شناسه: {product.id}",
            f"اسلاگ: `{product.slug}`",
            f"قیمت: {format_currency(product.price, 'ریال')}",
            f"موجودی: {format_number(product.stock)}",
            f"در دسترس: {'بله' if product.is_available else 'خیر'}",
            f"ویژه: {'بله' if product.is_featured else 'خیر'}",
        ]
        if product.description:
            lines.append(f"توضیحات: {product.description}")

        rows = [
            [KeyboardButton(text="🎚️ تنظیم موجودی", callback_data=f"admin:stock:{product_id}")],
            [KeyboardButton(text="✏️ ویرایش", callback_data=f"admin:edit_product:{product_id}")],
            [
                KeyboardButton(text="✅ فعال/غيرفعال", callback_data=f"admin:toggle_avail:{product_id}"),
                KeyboardButton(text="🗑️ حذف", callback_data=f"admin:delete_product:{product_id}"),
            ],
            [KeyboardButton(text="⬅️ محصولات", callback_data="admin:products")],
        ]
        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id, "\n".join(lines), reply_markup=keyboard, parse_mode="markdown",
        )

    # ── Orders admin ───────────────────────────────────────────────────────────

    async def handle_admin_orders(self, msg: Message) -> None:
        orders = await self.orders.list_orders_by_status(limit=15)
        if not orders:
            await self.platform.send_message(msg.chat.id, "📋 سفارشی ثبت نشده است.")
            return

        lines = ["📋 **مدیریت سفارش‌ها**\n"]
        rows = []
        for order in orders[:10]:
            lines.append(f"`{order.order_number}` — {order.status} — {format_currency(order.total, 'ریال')}")
            rows.append([
                KeyboardButton(text=f"📋 {order.order_number}", callback_data=f"admin:order:{order.id}"),
            ])

        rows.append([KeyboardButton(text="⬅️ پنل مدیریت", callback_data="admin:panel")])
        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id, "\n".join(lines), reply_markup=keyboard, parse_mode="markdown",
        )

    async def handle_admin_order_detail(self, msg: Message, order_id: int) -> None:
        order = await self.orders.get_order_by_id(order_id)
        if not order:
            await self.platform.send_message(msg.chat.id, "❌ سفارش یافت نشد.")
            return

        items = await self.orders.get_order_items(order_id)
        lines = [
            f"📋 **سفارش {order.order_number}**",
            f"وضعیت: {order.status}",
            f"مبلغ: {format_currency(order.total, 'ریال')}",
            f"مشتری: {order.customer_name}",
            f"تلفن: {order.customer_phone}",
        ]
        if order.customer_address:
            lines.append(f"آدرس: {order.customer_address}")
        lines.append("")
        for item in items:
            lines.append(f"{item.quantity} × {item.product_name}")

        rows = []
        transitions = {
            OrderStatus.PAID: [("✅ آماده‌سازی", OrderStatus.PREPARING), ("❌ لغو", OrderStatus.CANCELLED)],
            OrderStatus.PREPARING: [("📦 تحویل شد", OrderStatus.DELIVERED), ("❌ لغو", OrderStatus.CANCELLED)],
            OrderStatus.PENDING: [("✅ پرداخت شد", OrderStatus.PAID), ("❌ لغو", OrderStatus.CANCELLED)],
            OrderStatus.DELIVERED: [("↩️ بازگشت وجه", OrderStatus.REFUNDED)],
        }
        for label, status in transitions.get(order.status, []):
            rows.append([KeyboardButton(text=label, callback_data=f"admin:order_status:{order_id}:{status}")])

        rows.append([KeyboardButton(text="⬅️ سفارش‌ها", callback_data="admin:orders")])
        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id, "\n".join(lines), reply_markup=keyboard, parse_mode="markdown",
        )