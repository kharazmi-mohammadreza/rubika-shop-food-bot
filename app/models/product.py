"""Shop-specific data models."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional




# ── Categories ────────────────────────────────────────────────────────────────

@dataclass
class Category:
    slug: str
    name: str
    description: Optional[str] = None
    is_active: int = 1
    sort_order: int = 0
    id: Optional[int] = None
    created_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Category":
        return cls(
            id=row["id"],
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            is_active=row["is_active"],
            sort_order=row["sort_order"],
            created_at=row["created_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "slug": self.slug, "name": self.name,
            "description": self.description, "is_active": self.is_active,
            "sort_order": self.sort_order, "created_at": self.created_at,
        }


# ── Products ───────────────────────────────────────────────────────────────────

@dataclass
class Product:
    category_id: Optional[int]
    slug: str
    name: str
    description: Optional[str]
    price: int                       # in Rial
    old_price: Optional[int] = None
    image_url: Optional[str] = None
    stock: int = 0
    is_available: int = 1
    is_featured: int = 0
    sort_order: int = 0
    id: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Product":
        return cls(
            id=row["id"],
            category_id=row["category_id"],
            slug=row["slug"],
            name=row["name"],
            description=row["description"],
            price=row["price"],
            old_price=row["old_price"],
            image_url=row["image_url"],
            stock=row["stock"],
            is_available=row["is_available"],
            is_featured=row["is_featured"],
            sort_order=row["sort_order"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "category_id": self.category_id,
            "slug": self.slug, "name": self.name, "description": self.description,
            "price": self.price, "old_price": self.old_price,
            "image_url": self.image_url, "stock": self.stock,
            "is_available": self.is_available, "is_featured": self.is_featured,
            "sort_order": self.sort_order,
            "created_at": self.created_at, "updated_at": self.updated_at,
        }

    @property
    def in_stock(self) -> bool:
        return self.stock > 0

    @property
    def discount_pct(self) -> Optional[int]:
        if self.old_price and self.old_price > self.price:
            return int((self.old_price - self.price) / self.old_price * 100)
        return None


# ── Cart Items ────────────────────────────────────────────────────────────────

@dataclass
class CartItem:
    user_id: int
    product_id: int
    quantity: int = 1
    id: Optional[int] = None
    added_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "CartItem":
        return cls(
            id=row["id"],
            user_id=row["user_id"],
            product_id=row["product_id"],
            quantity=row["quantity"],
            added_at=row["added_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "user_id": self.user_id,
            "product_id": self.product_id, "quantity": self.quantity,
            "added_at": self.added_at,
        }


# ── Order Status ───────────────────────────────────────────────────────────────

class OrderStatus:
    PENDING   = "PENDING"      # created, awaiting payment
    PAID      = "PAID"         # payment verified
    PREPARING = "PREPARING"    # merchant preparing
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    REFUNDED  = "REFUNDED"

    ALL = [PENDING, PAID, PREPARING, DELIVERED, CANCELLED, REFUNDED]


# ── Orders ────────────────────────────────────────────────────────────────────

@dataclass
class Order:
    order_number: str
    user_id: int
    status: str
    total: int
    subtotal: int = 0
    discount: int = 0
    shipping_fee: int = 0
    customer_name: str = ""
    customer_phone: str = ""
    customer_address: Optional[str] = None
    customer_city: Optional[str] = None
    notes: Optional[str] = None
    id: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Order":
        return cls(
            id=row["id"],
            order_number=row["order_number"],
            user_id=row["user_id"],
            status=row["status"],
            total=row["total"],
            subtotal=row["subtotal"],
            discount=row["discount"],
            shipping_fee=row["shipping_fee"],
            customer_name=row["customer_name"],
            customer_phone=row["customer_phone"],
            customer_address=row["customer_address"],
            customer_city=row["customer_city"],
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "order_number": self.order_number,
            "user_id": self.user_id, "status": self.status,
            "total": self.total, "subtotal": self.subtotal,
            "discount": self.discount, "shipping_fee": self.shipping_fee,
            "customer_name": self.customer_name,
            "customer_phone": self.customer_phone,
            "customer_address": self.customer_address,
            "customer_city": self.customer_city, "notes": self.notes,
            "created_at": self.created_at, "updated_at": self.updated_at,
        }


# ── Order Items ───────────────────────────────────────────────────────────────

@dataclass
class OrderItem:
    order_id: int
    product_id: int
    product_name: str
    unit_price: int
    quantity: int
    subtotal: int
    id: Optional[int] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "OrderItem":
        return cls(
            id=row["id"],
            order_id=row["order_id"],
            product_id=row["product_id"],
            product_name=row["product_name"],
            unit_price=row["unit_price"],
            quantity=row["quantity"],
            subtotal=row["subtotal"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "order_id": self.order_id,
            "product_id": self.product_id, "product_name": self.product_name,
            "unit_price": self.unit_price, "quantity": self.quantity,
            "subtotal": self.subtotal,
        }


# ── Payments ──────────────────────────────────────────────────────────────────

@dataclass
class Payment:
    order_id: int
    authority: str
    status: str
    amount: int
    ref_id: Optional[str] = None
    paid_at: Optional[str] = None
    raw_response: Optional[str] = None
    id: Optional[int] = None
    created_at: Optional[str] = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Payment":
        return cls(
            id=row["id"],
            order_id=row["order_id"],
            authority=row["authority"],
            status=row["status"],
            amount=row["amount"],
            ref_id=row["ref_id"],
            paid_at=row["paid_at"],
            raw_response=row["raw_response"],
            created_at=row["created_at"],
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id, "order_id": self.order_id,
            "authority": self.authority, "status": self.status,
            "amount": self.amount, "ref_id": self.ref_id,
            "paid_at": self.paid_at, "created_at": self.created_at,
        }
