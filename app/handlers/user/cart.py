"""User-facing cart handler: view cart, modify quantities, checkout."""
from __future__ import annotations

import logging
from typing import Optional

from app.platform.base import Message, BotPlatform, InlineKeyboardMarkup, KeyboardRow, KeyboardButton
from app.services.cart import CartService
from app.services.inventory import InventoryService
from app.services.orders import OrderService, generate_order_number
from app.utils.helpers import format_currency, format_number

logger = logging.getLogger(__name__)


class CartHandlers:
    def __init__(
        self,
        platform: BotPlatform,
        cart: CartService,
        inventory: InventoryService,
        orders: OrderService,
    ):
        self.platform = platform
        self.cart = cart
        self.inventory = inventory
        self.orders = orders

    async def handle_view_cart(self, msg: Message) -> None:
        summary = await self.cart.get_cart_summary(msg.chat.id)
        items = summary["items"]

        if not items:
            keyboard = InlineKeyboardMarkup(rows=[
                [KeyboardButton(text="🏪 Brus카، Membaca", callback_data="menu:main")],
            ])
            await self.platform.send_message(
                msg.chat.id,
                "🛒 سبد خرید شما خالی است.\n\n⬅️ [بازگشت به منو](menu:main)",
                reply_markup=keyboard,
                parse_mode="markdown",
            )
            return

        lines = ["🛒 **سبد خرید شما**\n"]
        subtotal = 0
        rows = []
        for entry in items:
            p = entry["product"]
            qty = entry["quantity"]
            line_total = entry["line_total"]
            subtotal += line_total
            lines.append(
                f"#{entry['quantity']} × {p.name} — {format_currency(p.price, 'ریال')} = {format_currency(line_total, 'ریال')}"
            )
            rows.append([
                KeyboardButton(text=f"➖ {p.name}", callback_data=f"cart:dec:{p.id}"),
                KeyboardButton(text=f"➕ {p.name}", callback_data=f"cart:inc:{p.id}"),
            ])
            rows.append([KeyboardButton(text=f"🗑️ حذف {p.name}", callback_data=f"cart:del:{p.id}")])

        lines.append(f"\n**جمع کل:** {format_currency(subtotal, 'ریال')}")
        rows.append([
            KeyboardButton(text="💳 پرداخت", callback_data="cart:checkout"),
        ])
        rows.append([KeyboardButton(text="🗑️ خالی کردن سبد", callback_data="cart:clear")])
        rows.append([KeyboardButton(text="⬅️ بازگشت به منو", callback_data="menu:main")])

        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id,
            "\n".join(lines),
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_add_to_cart(self, msg: Message, product_id: int) -> None:
        from app.services.catalog import CatalogService
        catalog = CatalogService(self.cart.db)
        product = await catalog.get_product(product_id)
        if not product:
            await self.platform.send_message(msg.chat.id, "❌ محصول یافت نشد.")
            return

        if not product.in_stock:
            await self.platform.send_message(msg.chat.id, "❌ این محصول در حال حاضر ناموجود است.")
            return

        result = await self.cart.add_to_cart(msg.chat.id, product, quantity=1)
        if result.ok:
            await self.platform.send_message(
                msg.chat.id,
                f"✅ «{product.name}» به سبد خرید اضافه شد.\n"
                f"قیمت: {format_currency(product.price, 'ریال')}",
            )
        else:
            await self.platform.send_message(msg.chat.id, f"❌ {result.error}")

    async def handle_change_quantity(self, msg: Message, product_id: int, delta: int) -> None:
        from app.services.catalog import CatalogService
        catalog = CatalogService(self.cart.db)
        product = await catalog.get_product(product_id)
        if not product:
            await self.platform.send_message(msg.chat.id, "❌ محصول یافت نشد.")
            return

        current = await self.cart.get_cart(msg.chat.id)
        current_item = next((i for i in current if i.product_id == product_id), None)
        if not current_item:
            await self.platform.send_message(msg.chat.id, "❌ این محصول در سبد خرید نیست.")
            return

        new_qty = current_item.quantity + delta
        if new_qty < 1:
            await self.cart.remove_from_cart(msg.chat.id, product_id)
            await self.platform.send_message(msg.chat.id, f"🗑️ {product.name} از سبد حذف شد.")
            return

        if product.stock < new_qty:
            await self.platform.send_message(
                msg.chat.id,
                f"❌ فقط {product.stock} عدد در موجودی است.",
            )
            return

        result = await self.cart.update_quantity(msg.chat.id, product_id, new_qty)
        if result.ok:
            await self.platform.send_message(msg.chat.id, f"✅ تعداد {product.name} به {new_qty} تغییر یافت.")
        else:
            await self.platform.send_message(msg.chat.id, f"❌ {result.error}")

    async def handle_remove_from_cart(self, msg: Message, product_id: int) -> None:
        from app.services.catalog import CatalogService
        catalog = CatalogService(self.cart.db)
        product = await catalog.get_product(product_id)
        await self.cart.remove_from_cart(msg.chat.id, product_id)
        name = product.name if product else "این محصول"
        await self.platform.send_message(msg.chat.id, f"🗑️ {name} از سبد خرید حذف شد.")

    async def handle_clear_cart(self, msg: Message) -> None:
        await self.cart.clear_cart(msg.chat.id)
        await self.platform.send_message(msg.chat.id, "🗑️ سبد خرید خالی شد.")

    async def handle_checkout_start(self, msg: Message) -> None:
        """Begin checkout: confirm cart summary and ask for delivery info."""
        summary = await self.cart.get_cart_summary(msg.chat.id)
        items = summary["items"]
        if not items:
            await self.platform.send_message(msg.chat.id, "🛒 سبد خرید شما خالی است.")
            return

        total = summary["total"]
        lines = ["💳 **تایید سفارش**\n"]
        for entry in items:
            p = entry["product"]
            lines.append(f"{entry['quantity']} × {p.name} — {format_currency(entry['line_total'], 'ریال')}")
        lines.append(f"\nمبلغ قابل پرداخت: **{format_currency(total, 'ریال')}**")
        lines.append("\nبرای ادامه، لطفاً نام، تلفن و آدرس تحویل را ارسال کنید:")
        lines.append("مثال: `علی puree, 09123456789, تهران، ..., کد پستی`")

        keyboard = InlineKeyboardMarkup(rows=[
            [KeyboardButton(text="❌ لغو", callback_data="cart:view")],
        ])
        await self.platform.send_message(
            msg.chat.id,
            "\n".join(lines),
            reply_markup=keyboard,
            parse_mode="markdown",
        )
        # Mark conversation as awaiting delivery info
        # (handled by order flow in handle_order_flow)


