"""Periodic, idempotent upkeep: holds, reminders, no-shows, refunds and push."""

import asyncio
import logging
from datetime import timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.core.config import settings
from app.models import AppOrder, Notification, PushToken, Reservation
from . import billing, lifecycle
from .common import get_profile, notify, now, tenant_lock

logger = logging.getLogger("opsmind.sweeper")
PUSH_URL = "https://exp.host/--/api/v2/push/send"
MAX_PUSH_ATTEMPTS = 5


async def reminders(db) -> None:
    current = now()
    soon = (await db.scalars(select(Reservation).where(
        Reservation.status == "confirmed", Reservation.starts_at > current,
        Reservation.starts_at <= current + timedelta(hours=2),
    ))).all()
    for r in soon:
        await notify(db, customer_id=r.customer_id, tenant_id=r.tenant_id, kind="reservation_reminder",
                     title="Your table is coming up", body=f"Booking {r.reference} is within two hours.",
                     key=f"reminder:r{r.id}", reservation_id=r.id)
    waiting = (await db.scalars(select(AppOrder).where(
        AppOrder.status == "ready", AppOrder.order_type == "takeaway",
        AppOrder.ready_at <= current - timedelta(minutes=15),
    ))).all()
    for o in waiting:
        await notify(db, customer_id=o.customer_id, tenant_id=o.tenant_id, kind="pickup_reminder",
                     title="Your order is waiting", body=f"Order {o.number} is ready for pickup.",
                     key=f"reminder:o{o.id}", order_id=o.id)
    late = (await db.scalars(select(AppOrder).where(
        AppOrder.status.in_(("confirmed", "preparing")), AppOrder.pickup_at < current,
        AppOrder.delay_notified.is_(False),
    ))).all()
    for o in late:
        o.delay_notified = True
        await notify(db, customer_id=o.customer_id, tenant_id=o.tenant_id, kind="delayed",
                     title="Order delayed", body=f"Order {o.number} is taking longer than estimated.",
                     key=f"late:{o.id}", order_id=o.id)
    await db.commit()


async def no_shows(db) -> None:
    candidates = (await db.execute(select(Reservation.id, Reservation.tenant_id).where(
        Reservation.status == "confirmed", Reservation.starts_at < now(),
    ))).all()
    for reservation_id, tenant_id in candidates:
        profile = await get_profile(db, tenant_id)
        grace = timedelta(minutes=profile.grace_minutes)
        async with tenant_lock(db, tenant_id):
            reservation = await billing.fresh(db, Reservation, reservation_id)
            if reservation.status == "confirmed" and reservation.starts_at + grace <= now():
                order, _ = await lifecycle._pair(db, None, reservation_id)
                await lifecycle.cancel_booking(
                    db, order, reservation, cause="no_show", reason="Did not arrive",
                    actor_type="system", actor_id=None,
                )
            await db.commit()


async def _send_push(messages: list[dict]) -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(PUSH_URL, json=messages)
        response.raise_for_status()
        return response.json()["data"]


async def deliver_push(db, send=_send_push) -> None:
    """Retry with backoff. In-app notifications exist whether or not push works."""
    current = now()
    pending = (await db.scalars(select(Notification).where(
        Notification.push_status == "pending",
        (Notification.next_attempt_at.is_(None)) | (Notification.next_attempt_at <= current),
    ).order_by(Notification.id).limit(50))).all()
    for note in pending:
        tokens = (await db.scalars(
            select(PushToken.token).where(PushToken.customer_id == note.customer_id)
        )).all()
        if not tokens:
            note.push_status = "skipped"
            continue
        try:
            results = await send([
                {"to": t, "title": note.title, "body": note.body, "data": note.data} for t in tokens
            ])
        except Exception:
            note.push_attempts += 1
            if note.push_attempts >= MAX_PUSH_ATTEMPTS:
                note.push_status = "failed"
            note.next_attempt_at = current + timedelta(seconds=30 * 2 ** note.push_attempts)
            continue
        for token, result in zip(tokens, results):
            if result.get("details", {}).get("error") == "DeviceNotRegistered":
                await db.execute(delete(PushToken).where(PushToken.token == token))
        note.push_status = "sent"
    await db.commit()


async def sweep(db) -> None:
    for task in (billing.expire_holds, no_shows, reminders, billing.process_refunds):
        try:
            await task(db)
        except HTTPException as error:
            logger.warning("Sweep step %s: %s", task.__name__, error.detail)
            await db.rollback()
        except Exception:
            logger.exception("Sweep step %s failed", task.__name__)
            await db.rollback()
    if settings.push_enabled:
        try:
            await deliver_push(db)
        except Exception:
            logger.exception("Push delivery failed")
            await db.rollback()


async def run_forever() -> None:
    from app import database

    while True:
        try:
            async with database.AsyncSessionLocal() as db:
                await sweep(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Sweeper cycle failed")
        await asyncio.sleep(settings.dining_sweep_seconds)
