"""Shared helpers: clock, restaurant time, booking locks, audit and notifications."""

import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Notification, RestaurantProfile, Tenant

_locks: dict[tuple[int, int], asyncio.Lock] = {}


def now() -> datetime:
    return datetime.now(timezone.utc)


def money(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise HTTPException(422, f"Unknown timezone: {name}") from error


def local_to_utc(day: date, minute: int, tz_name: str) -> datetime:
    """Restaurant wall-clock (minutes from midnight, may exceed 1440) to UTC."""
    local = datetime.combine(day, time(0), tzinfo=zone(tz_name)) + timedelta(minutes=minute)
    return local.astimezone(timezone.utc)


def local_date(moment: datetime, tz_name: str) -> date:
    return moment.astimezone(zone(tz_name)).date()


def require_aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise HTTPException(422, "Times must include a timezone offset")
    return moment.astimezone(timezone.utc)


async def get_profile(db: AsyncSession, tenant_id: int, published: bool = False) -> RestaurantProfile:
    profile = await db.scalar(
        select(RestaurantProfile)
        .where(RestaurantProfile.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    if profile is None or (published and not profile.is_published):
        raise HTTPException(404, "Restaurant not found")
    return profile


async def restaurant_name(db: AsyncSession, tenant_id: int) -> str:
    return await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id)) or "Restaurant"


@asynccontextmanager
async def tenant_lock(db: AsyncSession, tenant_id: int):
    """Serialise capacity and state changes for one restaurant.

    The asyncio lock covers this process; the row update takes a database lock
    that holds across API workers until the caller commits. Callers must commit
    inside the block. Anything left uncommitted is rolled back.
    """
    key = (id(asyncio.get_running_loop()), tenant_id)
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        try:
            await db.execute(
                update(RestaurantProfile)
                .where(RestaurantProfile.tenant_id == tenant_id)
                .values(lock_version=RestaurantProfile.lock_version + 1)
            )
            # Callers re-read contended rows with populate_existing inside the lock.
            yield
        except BaseException:
            await db.rollback()
            raise


def audit(db, tenant_id, actor_type, actor_id, action, entity, entity_id=None, **details):
    db.add(AuditLog(
        tenant_id=tenant_id, actor_type=actor_type, actor_id=actor_id, action=action,
        entity=entity, entity_id=entity_id, details=details,
    ))


async def notify(db, *, customer_id, tenant_id, kind, title, body, key, **data) -> None:
    """Queue an in-app (and push) notification once per ``key``. Never put codes here."""
    if customer_id is None:
        return
    if await db.scalar(select(Notification.id).where(Notification.dedupe_key == key)):
        return
    db.add(Notification(
        customer_id=customer_id, tenant_id=tenant_id, kind=kind, title=title,
        body=body, dedupe_key=key, data=data,
    ))
    await db.flush()