class OrderFlow:
    """Manages checkout conversation: collects customer info and creates order."""

    def __init__(
        self,
        platform: BotPlatform,
        cart: CartService,
        inventory: InventoryService,
        orders: OrderService,
        payment=None,
    ):
        self.platform = platform
        self.cart = cart
        self.inventory = inventory
        self.orders = orders
        self.payment = payment
        self._awaiting_info: set[int] = set()

    async def handle_order_flow(self, msg: Message) -> bool:
        """Returns True if message was consumed by this flow (awaiting delivery info)."""
        if msg.chat.id not in self._awaiting_info:
            return False

        text = msg.text or ""
        parts = [p.strip() for p in text.split(",")]
        if len(parts) < 2:
            await self.platform.send_message(
                msg.chat.id,
                "❌ فرمت نامعتبر است. لطفاً به صورت زیر ارسال کنید:\n"
                "نام، تلفن، [آدرس]\n"
                "مثال: `علی رضایی, 09123456789, تهران`",
            )
            return True

        name = parts[0]
        phone = parts[1]
        address = parts[2] if len(parts) > 2 else None
        city = parts[3] if len(parts) > 3 else None

        cart_items = await self.cart.get_cart(msg.chat.id)
        if not cart_items:
            self._awaiting_info.discard(msg.chat.id)
            await self.platform.send_message(msg.chat.id, "🛒 سبد خرید خالی است.")
            return True

        # Stock check for all items
        from app.services.catalog import CatalogService
        catalog = CatalogService(self.cart.db)
        for item in cart_items:
            product = await catalog.get_product(item.product_id)
            if not product or not product.in_stock or product.stock < item.quantity:
                self._awaiting_info.discard(msg.chat.id)
                pname = product.name if product else "این محصول"
                await self.platform.send_message(
                    msg.chat.id,
                    f"❌ {pname} در مقدار کافی موجود نیست. سبد خرید را بررسی کنید.",
                )
                return True

        # Reserve stock
        for item in cart_items:
            product = await catalog.get_product(item.product_id)
            await self.inventory.reserve_stock(item.product_id, item.quantity)

        items_list = [
            {
                "product_id": item.product_id,
                "quantity": item.quantity,
                "unit_price": (await catalog.get_product(item.product_id)).price,
                "product_name": (await catalog.get_product(item.product_id)).name,
            }
            for item in cart_items
        ]

        order_result = await self.orders.create_order(
            user_id=msg.chat.id,
            items=items_list,
            customer_name=name,
            customer_phone=phone,
            customer_address=address,
            customer_city=city,
        )
        if not order_result.ok:
            for item in cart_items:
                product = await catalog.get_product(item.product_id)
                await self.inventory.release_stock(item.product_id, item.quantity)
            self._awaiting_info.discard(msg.chat.id)
            await self.platform.send_message(msg.chat.id, f"❌ {order_result.error}")
            return True

        order = order_result.data
        await self.cart.clear_cart(msg.chat.id)

        keyboard = InlineKeyboardMarkup(rows=[
            [KeyboardButton(text="💳 پرداخت آنلاین", callback_data=f"pay:{order.id}")],
            [KeyboardButton(text="✅ تایید� سفارش (پرداخت دلاری/موقفی)", callback_data=f"order:confirm:{order.id}")],
            [KeyboardButton(text="❌ لغو سفارش", callback_data=f"order:cancel:{order.id}")],
        ])

        await self.platform.send_message(
            msg.chat.id,
            f"✅ سفارش شما ثبت شد:\n"
            f"شماره سفارش: `{order.order_number}`\n"
            f"مبلغ کل: {format_currency(order.total, 'ریال')}\n"
            f"وضعیت: {order.status}\n\n"
            f"روش پرداخت را انتخاب کنید:",
            reply_markup=keyboard,
            parse_mode="markdown",
        )
        self._awaiting_info.discard(msg.chat.id)
        return True

    async def start_checkout(self, msg: Message) -> None:
        self._awaiting_info.add(msg.chat.id)
        await self.platform.send_message(
            msg.chat.id,
            "📋 لطفاً به این فرمت اطلاعات خود را ارسال کنید:\n"
            "نام، شماره تماس، [آدرس]\n"
            "مثال: `رضا puree, 09123456789, تهران`",
        )