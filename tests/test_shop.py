"""Shop business-logic tests: cart math, stock reservation, order flow."""
import os
import pytest
import pytest_asyncio

from app.db.session import DatabaseManager
from app.models.product import Product, OrderStatus
from app.services.catalog import CatalogService
from app.services.cart import CartService
from app.services.inventory import InventoryService
from app.services.orders import OrderService
from app.config import settings


@pytest_asyncio.fixture
async def db(tmp_path):
    """Temporary database for each test."""
    path = str(tmp_path / "test.db")
    manager = DatabaseManager(path)
    await manager.init_pool()
    yield manager
    await manager.close_pool()


@pytest_asyncio.fixture
async def catalog(db):
    svc = CatalogService(db)
    # Create a category and two products
    cat_result = await svc.create_category(slug="food", name="غذا")
    category = cat_result.data
    r1 = await svc.create_product(
        name="کباب کوبیده", price=2500000, slug="kebab",
        category_id=category.id, stock=10, is_available=1,
    )
    r2 = await svc.create_product(
        name="جوجه کباب", price=1800000, slug="jojeh",
        category_id=category.id, stock=3, is_available=1,
    )
    r3 = await svc.create_product(
        name="خوراک لوبیا", price=900000, slug="khoresh",
        stock=0, is_available=1,
    )  # out of stock
    return svc


@pytest.mark.asyncio
async def test_create_category_and_duplicate_handling(db, catalog):
    result = await catalog.create_category(slug="drinks", name="نوشیدنی")
    assert result.success
    assert result.data.slug == "drinks"

    dup = await catalog.create_category(slug="drinks", name="نوشیدنی تکراری")
    assert not dup.success


@pytest.mark.asyncio
async def test_product_list_and_filter(db, catalog):
    products = await catalog.list_products(available_only=True)
    assert len(products) >= 2

    food_products = await catalog.list_products(category_slug="food")
    assert len(food_products) == 2
    slugs = {p.slug for p in food_products}
    assert slugs == {"kebab", "jojeh"}


@pytest.mark.asyncio
async def test_cart_add_and_summary(db, catalog):
    cart = CartService(db)
    kebab = await catalog.get_product_by_slug("kebab")

    result = await cart.add_to_cart(user_id=1001, product=kebab, quantity=2)
    assert result.success
    assert result.data.quantity == 2

    # Adding again increments
    result = await cart.add_to_cart(user_id=1001, product=kebab, quantity=1)
    assert result.success
    assert result.data.quantity == 3

    summary = await cart.get_cart_summary(user_id=1001)
    assert summary["subtotal"] == 3 * 2500000  # 7,500,000 Rial
    assert summary["total"] == 3 * 2500000


@pytest.mark.asyncio
async def test_cart_stock_limit(db, catalog):
    cart = CartService(db)
    jojeh = await catalog.get_product_by_slug("jojeh")  # stock=3

    # Try to add more than in stock
    result = await cart.add_to_cart(user_id=1001, product=jojeh, quantity=5)
    assert not result.success
    assert "stock" in result.error.lower()

    # Out-of-stock product
    khoresh = await catalog.get_product_by_slug("khoresh")
    result = await cart.add_to_cart(user_id=1001, product=khoresh, quantity=1)
    assert not result.success
    assert "out of stock" in result.error.lower()


@pytest.mark.asyncio
async def test_cart_update_quantity_and_remove(db, catalog):
    cart = CartService(db)
    kebab = await catalog.get_product_by_slug("kebab")
    await cart.add_to_cart(user_id=2001, product=kebab, quantity=2)

    result = await cart.update_quantity(user_id=2001, product_id=kebab.id, quantity=5)
    assert result.success
    assert result.data.quantity == 5

    result = await cart.update_quantity(user_id=2001, product_id=kebab.id, quantity=0)
    assert result.success  # quantity=0 removes the item

    cart_items = await cart.get_cart(user_id=2001)
    assert len(cart_items) == 0


