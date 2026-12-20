"""Zarinpal payment gateway service.

Always uses Rial amounts. Never sends `currency` field (defaults to IRR).
Verify uses the same Rial amount as request.

Sandbox host: https://sandbox.zarinpal.com/pg/v4
Production:    https://payment.zarinpal.com/pg/v4
"""
from __future__ import annotations

import logging
import json
from typing import Optional

import aiohttp

from app.config import settings, get_zarinpal_base_url, get_zarinpal_callback_url
from app.db.session import DatabaseManager
from app.models.product import Payment
from app.services.base_service import BaseService, ServiceResult

logger = logging.getLogger(__name__)


class PaymentGateway:
    """Thin Zarinpal v4 gateway client (no state, pure HTTP)."""

    def __init__(
        self,
        merchant_id: str,
        sandbox: bool = True,
        callback_url: str | None = None,
    ):
        self.merchant_id = merchant_id
        self.sandbox = sandbox
        self.callback_url = callback_url or get_zarinpal_callback_url()
        self._base_url = get_zarinpal_base_url()

    @property
    def _request_url(self) -> str:
        return f"{self._base_url}/payment/request.json"

    @property
    def _verify_url(self) -> str:
        return f"{self._base_url}/payment/verify.json"

    @property
    def _start_pay_url(self) -> str:
        return f"https://sandbox.zarinpal.com/pg/StartPay" if self.sandbox \
            else "https://payment.zarinpal.com/pg/StartPay"

    async def create_payment(
        self,
        amount_rial: int,
        description: str,
        metadata: dict | None = None,
    ) -> ServiceResult[str]:
        """
        Creates a Zarinpal payment. Returns the `authority` token.
        amount_rial must be in Rial (IRR).
        """
        if amount_rial < settings.ZARINPAL_MIN_AMOUNT:
            return ServiceResult.fail(
                f"amount {amount_rial} is below minimum {settings.ZARINPAL_MIN_AMOUNT} Rial"
            )
        if not self.callback_url:
            return ServiceResult.fail(
                "CALLBACK_BASE_URL or ZARINPAL_CALLBACK_PATH is not configured"
            )

        payload = {
            "merchant_id": self.merchant_id,
            "amount": amount_rial,
            "description": description[:500],
            "callback_url": self.callback_url,
            "metadata": metadata or {},
        }
        # Never send `currency` — default is IRR (Rial). Keep verify in Rial too.

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self._request_url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json()
                    if resp.status != 200:
                        return ServiceResult.fail(f"Zarinpal HTTP {resp.status}: {data}")
                    body = data.get("data", {})
                    code = body.get("code")
                    if code == 100:
                        authority = body.get("authority")
                        return ServiceResult.ok(authority)
                    else:
                        return ServiceResult.fail(
                            f"Zarinpal error code {code}: {body.get('message', 'unknown')}"
                        )
        except Exception as e:
            logger.error("create_payment failed: %s", e)
            return ServiceResult.fail(str(e))

    async def verify_payment(
        self,
        authority: str,
        amount_rial: int,
    ) -> ServiceResult[dict]:
        """
        Verifies a payment. Returns {"code", "ref_id", "status"}.
        code 100 = SUCCESS, 101 = FAILED.
        """
        payload = {
            "merchant_id": self.merchant_id,
            "amount": amount_rial,   # must match Rial amount from request
            "authority": authority,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self._verify_url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json()
                    body = data.get("data", {})
                    code = body.get("code")
                    if code == 100:
                        return ServiceResult.ok({
                            "code": 100,
                            "ref_id": body.get("ref_id"),
                            "status": "SUCCESS",
                        })
                    elif code == 101:
                        return ServiceResult.ok({
                            "code": 101,
                            "status": "FAILED",
                            "reason": body.get("reason", "unknown"),
                        })
                    else:
                        return ServiceResult.fail(
                            f"Zarinpal verify error code {code}: {body.get('message', 'unknown')}"
                        )
        except Exception as e:
            logger.error("verify_payment failed: %s", e)
            return ServiceResult.fail(str(e))

    def start_pay_url(self, authority: str) -> str:
        """Builds the URL to redirect the user to the Zarinpal payment page."""
        return f"{self._start_pay_url}/{authority}"


class PaymentService(BaseService):
    """Wires PaymentGateway + OrderService for the checkout flow."""

    def __init__(self, db: DatabaseManager, gateway: PaymentGateway | None = None):
        super().__init__(db)
        if gateway is None:
            if not settings.ZARINPAL_MERCHANT_ID:
                raise ValueError(
                    "ZARINPAL_MERCHANT_ID is required. Set it in .env before starting the bot."
                )
            gateway = PaymentGateway(
                merchant_id=settings.ZARINPAL_MERCHANT_ID,
                sandbox=settings.ZARINPAL_SANDBOX,
            )
        self.gateway = gateway

    async def initiate_payment_for_order(
        self, order_id: int
    ) -> ServiceResult[str]:
        """
        Initiates Zarinpal payment for a pending order.
        Returns the StartPay URL for the user to open.
        """
        from app.services.orders import OrderService
        order_service = OrderService(self.db)
        order = await order_service.get_order_by_id(order_id)
        if not order:
            return ServiceResult.fail(f"order {order_id} not found")
        if order.status != "PENDING":
            return ServiceResult.fail(f"order is not pending (status={order.status})")
        if order.total < settings.ZARINPAL_MIN_AMOUNT:
            return ServiceResult.fail(
                f"order total {order.total} is below Zarinpal minimum {settings.ZARINPAL_MIN_AMOUNT} Rial"
            )

        result = await self.gateway.create_payment(
            amount_rial=order.total,
            description=f"Order {order.order_number}",
            metadata={"order_id": str(order.order_number)},
        )
        if not result.ok:
            return result

        authority = result.data
        await order_service.record_payment(order_id, authority, order.total, status="PENDING")
        start_url = self.gateway.start_pay_url(authority)
        return ServiceResult.ok(start_url)

    async def handle_callback(
        self, authority: str, status: str
    ) -> ServiceResult[Payment]:
        """
        Processes a Zarinpal callback (Status=OK or NOK).
        On OK: verifies and transitions order to PAID.
        On NOK: marks payment as failed.
        """
        from app.services.orders import OrderService, OrderStatus
        order_service = OrderService(self.db)

        if status == "NOK":
            await self._mark_payment_failed(authority, "callback NOK")
            return ServiceResult.fail("payment failed (NOK)")

        # Verify with Zarinpal before trusting the callback
        row = await self.db.fetch_one(
            "SELECT * FROM payments WHERE authority = ?", [authority]
        )
        if not row:
            return ServiceResult.fail(f"unknown authority: {authority}")

        payment = Payment.from_row(row)
        verify = await self.gateway.verify_payment(authority, payment.amount)
        if not verify.ok:
            await self._mark_payment_failed(authority, verify.error)
            return verify

        if verify.data["status"] != "SUCCESS":
            await self._mark_payment_failed(authority, verify.data.get("reason", "verify failed"))
            return ServiceResult.fail(f"payment not verified: {verify.data.get('reason')}")

        # Update payment record
        await order_service.update_payment(
            payment.id, status="SUCCESS", ref_id=verify.data.get("ref_id", "")
        )

        # Transition order
        await order_service.transition_status(payment.order_id, OrderStatus.PAID)

        updated = await self.db.fetch_one(
            "SELECT * FROM payments WHERE id = ?", [payment.id]
        )
        return ServiceResult.ok(Payment.from_row(updated))

    async def _mark_payment_failed(self, authority: str, reason: str) -> None:
        row = await self.db.fetch_one(
            "SELECT id FROM payments WHERE authority = ?", [authority]
        )
        if row:
            await self.db.execute(
                "UPDATE payments SET status = ? WHERE id = ?",
                [f"FAILED ({reason})", row["id"]],
            )