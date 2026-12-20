"""
Shop Bot — entry point for rubika food/product shop.

Architecture:
  - BotPlatform abstraction (app/platform/base.py)
  - RubikaPlatform adapter (app/platform/rubika.py) — the only Rubika-specific code
  - Services: CatalogService, CartService, InventoryService, OrderService, PaymentService
  - Handlers: CatalogHandlers, CartHandlers, OrderHandlers, AdminHandlers
"""
import asyncio
import logging
import sys
from pathlib import Path

# Add project root to path so `app` package resolves from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.config import settings
from app.db.session import DatabaseManager
from app.handlers.admin.shop_admin import AdminHandlers
from app.handlers.user.catalog import CatalogHandlers
from app.handlers.user.cart import CartHandlers, OrderFlow
from app.handlers.user.order import OrderHandlers
from app.middlewares.auth import AdminAuth
from app.middlewares.throttling import RateLimiter, FloodLimiter
from app.platform.base import Message, BotPlatform
from app.platform.rubika import RubikaPlatform
from app.services.cart import CartService
from app.services.catalog import CatalogService
from app.services.inventory import InventoryService
from app.services.orders import OrderService
from app.services.payment import PaymentGateway, PaymentService

# ── Logging ────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("shop_bot")


class ShopBot:
    def __init__(self):
        # Database
        self.db = DatabaseManager(settings.DB_PATH)

        # Platform (only Rubika-specific part)
        self.platform: BotPlatform = RubikaPlatform(
            token=settings.RUBIKA_TOKEN,
            rate_limit=0.5,
            use_webhook=settings.USE_WEBHOOK,
            webhook_url=settings.WEBHOOK_URL or None,
            webhook_secret=settings.WEBHOOK_SECRET or None,
        )

        # Services
        self.catalog = CatalogService(self.db)
        self.cart = CartService(self.db)
        self.inventory = InventoryService(self.db)
        self.orders = OrderService(self.db)
        self.payment: PaymentService | None = None
        if settings.ZARINPAL_MERCHANT_ID:
            gateway = PaymentGateway(
                merchant_id=settings.ZARINPAL_MERCHANT_ID,
                sandbox=settings.ZARINPAL_SANDBOX,
            )
            self.payment = PaymentService(self.db, gateway=gateway)
        else:
            logger.warning("ZARINPAL_MERCHANT_ID is empty — payments will be disabled")

        # Security
        self.admin_auth = AdminAuth(settings.ADMIN_IDS)

        # Throttling
        self.rate_limiter = RateLimiter(settings.RATE_LIMIT_PER_MINUTE)
        self.flood_limiter = FloodLimiter(settings.FLOOD_LIMIT_PER_SECOND)

        # Handlers
        self.catalog_handlers = CatalogHandlers(self.platform, self.catalog)
        self.cart_handlers = CartHandlers(self.platform, self.cart, self.inventory, self.orders)
        self.order_handlers = OrderHandlers(self.platform, self.orders, self.payment)
        self.order_flow = OrderFlow(self.platform, self.cart, self.inventory, self.orders, self.payment)
        self.admin_handlers = AdminHandlers(
            self.platform, self.catalog, self.inventory, self.orders, db=self.db
        )

        self._running = False

    async def start(self):
        logger.info("Initializing database...")
        await self.db.init_pool()

        logger.info("Seeding default categories...")
        await self._seed_defaults()

        logger.info("Starting platform...")
        await self.platform.start()

        self._running = True
        logger.info("Shop bot started. Listening for messages...")

        try:
            await self._poll()
        except asyncio.CancelledError:
            logger.info("Shutdown signal received")
        finally:
            await self.stop()

    async def _seed_defaults(self):
        defaults = [
            ("food", "🍔 غذا", "انواع غذاهای آماده"),
            ("drinks", "🥤 نوشیدنی", "نوشیدنی‌های سرد و گرم"),
            ("desserts", "🍰 دسر", "دسرها و شیرینی‌ها"),
        ]
        for slug, name, desc in defaults:
            existing = await self.catalog.get_category(slug)
            if not existing:
                await self.catalog.create_category(slug=slug, name=name, description=desc)
                logger.info("Created category: %s", slug)

    async def _poll(self):
        """rubpy BotClient.run() starts its internal loop; we just wait."""
        client = self.platform._client  # noqa: SLF001 — intentional, adapter owns client
        try:
            await client.run()
        except Exception as e:
            logger.error("Platform poll error: %s", e)

    async def stop(self):
        self._running = False
        await self.platform.stop()
        await self.db.close_pool()
        logger.info("Shop bot stopped")

    # ── Dispatch ───────────────────────────────────────────────────────────

    async def dispatch_message(self, msg: Message) -> None:
        """Central message router. Called by rubpy handler adapter."""
        user_id = msg.chat.id

        # Throttling
        if not await self.rate_limiter.check(user_id):
            logger.warning("Rate limit hit: user %s", user_id)
            return
        if not await self.flood_limiter.check(user_id):
            return

        text = (msg.text or "").strip()

        # Order flow takes priority when awaiting delivery info
        if await self.order_flow.handle_order_flow(msg):
            return

        # Commands
        if text.startswith("/start") or text in ("منو", "بازگشت"):
            await self._send_main_menu(msg)
            return
        if text in ("🏪 محصولات", "محصولات", "فهرست"):
            await self.catalog_handlers.handle_categories(msg)
            return
        if text in ("🛒 سبد خرید", "سبد خرید"):
            await self.cart_handlers.handle_view_cart(msg)
            return
        if text in ("📋 سفارش‌های من", "سفارش‌های من"):
            await self.order_handlers.handle_my_orders(msg)
            return

        # Callback data embedded in text (rubpy button clicks)
        if text.startswith("cat:"):
            slug = text[4:]
            if slug == "all":
                await self.catalog_handlers.handle_product_list(msg)
            else:
                await self.catalog_handlers.handle_product_list(msg, category_slug=slug)
            return
        if text.startswith("prod:"):
            try:
                pid = int(text[5:])
                await self.catalog_handlers.handle_product_detail(msg, pid)
            except ValueError:
                pass
            return
        if text.startswith("cart:add:"):
            try:
                pid = int(text[9:])
                await self.cart_handlers.handle_add_to_cart(msg, pid)
            except ValueError:
                pass
            return
        if text.startswith("cart:inc:") or text.startswith("cart:dec:"):
            rest = text.split(":", 2)[-1]
            try:
                pid = int(rest)
                delta = 1 if "inc" in text else -1
                await self.cart_handlers.handle_change_quantity(msg, pid, delta)
            except ValueError:
                pass
            return
        if text.startswith("cart:checkout"):
            await self.order_flow.start_checkout(msg)
            return
        if text.startswith("cart:clear"):
            await self.cart_handlers.handle_clear_cart(msg)
            return
        if text.startswith("pay:"):
            try:
                oid = int(text[4:])
                await self.order_handlers.handle_pay_order(msg, oid)
            except ValueError:
                pass
            return
        if text.startswith("order:view:"):
            try:
                oid = int(text[11:])
                await self.order_handlers.handle_order_detail(msg, oid)
            except ValueError:
                pass
            return
        if text.startswith("order:cancel:"):
            try:
                oid = int(text[13:])
                await self.order_handlers.handle_cancel_order(msg, oid)
            except ValueError:
                pass
            return
        if text.startswith("orders:my"):
            await self.order_handlers.handle_my_orders(msg)
            return

        # Admin
        if self.admin_auth.is_admin(user_id):
            if text in ("👑 پنل مدیریت", "/admin"):
                await self.admin_handlers.handle_admin_panel(msg)
                return
            if text.startswith("admin:stats"):
                await self.admin_handlers.handle_admin_stats(msg)
                return
            if text.startswith("admin:panel"):
                await self.admin_handlers.handle_admin_panel(msg)
                return
            if text.startswith("admin:products"):
                await self.admin_handlers.handle_admin_products(msg)
                return
            if text.startswith("admin:orders"):
                await self.admin_handlers.handle_admin_orders(msg)
                return

        # Fallback
        await self._send_main_menu(msg)

    async def _send_main_menu(self, msg: Message) -> None:
        from app.keyboards.shop import build_shop_menu

        is_admin = self.admin_auth.is_admin(msg.chat.id)
        text = "👋 خوش آمدید!\n\nیک گزینه انتخاب کنید:"
        if is_admin:
            from app.platform.base import InlineKeyboardMarkup, KeyboardButton
            keyboard = InlineKeyboardMarkup(rows=[
                [KeyboardButton(text="🏪 محصولات", callback_data="cat:all")],
                [KeyboardButton(text="🛒 سبد خرید", callback_data="cart:view")],
                [KeyboardButton(text="📋 سفارش‌های من", callback_data="orders:my")],
                [KeyboardButton(text="👑 پنل مدیریت", callback_data="admin:panel")],
            ])
        else:
            keyboard = build_shop_menu()
        await self.platform.send_message(msg.chat.id, text, reply_markup=keyboard)


def main():
    bot = ShopBot()

    async def _run():
        try:
            await bot.start()
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        except Exception as e:
            logger.exception("Fatal error: %s", e)

    asyncio.run(_run())


if __name__ == "__main__":
    main()