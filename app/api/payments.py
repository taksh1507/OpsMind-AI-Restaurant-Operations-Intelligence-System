"""Provider webhooks and the development-only sandbox checkout page."""

import json
from decimal import Decimal
from html import escape
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.database import get_db
from app.models import Payment
from app.services.dining import billing, payments

router = APIRouter(prefix="/payments", tags=["payments"])
MAX_BODY = 100_000


@router.post("/webhook/{provider_name}")
async def webhook(provider_name: str, request: Request, db: AsyncSession = Depends(get_db)):
    if provider_name not in ("sandbox", "razorpay"):
        raise HTTPException(404, "Unknown provider")
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413, "Payload too large")
    event = payments.provider(provider_name).parse_webhook(body, request.headers)
    return {"result": await billing.apply_event(db, provider_name, event)}


async def _sandbox_payment(db, reference: str) -> Payment:
    if settings.environment == "production" or settings.payment_provider != "sandbox":
        raise HTTPException(404, "Not found")
    payment = await db.scalar(select(Payment).where(
        Payment.provider == "sandbox", Payment.provider_ref == reference
    ).execution_options(populate_existing=True))
    if payment is None:
        raise HTTPException(404, "Not found")
    return payment


def _page(body: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Sandbox payment</title><body style='font-family:sans-serif;background:#ECEEEC;color:#191B19;"
        "max-width:420px;margin:40px auto;padding:0 20px'>"
        f"<p style='background:#DFFF00;padding:8px 12px;border-radius:8px'><b>TEST MODE</b>: no money moves.</p>{body}"
    )


@router.get("/sandbox/{reference}")
async def sandbox_page(reference: str, db: AsyncSession = Depends(get_db)):
    payment = await _sandbox_payment(db, reference)
    if payment.status != "created":
        return _page(f"<h2>Payment {escape(payment.status)}</h2><p>Return to the app.</p>")
    button = ("<form method=post style='margin:0 0 12px'><button formaction='{url}' style='width:100%;"
              "padding:14px;border:0;border-radius:999px;font-weight:700;background:{bg};color:{fg}'>{label}</button></form>")
    base = escape(reference)
    return _page(
        f"<h2>{escape(payment.currency)} {payment.amount}</h2>"
        + button.format(url=f"{base}/paid", bg="#191B19", fg="#fff", label="Simulate successful payment")
        + button.format(url=f"{base}/failed", bg="#F7F8F6", fg="#191B19", label="Simulate failed payment")
    )


@router.post("/sandbox/{reference}/{result}")
async def sandbox_complete(reference: str, result: str, db: AsyncSession = Depends(get_db)):
    if result not in ("paid", "failed"):
        raise HTTPException(404, "Not found")
    payment = await _sandbox_payment(db, reference)
    provider = payments.SandboxProvider()
    body = json.dumps({
        "event_id": uuid4().hex, "kind": result, "reference": reference,
        "payment_id": f"spay_{uuid4().hex[:20]}" if result == "paid" else "",
        "amount": str(Decimal(payment.amount)), "currency": payment.currency,
    }).encode()
    # Goes through the same signature check and idempotent handling as a real webhook.
    event = provider.parse_webhook(body, {"x-sandbox-signature": payments.sign(body, provider.secret)})
    await billing.apply_event(db, "sandbox", event)
    message = "Payment successful" if result == "paid" else "Payment failed"
    return _page(f"<h2>{message}</h2><p>Return to the OpsMind app.</p>")
