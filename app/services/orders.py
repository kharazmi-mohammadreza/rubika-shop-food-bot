"""Order service: order lifecycle management."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.db.session import DatabaseManager
from app.models.product import Order, OrderItem, OrderStatus, Payment
from app.services.base_service import BaseService, ServiceResult

logger = logging.getLogger(__name__)


def generate_order_number() -> str:
    return f"ORD-{uuid.uuid4().hex[:12].upper()}"


class OrderService(BaseService):
    """Handles order creation, status transitions, and retrieval."""

    def __init__(self, db: DatabaseManager):
        super().__init__(db)

    async def create_order(
        self,
        user_id: int,
        items: list[dict],
        customer_name: str,
        customer_phone: str,
        customer_address: str | None = None,
        customer_city: str | None = None,
        notes: str | None = None,
        discount: int = 0,
        shipping_fee: int = 0,
    ) -> ServiceResult[Order]:
        """
        items: list of {"product_id": int, "quantity": int, "unit_price": int, "product_name": str}
        """
        if not items:
            return ServiceResult.fail("cart is empty")

        subtotal = 0
        for item in items:
            item_subtotal = item["unit_price"] * item["quantity"]
            subtotal += item_subtotal

        total = subtotal - discount + shipping_fee
        if total < 0:
            total = 0

        order_number = generate_order_number()
        now = datetime.now(timezone.utc).isoformat()

        cur = await self.db.execute(
            """
            INSERT INTO orders (
                order_number, user_id, status, total, subtotal, discount,
                shipping_fee, customer_name, customer_phone,
                customer_address, customer_city, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                order_number, user_id, OrderStatus.PENDING, total,
                subtotal, discount, shipping_fee,
                customer_name, customer_phone,
                customer_address, customer_city, notes,
                now, now,
            ],
        )
        order_id = cur.lastrowid

        for item in items:
            await self.db.execute(
                """
                INSERT INTO order_items
                    (order_id, product_id, product_name, unit_price, quantity, subtotal)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    order_id,
                    item["product_id"],
                    item["product_name"],
                    item["unit_price"],
                    item["quantity"],
                    item["unit_price"] * item["quantity"],
                ],
            )

        order = await self.get_order_by_id(order_id)
        return ServiceResult.ok(order)

    async def get_order_by_id(self, order_id: int) -> Optional[Order]:
        row = await self.db.fetch_one(
            "SELECT * FROM orders WHERE id = ?", [order_id]
        )
        return Order.from_row(row) if row else None

    async def get_order_by_number(self, order_number: str) -> Optional[Order]:
        row = await self.db.fetch_one(
            "SELECT * FROM orders WHERE order_number = ?", [order_number]
        )
        return Order.from_row(row) if row else None

    async def get_user_orders(self, user_id: int, limit: int = 20) -> list[Order]:
        rows = await self.db.fetch_all(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            [user_id, limit],
        )
        return [Order.from_row(r) for r in rows]

    async def get_order_items(self, order_id: int) -> list[OrderItem]:
        rows = await self.db.fetch_all(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id",
            [order_id],
        )
        return [OrderItem.from_row(r) for r in rows]

    async def transition_status(
        self, order_id: int, new_status: str
    ) -> ServiceResult[Order]:
        """
        Enforces valid state transitions:
          PENDING → PAID | CANCELLED
          PAID    → PREPARING | CANCELLED | REFUNDED
          PREPARING → DELIVERED | CANCELLED
          DELIVERED → REFUNDED
          CANCELLED → (terminal)
          REFUNDED  → (terminal)
        """
        VALID: dict[str, list[str]] = {
            OrderStatus.PENDING:   [OrderStatus.PAID, OrderStatus.CANCELLED],
            OrderStatus.PAID:      [OrderStatus.PREPARING, OrderStatus.CANCELLED, OrderStatus.REFUNDED],
            OrderStatus.PREPARING: [OrderStatus.DELIVERED, OrderStatus.CANCELLED],
            OrderStatus.DELIVERED: [OrderStatus.REFUNDED],
            OrderStatus.CANCELLED: [],
            OrderStatus.REFUNDED:  [],
        }

        order = await self.get_order_by_id(order_id)
        if not order:
            return ServiceResult.fail(f"order {order_id} not found")

        if new_status not in VALID.get(order.status, []):
            return ServiceResult.fail(
                f"invalid transition: {order.status} → {new_status}"
            )

        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
            [new_status, now, order_id],
        )
        return ServiceResult.ok(await self.get_order_by_id(order_id))

    async def list_orders_by_status(
        self, status: str | None = None, limit: int = 50
    ) -> list[Order]:
        if status:
            rows = await self.db.fetch_all(
                "SELECT * FROM orders WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                [status, limit],
            )
        else:
            rows = await self.db.fetch_all(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", [limit]
            )
        return [Order.from_row(r) for r in rows]

    # ── Payment records ─────────────────────────────────────────────────────

    async def record_payment(
        self,
        order_id: int,
        authority: str,
        amount: int,
        status: str = "PENDING",
    ) -> ServiceResult[Payment]:
        try:
            cur = await self.db.execute(
                """
                INSERT INTO payments (order_id, authority, status, amount, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [order_id, authority, status, amount, datetime.now(timezone.utc).isoformat()],
            )
            payment_id = cur.lastrowid
            row = await self.db.fetch_one(
                "SELECT * FROM payments WHERE id = ?", [payment_id]
            )
            return ServiceResult.ok(Payment.from_row(row))
        except Exception as e:
            logger.error("record_payment failed: %s", e)
            return ServiceResult.fail(str(e))

    async def update_payment(
        self, payment_id: int, *, status: str | None = None,
        ref_id: str | None = None,
    ) -> ServiceResult[Payment]:
        fields: list[str] = []
        params: list = []
        if status:
            fields.append("status = ?"); params.append(status)
        if ref_id:
            fields.append("ref_id = ?"); params.append(ref_id)
        if status == "SUCCESS":
            fields.append("paid_at = ?"); params.append(datetime.now(timezone.utc).isoformat())
        if not fields:
            return ServiceResult.fail("no fields to update")
        params.append(payment_id)
        await self.db.execute(
            f"UPDATE payments SET {', '.join(fields)} WHERE id = ?", params
        )
        row = await self.db.fetch_one(
            "SELECT * FROM payments WHERE id = ?", [payment_id]
        )
        return ServiceResult.ok(Payment.from_row(row))

    async def get_pending_payments(self) -> list[Payment]:
        rows = await self.db.fetch_all(
            "SELECT * FROM payments WHERE status = 'PENDING' ORDER BY created_at DESC"
        )
        return [Payment.from_row(r) for r in rows]