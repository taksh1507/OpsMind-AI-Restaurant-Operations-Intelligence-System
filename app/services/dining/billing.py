"""Payment confirmation, hold release, cancellation refunds and reconciliation."""

import logging
import secrets
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AppOrder, AppOrderEvent, Payment, PaymentEvent, Refund, Reservation,
)
from . import payments
from .availability import assert_pickup_capacity, free_tables
from .common import audit, get_profile, money, notify, now, restaurant_name, tenant_lock

logger = logging.getLogger("opsmind.billing")
MAX_REFUND_ATTEMPTS = 10


async def fresh(db, model, key):
    return await db.get(model, key, populate_existing=True) if key is not None else None


def add_event(db, order: AppOrder, status: str, staff_id=None):
    db.add(AppOrderEvent(order_id=order.id, status=status, staff_id=staff_id, at=now()))


async def payment_for(db, *, order_id=None, reservation_id=None):
    query = select(Payment).execution_options(populate_existing=True).order_by(Payment.id.desc())
    query = query.where(Payment.order_id == order_id) if order_id else query.where(
        Payment.reservation_id == reservation_id
    )
    return await db.scalar(query.limit(1))


async def queue_refund(db, payment: Payment, amount: Decimal, reason: str, *,
                       key: str = None, provider_payment_id: str = None):
    """Record a refund once. ``process_refunds`` sends it to the provider."""
    amount = money(amount)
    key = key or f"refund:{payment.id}"
    pid = provider_payment_id or payment.provider_payment_id
    if amount <= 0 or not pid:
        return None
    if await db.scalar(select(Refund.id).where(Refund.idempotency_key == key)):
        return None
    refund = Refund(
        tenant_id=payment.tenant_id, payment_id=payment.id, amount=amount, reason=reason[:200],
        idempotency_key=key, provider_payment_id=pid,
    )
    db.add(refund)
    if pid == payment.provider_payment_id:
        payment.status = "refund_pending"
    await db.flush()
    await notify(
        db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="refund_pending",
        title="Refund started", body=f"{payment.currency} {amount} will be returned to your payment method.",
        key=f"refund-pending:{key}", payment_id=payment.id,
    )
    return refund


async def _settle(db, refund: Refund, provider_refund_id: str):
    payment = await fresh(db, Payment, refund.payment_id)
    refund.status, refund.processed_at = "processed", now()
    refund.provider_refund_id = provider_refund_id
    if refund.provider_payment_id == payment.provider_payment_id:
        payment.status = "refunded" if refund.amount >= payment.amount else "partially_refunded"
    await db.flush()
    await notify(
        db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="refunded",
        title="Refund processed", body=f"{payment.currency} {refund.amount} has been refunded.",
        key=f"refunded:{refund.id}", payment_id=payment.id,
    )


async def process_refunds(db: AsyncSession, tenant_id: int = None) -> None:
    query = select(Refund.id).where(Refund.status == "pending", Refund.attempts < MAX_REFUND_ATTEMPTS)
    if tenant_id:
        query = query.where(Refund.tenant_id == tenant_id)
    for refund_id in (await db.scalars(query)).all():
        refund = await fresh(db, Refund, refund_id)
        payment = await fresh(db, Payment, refund.payment_id)
        try:
            reference = await payments.provider(payment.provider).refund(
                payment_id=refund.provider_payment_id, amount=refund.amount,
                idempotency_key=refund.idempotency_key,
            )
        except HTTPException:
            refund.attempts += 1
            logger.warning("Refund %s attempt %s failed", refund.id, refund.attempts)
            await db.commit()
            continue
        refund.attempts += 1
        await _settle(db, refund, reference)
        await db.commit()


async def release(db, payment: Payment, status: str, reason: str = "") -> None:
    """Free the table and kitchen capacity held by an unpaid booking."""
    payment.status, payment.failure_reason = status, reason[:200]
    order = await fresh(db, AppOrder, payment.order_id)
    reservation = await fresh(db, Reservation, payment.reservation_id)
    for target in (order, reservation):
        if target is not None and target.status == "pending_payment":
            target.status = "expired"
    if order is not None and order.status == "expired":
        add_event(db, order, "expired")
    await db.flush()


