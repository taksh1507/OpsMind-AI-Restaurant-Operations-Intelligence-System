"""Payment providers. Card data never reaches this server.

``sandbox`` simulates a hosted checkout for development. ``razorpay`` uses
hosted Payment Links; success is accepted only from a signed webhook or a
server-to-server status fetch, never from the mobile app.
"""

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

import httpx
from fastapi import HTTPException

from app.core.config import settings


@dataclass
class Checkout:
    reference: str
    url: str


@dataclass
class ProviderEvent:
    event_id: str
    kind: str  # paid | failed | expired | refunded | ignored
    reference: str = ""
    payment_id: str = ""
    amount: Optional[Decimal] = None
    currency: str = ""
    refund_id: str = ""


def _minor(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value())


def _major(value) -> Decimal:
    return (Decimal(int(value)) / 100).quantize(Decimal("0.01"))


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class SandboxProvider:
    name = "sandbox"

    @property
    def secret(self) -> str:
        return "sandbox:" + settings.secret_key

    async def create_checkout(self, *, amount, currency, receipt, description, expires_at) -> Checkout:
        reference = "sbx_" + secrets.token_urlsafe(24)
        return Checkout(reference, f"{settings.public_api_url.rstrip('/')}/api/v1/payments/sandbox/{reference}")

    async def fetch(self, reference: str) -> Optional[ProviderEvent]:
        return None  # the sandbox page delivers its own signed webhook

    async def refund(self, *, payment_id, amount, idempotency_key) -> str:
        return "rfnd_" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:20]

    def parse_webhook(self, body: bytes, headers) -> ProviderEvent:
        if not hmac.compare_digest(headers.get("x-sandbox-signature", ""), sign(body, self.secret)):
            raise HTTPException(400, "Invalid webhook signature")
        data = json.loads(body)
        amount = data.get("amount")
        return ProviderEvent(
            event_id=data["event_id"], kind=data["kind"], reference=data["reference"],
            payment_id=data.get("payment_id", ""), currency=data.get("currency", ""),
            amount=None if amount is None else Decimal(str(amount)),
        )


class RazorpayProvider:
    name = "razorpay"
    base = "https://api.razorpay.com/v1"

    def _client(self) -> httpx.AsyncClient:
        if not (settings.razorpay_key_id and settings.razorpay_key_secret):
            raise HTTPException(503, "Online payment is not configured")
        return httpx.AsyncClient(
            base_url=self.base, timeout=15,
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        )

    async def _call(self, method, path, **kwargs) -> dict:
        try:
            async with self._client() as client:
                response = await client.request(method, path, **kwargs)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as error:
            raise HTTPException(502, "Payment provider request failed") from error

    async def create_checkout(self, *, amount, currency, receipt, description, expires_at: datetime) -> Checkout:
        # Razorpay rejects expiries under 15 minutes; late payments are refunded.
        expiry = max(int(expires_at.timestamp()), int(datetime.now().timestamp()) + 16 * 60)
        data = await self._call("POST", "/payment_links", json={
            "amount": _minor(amount), "currency": currency, "reference_id": receipt,
            "description": description[:200], "expire_by": expiry,
        })
        return Checkout(data["id"], data["short_url"])

    async def fetch(self, reference: str) -> Optional[ProviderEvent]:
        data = await self._call("GET", f"/payment_links/{reference}")
        if data.get("status") != "paid":
            return None
        payment = next((p for p in data.get("payments") or [] if p.get("status") == "captured"), None)
        if payment is None:
            return None
        return ProviderEvent(
            event_id=f"fetch:{reference}:{payment['payment_id']}", kind="paid", reference=reference,
            payment_id=payment["payment_id"], amount=_major(data["amount_paid"]), currency=data["currency"],
        )

    async def refund(self, *, payment_id, amount, idempotency_key) -> str:
        data = await self._call(
            "POST", f"/payments/{payment_id}/refund",
            json={"amount": _minor(amount), "receipt": idempotency_key[:40]},
            headers={"X-Refund-Idempotency": idempotency_key},
        )
        return data["id"]

    def parse_webhook(self, body: bytes, headers) -> ProviderEvent:
        secret = settings.razorpay_webhook_secret
        if not secret or not hmac.compare_digest(headers.get("x-razorpay-signature", ""), sign(body, secret)):
            raise HTTPException(400, "Invalid webhook signature")
        data = json.loads(body)
        name = data.get("event", "")
        payload = data.get("payload", {})
        link = payload.get("payment_link", {}).get("entity", {})
        payment = payload.get("payment", {}).get("entity", {})
        refund = payload.get("refund", {}).get("entity", {})
        event_id = headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest()
        kinds = {
            "payment_link.paid": "paid", "payment_link.expired": "expired",
            "payment_link.cancelled": "expired", "refund.processed": "refunded",
        }
        kind = kinds.get(name, "ignored")
        amount = payment.get("amount")
        return ProviderEvent(
            event_id=event_id, kind=kind, reference=link.get("id", ""),
            payment_id=payment.get("id", "") or refund.get("payment_id", ""),
            amount=None if amount is None else _major(amount),
            currency=payment.get("currency", ""), refund_id=refund.get("id", ""),
        )


def provider(name: Optional[str] = None):
    name = name or settings.payment_provider
    if name == "sandbox":
        if settings.environment == "production":
            raise HTTPException(503, "Online payment is not configured")
        return SandboxProvider()
    if name == "razorpay":
        return RazorpayProvider()
    raise HTTPException(503, "Online payment is not configured")
