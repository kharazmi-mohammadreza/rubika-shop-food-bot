"""Catalog service: product and category management."""
from __future__ import annotations

import logging
import re
from typing import Optional

from app.db.session import DatabaseManager
from app.models.product import Category, Product
from app.services.base_service import BaseService, ServiceResult

logger = logging.getLogger(__name__)


class CatalogService:
    """Handles category and product CRUD + listing."""

    def __init__(self, db: DatabaseManager):
        self.db = db

    # ── Categories ───────────────────────────────────────────────────────────

    async def list_categories(self, active_only: bool = True) -> list[Category]:
        query = "SELECT * FROM categories"
        params: list = []
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY sort_order, name"
        rows = await self.db.fetch_all(query, params)
        return [Category.from_row(r) for r in rows]

    async def get_category(self, slug: str) -> Optional[Category]:
        row = await self.db.fetch_one("SELECT * FROM categories WHERE slug = ?", [slug])
        return Category.from_row(row) if row else None

    async def create_category(
        self, slug: str, name: str, description: str | None = None, sort_order: int = 0
    ) -> ServiceResult[Category]:
        slug = re.sub(r"[^a-z0-9\-]", "", slug.lower())
        if not slug:
            return ServiceResult.fail("slug must contain at least one alphanumeric character")
        try:
            await self.db.execute(
                "INSERT INTO categories (slug, name, description, sort_order) VALUES (?, ?, ?, ?)",
                [slug, name, description, sort_order],
            )
            return ServiceResult.ok(await self.get_category(slug))
        except Exception as e:
            logger.error("create_category failed: %s", e)
            return ServiceResult.fail(str(e))

    async def update_category(
        self, slug: str, *, name: str | None = None,
        description: str | None = None, is_active: int | None = None,
        sort_order: int | None = None,
    ) -> ServiceResult[Category]:
        fields: list[str] = []
        params: list = []
        if name is not None:
            fields.append("name = ?"); params.append(name)
        if description is not None:
            fields.append("description = ?"); params.append(description)
        if is_active is not None:
            fields.append("is_active = ?"); params.append(is_active)
        if sort_order is not None:
            fields.append("sort_order = ?"); params.append(sort_order)
        if not fields:
            return ServiceResult.fail("no fields to update")
        params.append(slug)
        await self.db.execute(
            f"UPDATE categories SET {', '.join(fields)} WHERE slug = ?", params
        )
        return ServiceResult.ok(await self.get_category(slug))

    # ── Products ─────────────────────────────────────────────────────────────

    async def list_products(
        self,
        category_slug: str | None = None,
        available_only: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Product]:
        query = """
            SELECT p.*, c.name AS category_name
            FROM products p
            LEFT JOIN categories c ON c.id = p.category_id
        """
        where: list[str] = []
        params: list = []
        if available_only:
            where.append("p.is_available = 1")
        if category_slug:
            where.append("c.slug = ?")
            params.append(category_slug)
        if where:
            query += " WHERE " + " AND ".join(where)
        query += " ORDER BY p.is_featured DESC, p.sort_order, p.name LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = await self.db.fetch_all(query, params)
        return [Product.from_row(r) for r in rows]

    async def get_product(self, product_id: int) -> Optional[Product]:
        row = await self.db.fetch_one(
            "SELECT p.*, c.name AS category_name FROM products p "
            "LEFT JOIN categories c ON c.id = p.category_id WHERE p.id = ?",
            [product_id],
        )
        return Product.from_row(row) if row else None

    async def get_product_by_slug(self, slug: str) -> Optional[Product]:
        row = await self.db.fetch_one(
            "SELECT p.*, c.name AS category_name FROM products p "
            "LEFT JOIN categories c ON c.id = p.category_id WHERE p.slug = ?",
            [slug],
        )
        return Product.from_row(row) if row else None

    async def create_product(
        self,
        *,
        name: str,
        price: int,
        slug: str | None = None,
        category_id: int | None = None,
        description: str | None = None,
        old_price: int | None = None,
        image_url: str | None = None,
        stock: int = 0,
        is_available: int = 1,
        is_featured: int = 0,
        sort_order: int = 0,
    ) -> ServiceResult[Product]:
        if not slug:
            slug = re.sub(r"[^a-z0-9\-]", "", name.lower())
            if not slug:
                slug = f"product-{abs(hash(name))}"
        if old_price is not None and old_price < price:
            return ServiceResult.fail("old_price must be >= price")
        if price < 0:
            return ServiceResult.fail("price must be non-negative")
        try:
            cur = await self.db.execute(
                """
                INSERT INTO products
                    (category_id, slug, name, description, price, old_price,
                     image_url, stock, is_available, is_featured, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [category_id, slug, name, description, price, old_price,
                 image_url, stock, is_available, is_featured, sort_order],
            )
            product_id = cur.lastrowid
            return ServiceResult.ok(await self.get_product(product_id))
        except Exception as e:
            logger.error("create_product failed: %s", e)
            return ServiceResult.fail(str(e))

    async def update_product(
        self, product_id: int, *,
        name: str | None = None, price: int | None = None,
        old_price: int | None = None, stock: int | None = None,
        is_available: int | None = None, is_featured: int | None = None,
        description: str | None = None, image_url: str | None = None,
        sort_order: int | None = None,
    ) -> ServiceResult[Product]:
        fields: list[str] = []
        params: list = []
        if name is not None:
            fields.append("name = ?"); params.append(name)
        if price is not None:
            fields.append("price = ?"); params.append(price)
        if old_price is not None:
            fields.append("old_price = ?"); params.append(old_price)
        if stock is not None:
            fields.append("stock = ?"); params.append(stock)
        if is_available is not None:
            fields.append("is_available = ?"); params.append(is_available)
        if is_featured is not None:
            fields.append("is_featured = ?"); params.append(is_featured)
        if description is not None:
            fields.append("description = ?"); params.append(description)
        if image_url is not None:
            fields.append("image_url = ?"); params.append(image_url)
        if sort_order is not None:
            fields.append("sort_order = ?"); params.append(sort_order)
        if not fields:
            return ServiceResult.fail("no fields to update")
        params.append(product_id)
        await self.db.execute(
            f"UPDATE products SET {', '.join(fields)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            params,
        )
        return ServiceResult.ok(await self.get_product(product_id))

    async def delete_product(self, product_id: int) -> ServiceResult[None]:
        await self.db.execute("DELETE FROM products WHERE id = ?", [product_id])
        return ServiceResult.ok(None)