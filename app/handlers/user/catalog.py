"""User-facing catalog handler: browse categories, view products."""
from __future__ import annotations

import logging

from app.platform.base import Message, BotPlatform, InlineKeyboardMarkup, KeyboardRow, KeyboardButton
from app.services.catalog import CatalogService
from app.services.base_service import BaseService
from app.utils.helpers import format_currency

logger = logging.getLogger(__name__)


class CatalogHandlers:
    def __init__(self, platform: BotPlatform, catalog: CatalogService, db=None):
        self.platform = platform
        self.catalog = catalog

    async def handle_categories(self, msg: Message) -> None:
        """Shows list of product categories."""
        categories = await self.catalog.list_categories()
        if not categories:
            await self.platform.send_message(
                msg.chat.id,
                "❌ در حال حاضر دسته‌بندی‌ای ثبت نشده است.",
            )
            return

        rows = []
        for cat in categories:
            rows.append([KeyboardButton(text=f"📂 {cat.name}", callback_data=f"cat:{cat.slug}")])
        rows.append([KeyboardButton(text="⬅️ بازگشت", callback_data="menu:main")])

        keyboard = InlineKeyboardMarkup(rows=rows)
        await self.platform.send_message(
            msg.chat.id,
            "🏪 **دسته‌بندی‌ها**\n\nمنتخبه کنید:",
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_product_list(
        self, msg: Message, category_slug: str | None = None, page: int = 1, per_page: int = 8
    ) -> None:
        """Shows products in a category (or all)."""
        start = (page - 1) * per_page
        products = await self.catalog.list_products(
            category_slug=category_slug,
            available_only=True,
            limit=per_page,
            offset=start,
        )
        if not products:
            await self.platform.send_message(
                msg.chat.id,
                "📦 در این دسته‌بندی محصولی موجود نیست.\n\n⬅️ [بازگشت به منو](/menu)",
                parse_mode="markdown",
            )
            return

        rows = []
        for p in products:
            discount = f" (٪{p.discount_pct} تخفیف)" if p.discount_pct else ""
            stock_badge = "✅" if p.in_stock else "❌ تمام"
            rows.append([KeyboardButton(
                text=f"{stock_badge} {p.name} — {format_currency(p.price, 'ریال')}{discount}",
                callback_data=f"prod:{p.id}",
            )])

        # Pagination
        if page > 1:
            rows.insert(0, [KeyboardButton(text="◀️ قبلی", callback_data=f"clist:{category_slug or 'all'}:{page-1}")])
        rows.append([
            KeyboardButton(text="🛒 سبد خرید", callback_data="cart:view"),
        ])
        if page < 3:  # limit to 3 pages for now
            rows.append([KeyboardButton(text="▶️ بعدی", callback_data=f"clist:{category_slug or 'all'}:{page+1}")])
        rows.append([KeyboardButton(text="⬅️ دسته‌ها", callback_data="cat:all")])

        keyboard = InlineKeyboardMarkup(rows=rows)
        title = "🏪 **همه محصولات**" if not category_slug else f"🏪 دسته‌بندی: {category_slug}"
        await self.platform.send_message(
            msg.chat.id,
            f"{title} (صفحه {page})",
            reply_markup=keyboard,
            parse_mode="markdown",
        )

    async def handle_product_detail(self, msg: Message, product_id: int) -> None:
        """Shows product details with add-to-cart button."""
        product = await self.catalog.get_product(product_id)
        if not product:
            await self.platform.send_message(msg.chat.id, "❌ محصول یافت نشد.")
            return

        lines = [f"🏷️ **{product.name}**"]
        if product.description:
            lines.append(f"📝 {product.description}")
        lines.append(f"💰 قیمت: {format_currency(product.price, currency='ریال')}")
        if product.old_price:
            lines.append(f"💰 قیمت قبلی: {format_currency(product.old_price, currency='ریال')}")
        lines.append(f"📦 موجودی: {product.stock}{' (نامحدود)' if product.stock == 0 and product.is_available else ''}")
        if not product.in_stock:
            lines.append("❌ این محصول در حال حاضر ناموجود است")

        rows = [
            [KeyboardButton(text="➕ افزودن به سبد", callback_data=f"cart:add:{product_id}")],
            [KeyboardButton(text="⬅️ بازگشت به لیست", callback_data="clist:all:1")],
        ]
        keyboard = InlineKeyboardMarkup(rows=rows)

        await self.platform.send_message(
            msg.chat.id,
            "\n".join(lines),
            reply_markup=keyboard,
            parse_mode="markdown",
        )