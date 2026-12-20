"""Cart service: per-user shopping cart with inventory awareness."""
from __future__ import annotations

import logging
from typing import Optional

from app.db.session import DatabaseManager
from app.models.product import CartItem, Product
from app.services.base_service import BaseService, ServiceResult

logger = logging.getLogger(__name__)


class CartService(BaseService):
    """Manages per-user shopping carts."""

    def __init__(self, db: DatabaseManager):
        super().__init__(db)

    async def get_cart(self, user_id: int) -> list[CartItem]:
        rows = await self.db.fetch_all(
            "SELECT * FROM cart_items WHERE user_id = ? ORDER BY added_at",
            [user_id],
        )
        return [CartItem.from_row(r) for r in rows]

    async def add_to_cart(
        self, user_id: int, product: Product, quantity: int = 1
    ) -> ServiceResult[CartItem]:
        if quantity < 1:
            return ServiceResult.fail("quantity must be at least 1")
        if not product.in_stock:
            return ServiceResult.fail(f"{product.name} is out of stock")
        if product.stock < quantity:
            return ServiceResult.fail(
                f"only {product.stock} in stock, requested {quantity}"
            )

        try:
            # Use INSERT ... ON CONFLICT to upsert
            await self.db.execute(
                """
                INSERT INTO cart_items (user_id, product_id, quantity)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, product_id)
                DO UPDATE SET quantity = quantity + excluded.quantity
                """,
                [user_id, product.id, quantity],
            )
            row = await self.db.fetch_one(
                "SELECT * FROM cart_items WHERE user_id = ? AND product_id = ?",
                [user_id, product.id],
            )
            item = CartItem.from_row(row)
            return ServiceResult.ok(item)
        except Exception as e:
            logger.error("add_to_cart failed: %s", e)
            return ServiceResult.fail(str(e))

    async def update_quantity(
        self, user_id: int, product_id: int, quantity: int
    ) -> ServiceResult[CartItem]:
        if quantity < 1:
            # Zero or negative: remove item
            return await self.remove_from_cart(user_id, product_id)
        # Check stock
        product = await self._get_product(product_id)
        if product and product.stock < quantity:
            return ServiceResult.fail(f"only {product.stock} in stock")
        await self.db.execute(
            "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND product_id = ?",
            [quantity, user_id, product_id],
        )
        row = await self.db.fetch_one(
            "SELECT * FROM cart_items WHERE user_id = ? AND product_id = ?",
            [user_id, product_id],
        )
        if not row:
            return ServiceResult.fail("cart item not found")
        return ServiceResult.ok(CartItem.from_row(row))

    async def remove_from_cart(self, user_id: int, product_id: int) -> ServiceResult[None]:
        await self.db.execute(
            "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?",
            [user_id, product_id],
        )
        return ServiceResult.ok(None)

    async def clear_cart(self, user_id: int) -> ServiceResult[None]:
        await self.db.execute(
            "DELETE FROM cart_items WHERE user_id = ?", [user_id]
        )
        return ServiceResult.ok(None)

    async def get_cart_summary(self, user_id: int) -> dict:
        """Returns {items: [...], subtotal, total, count}"""
        cart_items = await self.get_cart(user_id)
        lines = []
        subtotal = 0
        for item in cart_items:
            product = await self._get_product(item.product_id)
            if not product:
                continue
            line_total = product.price * item.quantity
            subtotal += line_total
            lines.append({
                "product": product,
                "quantity": item.quantity,
                "line_total": line_total,
            })
        return {
            "items": lines,
            "subtotal": subtotal,
            "total": subtotal,
            "count": len(lines),
        }

    async def _get_product(self, product_id: int) -> Optional[Product]:
        row = await self.db.fetch_one(
            "SELECT p.*, c.name AS category_name FROM products p "
            "LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ?",
            [product_id],
        )
        return Product.from_row(row) if row else None