async def _still_possible(db, profile, order, reservation) -> bool:
    """Can a booking whose hold lapsed still be honoured?"""
    if reservation is not None:
        if reservation.status not in ("pending_payment", "expired") or reservation.starts_at <= now():
            return False
        tables = await free_tables(db, profile, reservation.starts_at, reservation.guests)
        others = {t.id for t in tables}
        live_hold = reservation.status == "pending_payment" and reservation.hold_expires_at > now()
        if not live_hold and reservation.table_id not in others:
            return False
    if order is not None:
        if order.status not in ("pending_payment", "expired") or order.pickup_at <= now():
            return False
        live_hold = order.status == "pending_payment" and order.hold_expires_at > now()
        if not live_hold:
            try:
                await assert_pickup_capacity(db, profile, order.pickup_at, order.prep_start_at)
            except HTTPException:
                return False
    return True


async def confirm(db, payment: Payment) -> None:
    """Confirm what a verified payment bought. Caller holds the lock."""
    order = await fresh(db, AppOrder, payment.order_id)
    reservation = await fresh(db, Reservation, payment.reservation_id)
    name = await restaurant_name(db, payment.tenant_id)
    if reservation is not None:
        reservation.status, reservation.hold_expires_at = "confirmed", None
        await db.flush()
        await notify(
            db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="reservation_confirmed",
            title="Table confirmed", body=f"{name}: booking {reservation.reference} is confirmed.",
            key=f"reservation-confirmed:{reservation.id}", reservation_id=reservation.id,
        )
    if order is not None:
        order.status, order.confirmed_at, order.hold_expires_at = "confirmed", now(), None
        add_event(db, order, "confirmed")
        await db.flush()
        await notify(
            db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="order_confirmed",
            title="Order confirmed", body=f"{name}: order {order.number} is paid and confirmed.",
            key=f"order-confirmed:{order.id}", order_id=order.id,
        )


async def apply_event(db: AsyncSession, provider_name: str, event) -> str:
    """Apply one authenticated provider event exactly once."""
    if event.kind == "ignored":
        return "ignored"
    payment = None
    if event.reference:
        payment = await db.scalar(select(Payment).where(
            Payment.provider == provider_name, Payment.provider_ref == event.reference
        ))
    elif event.payment_id:
        payment = await db.scalar(select(Payment).where(
            Payment.provider == provider_name, Payment.provider_payment_id == event.payment_id
        ))
    if payment is None:
        return "unknown"
    payment_id, tenant_id = payment.id, payment.tenant_id
    async with tenant_lock(db, tenant_id):
        seen = await db.scalar(select(PaymentEvent.id).where(
            PaymentEvent.provider == provider_name, PaymentEvent.event_id == event.event_id
        ))
        if seen:
            await db.rollback()
            return "duplicate"
        db.add(PaymentEvent(provider=provider_name, event_id=event.event_id, event_type=event.kind))
        payment = await fresh(db, Payment, payment_id)
        result = await _apply(db, payment, event)
        await db.commit()
    await process_refunds(db, tenant_id)
    return result


