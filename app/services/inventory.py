"""Inventory service: stock reservation, decrement, and release."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional

from app.db.session import DatabaseManager
from app.models.product import Product
from app.services.base_service import BaseService, ServiceResult

logger = logging.getLogger(__name__)


class InventoryService(BaseService):
    """Handles stock operations: reserve, decrement, release."""

    def __init__(self, db: DatabaseManager):
        super().__init__(db)

    async def check_stock(self, product_id: int, quantity: int = 1) -> ServiceResult[bool]:
        product = await self._get_product(product_id)
        if not product:
            return ServiceResult.fail("product not found")
        if not product.in_stock:
            return ServiceResult.fail(f"product {product.slug} is out of stock")
        if product.stock < quantity:
            return ServiceResult.fail(f"insufficient stock: have {product.stock}, need {quantity}")
        return ServiceResult.ok(True)

    async def reserve_stock(self, product_id: int, quantity: int) -> ServiceResult[bool]:
        """
        Atomically decrement stock. Used when an order is created.
        If stock is insufficient, fails without modifying the DB.
        """
        try:
            cur = await self.db.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                [quantity, product_id, quantity],
            )
            if cur.rowcount == 0:
                return ServiceResult.fail(f"cannot reserve: product {product_id} has insufficient stock")
            return ServiceResult.ok(True)
        except Exception as e:
            logger.error("reserve_stock failed: %s", e)
            return ServiceResult.fail(str(e))

    async def release_stock(self, product_id: int, quantity: int) -> ServiceResult[bool]:
        """Restore stock (on cancellation or failed payment)."""
        await self.db.execute(
            "UPDATE products SET stock = stock + ? WHERE id = ?",
            [quantity, product_id],
        )
        return ServiceResult.ok(True)

    async def set_stock(self, product_id: int, quantity: int) -> ServiceResult[Product]:
        """Admin: set absolute stock level."""
        if quantity < 0:
            return ServiceResult.fail("stock cannot be negative")
        await self.db.execute(
            "UPDATE products SET stock = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            [quantity, product_id],
        )
        return ServiceResult.ok(await self._get_product(product_id))

    async def _get_product(self, product_id: int) -> Optional[Product]:
        row = await self.db.fetch_one(
            "SELECT p.*, c.name AS category_name FROM products p "
            "LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ?",
            [product_id],
        )
        return Product.from_row(row) if row else None