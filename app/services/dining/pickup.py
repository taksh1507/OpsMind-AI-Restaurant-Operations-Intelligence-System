"""Customer-only pickup codes with two-attempt rotation.

The code is encrypted for its owner, MACed for verification, never logged and
never returned to restaurant staff. There is no bypass: a takeaway order is
completed only by :func:`verify`.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import limit_subject
from app.models import AppOrder, PickupAttempt, PickupSession, User
from . import billing
from .common import audit, get_profile, notify, now, tenant_lock

ATTEMPTS_PER_CODE = 2
RESTAURANT_FAILURES_PER_HOUR = 30


def _key(purpose: str) -> bytes:
    secret = settings.otp_encryption_key or settings.secret_key
    return hmac.new(secret.encode(), f"pickup:{purpose}".encode(), hashlib.sha256).digest()


def _cipher() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_key("encrypt")))


def _mac(order_id: int, code: str) -> str:
    return hmac.new(_key("verify"), f"{order_id}:{code}".encode(), hashlib.sha256).hexdigest()


async def active_session(db, order_id: int):
    return await db.scalar(
        select(PickupSession)
        .where(PickupSession.order_id == order_id, PickupSession.status == "active")
        .order_by(PickupSession.id.desc()).limit(1)
        .execution_options(populate_existing=True)
    )


async def issue(db: AsyncSession, order: AppOrder, profile) -> PickupSession:
    """Invalidate any active code and create a new one. Caller holds the lock."""
    previous = []
    for session in (await db.scalars(
        select(PickupSession).where(PickupSession.order_id == order.id)
        .execution_options(populate_existing=True)
    )).all():
        previous.append(session.code_mac)
        if session.status == "active":
            session.status = "invalidated"
    while True:
        code = f"{secrets.randbelow(1_000_000):06d}"
        if _mac(order.id, code) not in previous:  # an old code never comes back
            break
    session = PickupSession(
        tenant_id=order.tenant_id, order_id=order.id, customer_id=order.customer_id,
        code_encrypted=_cipher().encrypt(code.encode()).decode(), code_mac=_mac(order.id, code),
        status="active", attempts=0, expires_at=now() + timedelta(minutes=profile.otp_ttl_minutes),
    )
    db.add(session)
    await db.flush()
    return session


async def customer_code(db: AsyncSession, customer_id: int, order_id: int) -> dict:
    """The active code, for the customer who owns the order and nobody else."""
    order = await db.scalar(select(AppOrder).where(
        AppOrder.id == order_id, AppOrder.customer_id == customer_id
    ).execution_options(populate_existing=True))
    if order is None:
        raise HTTPException(404, "Order not found")
    tenant_id = order.tenant_id
    async with tenant_lock(db, tenant_id):
        order = await billing.fresh(db, AppOrder, order_id)
        if order.order_type != "takeaway" or order.status != "ready":
            raise HTTPException(409, "A pickup code is available once your order is ready")
        if order.otp_locked:
            raise HTTPException(423, "Pickup verification is locked. Please speak to the restaurant.")
        session = await active_session(db, order_id)
        if session is None or session.expires_at <= now():
            if session is not None:
                session.status = "expired"
            session = await issue(db, order, await get_profile(db, tenant_id))
        result = {
            "code": _cipher().decrypt(session.code_encrypted.encode()).decode(),
            "expires_at": session.expires_at,
            "version": session.id,
        }
        await db.commit()
    return result


@dataclass
class Outcome:
    verified: bool
    status_code: int
    message: str
    attempts_remaining: int = 0
    code_replaced: bool = False
    locked: bool = False


async def verify(db: AsyncSession, staff: User, order_id: int, code: str) -> Outcome:
    staff_id, tenant_id = staff.id, staff.tenant_id
    await limit_subject("pickup-tenant", tenant_id)
    await limit_subject("pickup-staff", staff_id)
    await limit_subject("pickup-order", f"{tenant_id}:{order_id}")
    profile = await get_profile(db, tenant_id)
    async with tenant_lock(db, tenant_id):
        order = await db.scalar(select(AppOrder).where(
            AppOrder.id == order_id, AppOrder.tenant_id == tenant_id
        ).execution_options(populate_existing=True))
        if order is None:
            raise HTTPException(404, "Order not found")
        outcome = await _verify_locked(db, staff_id, order, await get_profile(db, tenant_id), code.strip())
        await db.commit()
    return outcome


async def _verify_locked(db, staff_id, order, profile, code) -> Outcome:
    if order.order_type != "takeaway":
        return Outcome(False, 409, "This order is not a takeaway pickup")
    if order.status != "ready":
        return Outcome(False, 409, f"Order is {order.status}; it must be ready for pickup")
    payment = await billing.payment_for(db, order_id=order.id)
    if payment is None or payment.status != "paid":
        return Outcome(False, 409, "Payment for this order is not complete")
    if order.otp_locked:
        return Outcome(False, 423, "Verification is locked. The owner must review this order.", locked=True)
    if order.otp_cooldown_until and order.otp_cooldown_until > now():
        return Outcome(False, 429, "Too many wrong codes. Wait a moment before trying again.")
    hour_ago = now() - timedelta(hours=1)
    recent = await db.scalar(select(func.count(PickupAttempt.id)).where(
        PickupAttempt.tenant_id == order.tenant_id, PickupAttempt.succeeded.is_(False),
        PickupAttempt.at > hour_ago,
    ))
    if recent >= RESTAURANT_FAILURES_PER_HOUR:
        audit(db, order.tenant_id, "staff", staff_id, "pickup_abuse_blocked", "order", order.id)
        return Outcome(False, 429, "Unusual number of failed pickups. Verification is paused.")
    session = await active_session(db, order.id)
    if session is None or session.expires_at <= now():
        if session is not None:
            session.status = "expired"
        await issue(db, order, profile)
        await _tell_customer(db, order, "expired")
        return Outcome(False, 410, "That code expired. Ask the customer for the new code in their app.",
                       attempts_remaining=ATTEMPTS_PER_CODE, code_replaced=True)

    matched = hmac.compare_digest(session.code_mac, _mac(order.id, code))
    db.add(PickupAttempt(
        tenant_id=order.tenant_id, order_id=order.id, session_id=session.id,
        staff_id=staff_id, succeeded=matched, at=now(),
    ))
    if matched:
        consumed = await db.execute(
            update(PickupSession)
            .where(PickupSession.id == session.id, PickupSession.status == "active")
            .values(status="consumed", consumed_at=now(), consumed_by=staff_id)
        )
        if consumed.rowcount != 1:
            return Outcome(False, 409, "This code has already been used")
        from .lifecycle import complete_order  # lifecycle issues codes, so import late
        await complete_order(db, order, staff_id)
        audit(db, order.tenant_id, "staff", staff_id, "pickup_verified", "order", order.id)
        return Outcome(True, 200, "Pickup verified")

    session.attempts += 1
    order.otp_failures += 1
    audit(db, order.tenant_id, "staff", staff_id, "pickup_code_rejected", "order", order.id,
          attempt=session.attempts, total_failures=order.otp_failures)
    if session.attempts < ATTEMPTS_PER_CODE:
        await db.flush()
        return Outcome(False, 403, "Incorrect code. One attempt remaining.",
                       attempts_remaining=ATTEMPTS_PER_CODE - session.attempts)
    session.status = "invalidated"
    if order.otp_rotations >= profile.otp_max_rotations:
        order.otp_locked = True
        audit(db, order.tenant_id, "system", None, "pickup_locked", "order", order.id)
        await _tell_customer(db, order, "locked")
        return Outcome(False, 423, "Too many wrong codes. The owner must review this order.", locked=True)
    order.otp_rotations += 1
    if profile.otp_cooldown_seconds:
        order.otp_cooldown_until = now() + timedelta(seconds=profile.otp_cooldown_seconds)
    await db.flush()
    await issue(db, order, profile)
    await _tell_customer(db, order, "replaced")
    return Outcome(False, 403, "Incorrect code. It has been replaced; ask for the new code.",
                   attempts_remaining=ATTEMPTS_PER_CODE, code_replaced=True)


async def _tell_customer(db, order, what: str):
    text = {
        "replaced": ("Pickup code replaced", "Your previous code no longer works. Open the app for the new one."),
        "expired": ("Pickup code replaced", "Your previous code expired. Open the app for the new one."),
        "locked": ("Pickup verification locked", "Please speak to the restaurant about your order."),
    }[what]
    await notify(
        db, customer_id=order.customer_id, tenant_id=order.tenant_id, kind=f"otp_{what}",
        title=text[0], body=text[1], key=f"otp-{what}:{order.id}:{order.otp_rotations}:{order.otp_failures}",
        order_id=order.id,
    )


async def recover(db: AsyncSession, owner: User, order_id: int, reason: str) -> None:
    """Owner unlocks verification with a new code. The order is NOT completed."""
    owner_id, tenant_id = owner.id, owner.tenant_id
    profile = await get_profile(db, tenant_id)
    async with tenant_lock(db, tenant_id):
        order = await db.scalar(select(AppOrder).where(
            AppOrder.id == order_id, AppOrder.tenant_id == tenant_id
        ).execution_options(populate_existing=True))
        if order is None:
            raise HTTPException(404, "Order not found")
        if order.order_type != "takeaway" or order.status != "ready":
            raise HTTPException(409, "Only a ready takeaway order can be recovered")
        order.otp_locked, order.otp_cooldown_until = False, None
        order.otp_rotations, order.otp_failures = 0, 0
        await issue(db, order, await get_profile(db, tenant_id))
        audit(db, tenant_id, "staff", owner_id, "pickup_recovered", "order", order.id, reason=reason)
        await _tell_customer(db, order, "replaced")
        await db.commit()


__all__ = ["issue", "verify", "customer_code", "recover", "InvalidToken"]