async def _apply(db, payment: Payment, event) -> str:
    if event.kind == "refunded":
        refund = await db.scalar(select(Refund).where(Refund.provider_refund_id == event.refund_id))
        if refund is not None and refund.status != "processed":
            await _settle(db, refund, event.refund_id)
        return "refunded"
    if event.kind in ("failed", "expired"):
        if payment.status == "created":
            await release(db, payment, event.kind, f"Provider reported payment {event.kind}")
            await notify(
                db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="payment_failed",
                title="Payment not completed", body="Your booking was not confirmed. Please try again.",
                key=f"payment-failed:{payment.id}", payment_id=payment.id,
            )
        return event.kind
    # Paid.
    if payment.provider_payment_id:
        if event.payment_id and event.payment_id != payment.provider_payment_id:
            audit(db, payment.tenant_id, "system", None, "duplicate_payment", "payment", payment.id)
            await queue_refund(
                db, payment, event.amount or payment.amount, "Duplicate payment",
                key=f"duplicate:{event.payment_id}"[:80], provider_payment_id=event.payment_id,
            )
            return "duplicate_payment_refunded"
        return "already_paid"
    if not event.payment_id or event.amount is None:
        raise HTTPException(400, "Incomplete payment event")
    previous = payment.status
    payment.provider_payment_id, payment.paid_at = event.payment_id, now()
    if money(event.amount) != money(payment.amount) or event.currency != payment.currency:
        audit(db, payment.tenant_id, "system", None, "payment_amount_mismatch", "payment", payment.id,
              expected=str(payment.amount), received=str(event.amount))
        await release(db, payment, "paid", "Amount mismatch")
        await queue_refund(db, payment, event.amount, "Payment amount did not match the order")
        return "mismatch_refunded"
    payment.status = "paid"
    payment.receipt_number = f"RCPT-{payment.tenant_id}-{payment.id:06d}"
    await db.flush()
    await notify(
        db, customer_id=payment.customer_id, tenant_id=payment.tenant_id, kind="payment_succeeded",
        title="Payment received", body=f"Receipt {payment.receipt_number} for {payment.currency} {payment.amount}.",
        key=f"payment:{payment.id}", payment_id=payment.id,
    )
    profile = await get_profile(db, payment.tenant_id)
    order = await fresh(db, AppOrder, payment.order_id)
    reservation = await fresh(db, Reservation, payment.reservation_id)
    if previous in ("created", "expired", "failed") and await _still_possible(db, profile, order, reservation):
        await confirm(db, payment)
        return "confirmed"
    await release(db, payment, "paid", "Booking was no longer available")
    await queue_refund(db, payment, payment.amount, "Booking no longer available when payment arrived")
    return "late_payment_refunded"


async def reconcile(db: AsyncSession, payment: Payment) -> None:
    """Ask the provider directly, in case a webhook was lost."""
    if payment.status != "created" or payment.provider_ref.startswith("pending-"):
        return
    name = payment.provider
    event = await payments.provider(name).fetch(payment.provider_ref)
    if event is not None:
        await apply_event(db, name, event)


async def expire_holds(db: AsyncSession) -> int:
    due = (await db.execute(
        select(Payment.id, Payment.tenant_id).where(Payment.status == "created", Payment.expires_at <= now())
    )).all()
    for payment_id, tenant_id in due:
        payment = await fresh(db, Payment, payment_id)
        try:
            await reconcile(db, payment)
        except HTTPException:
            logger.warning("Could not reconcile payment %s before expiry", payment_id)
            continue  # never release while the provider cannot be asked
        async with tenant_lock(db, tenant_id):
            payment = await fresh(db, Payment, payment_id)
            if payment.status == "created":
                await release(db, payment, "expired", "Checkout window elapsed")
            await db.commit()
    return len(due)


async def start_payment(db: AsyncSession, payment: Payment) -> Payment:
    """Create the provider checkout after the hold is committed."""
    payment_id, tenant_id = payment.id, payment.tenant_id
    try:
        checkout = await payments.provider(payment.provider).create_checkout(
            amount=payment.amount, currency=payment.currency,
            receipt=f"pay-{payment.id}-{secrets.token_hex(4)}",
            description=f"OpsMind booking #{payment.id}", expires_at=payment.expires_at,
        )
    except HTTPException:
        async with tenant_lock(db, tenant_id):
            await release(db, await fresh(db, Payment, payment_id), "failed", "Checkout could not be created")
            await db.commit()
        raise
    payment = await fresh(db, Payment, payment_id)
    payment.provider_ref, payment.checkout_url = checkout.reference, checkout.url
    await db.commit()
    return payment


def hold_deadline(profile):
    return now() + timedelta(minutes=profile.hold_minutes)