@pytest.mark.asyncio
async def test_inventory_reserve_and_release(db, catalog):
    inventory = InventoryService(db)
    kebab = await catalog.get_product_by_slug("kebab")  # stock=10

    result = await inventory.reserve_stock(kebab.id, 3)
    assert result.success

    product = await catalog.get_product(kebab.id)
    assert product.stock == 7

    # Can't reserve more than available
    result = await inventory.reserve_stock(kebab.id, 100)
    assert not result.success

    await inventory.release_stock(kebab.id, 3)
    product = await catalog.get_product(kebab.id)
    assert product.stock == 10


@pytest.mark.asyncio
async def test_order_creation_and_status_flow(db, catalog):
    orders = OrderService(db)
    inventory = InventoryService(db)
    kebab = await catalog.get_product_by_slug("kebab")

    items = [
        {"product_id": kebab.id, "quantity": 2, "unit_price": kebab.price, "product_name": kebab.name},
    ]

    # Reserve stock (simulating checkout)
    await inventory.reserve_stock(kebab.id, 2)

    result = await orders.create_order(
        user_id=1001, items=items,
        customer_name="علی رضایی", customer_phone="09123456789",
    )
    assert result.success
    order = result.data
    assert order.status == OrderStatus.PENDING
    assert order.total == 2 * 2500000
    assert order.order_number.startswith("ORD-")

    # Valid transition: PENDING → PAID
    result = await orders.transition_status(order.id, OrderStatus.PAID)
    assert result.success

    # Valid transition: PAID → PREPARING
    result = await orders.transition_status(order.id, OrderStatus.PREPARING)
    assert result.success

    # Valid transition: PREPARING → DELIVERED
    result = await orders.transition_status(order.id, OrderStatus.DELIVERED)
    assert result.success

    # Invalid: DELIVERED → PAID
    result = await orders.transition_status(order.id, OrderStatus.PAID)
    assert not result.success


@pytest.mark.asyncio
async def test_order_invalid_transitions(db, catalog):
    orders = OrderService(db)
    kebab = await catalog.get_product_by_slug("kebab")

    items = [{"product_id": kebab.id, "quantity": 1, "unit_price": kebab.price, "product_name": kebab.name}]
    result = await orders.create_order(
        user_id=3001, items=items,
        customer_name="تست", customer_phone="09123456789",
    )
    order = result.data

    # PENDING → PREPARING is invalid (must be PAID first)
    result = await orders.transition_status(order.id, OrderStatus.PREPARING)
    assert not result.success

    # PENDING → DELIVERED is invalid
    result = await orders.transition_status(order.id, OrderStatus.DELIVERED)
    assert not result.success

    # PENDING → CANCELLED is valid
    result = await orders.transition_status(order.id, OrderStatus.CANCELLED)
    assert result.success

    # CANCELLED is terminal: any further transition fails
    result = await orders.transition_status(order.id, OrderStatus.PAID)
    assert not result.success


@pytest.mark.asyncio
async def test_payment_record_and_update(db, catalog):
    orders = OrderService(db)
    kebab = await catalog.get_product_by_slug("kebab")

    items = [{"product_id": kebab.id, "quantity": 1, "unit_price": kebab.price, "product_name": kebab.name}]
    result = await orders.create_order(
        user_id=4001, items=items,
        customer_name="تست", customer_phone="09123456789",
    )
    order = result.data

    pay_result = await orders.record_payment(
        order_id=order.id, authority="AUTH1234567890ABCDEF", amount=order.total,
    )
    assert pay_result.success
    payment = pay_result.data
    assert payment.status == "PENDING"
    assert payment.amount == order.total

    update_result = await orders.update_payment(
        payment.id, status="SUCCESS", ref_id="REF12345"
    )
    assert update_result.success
    assert update_result.data.status == "SUCCESS"
    assert update_result.data.ref_id == "REF12345"