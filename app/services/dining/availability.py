"""Authoritative table, slot and pickup-time availability."""

from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AppOrder, BlockedSlot, OpeningHours, Reservation, RestaurantProfile,
    RestaurantTable, SpecialDay,
)
from .common import local_date, local_to_utc, now

KITCHEN_LOAD = ("pending_payment", "confirmed", "preparing", "ready")


async def periods(db: AsyncSession, profile: RestaurantProfile, day: date, kind: str = "dining"):
    """Service periods on ``day`` as ``(name, open_minute, close_minute)``."""
    special = await db.scalar(
        select(SpecialDay).where(SpecialDay.tenant_id == profile.tenant_id, SpecialDay.day == day)
    )
    if special is not None:
        if special.is_closed or special.open_minute is None:
            return []
        return [(special.note, special.open_minute, special.close_minute)]
    rows = (await db.scalars(
        select(OpeningHours).where(
            OpeningHours.tenant_id == profile.tenant_id,
            OpeningHours.weekday == day.weekday(),
        ).order_by(OpeningHours.open_minute)
    )).all()
    chosen = [r for r in rows if r.kind == kind]
    if not chosen and kind == "kitchen":
        chosen = [r for r in rows if r.kind == "dining"]
    return [(r.name, r.open_minute, r.close_minute) for r in chosen]


def check_window(profile: RestaurantProfile, start: datetime) -> None:
    current = now()
    if start < current + timedelta(minutes=profile.min_advance_minutes):
        raise HTTPException(409, f"Bookings need at least {profile.min_advance_minutes} minutes notice")
    if start > current + timedelta(days=profile.max_advance_days):
        raise HTTPException(409, f"Bookings open {profile.max_advance_days} days in advance")


async def slot_starts(db, profile, day: date) -> list[tuple[str, datetime]]:
    """Configured reservation start times for one local date."""
    result = []
    for name, opens, closes in await periods(db, profile, day):
        minute = opens
        while minute + profile.reservation_duration_minutes <= closes:
            result.append((name, local_to_utc(day, minute, profile.timezone)))
            minute += profile.reservation_slot_minutes
    return result


async def assert_slot(db, profile, start: datetime) -> None:
    day = local_date(start, profile.timezone)
    # A period running past midnight belongs to the previous date.
    for candidate in (day, day - timedelta(days=1)):
        if any(s == start for _, s in await slot_starts(db, profile, candidate)):
            return
    raise HTTPException(409, "That time is not an available slot")


def blocking_reservations(tenant_id: int):
    """Reservations that currently hold a table."""
    return select(Reservation).where(
        Reservation.tenant_id == tenant_id,
        or_(
            Reservation.status.in_(("confirmed", "checked_in", "seated")),
            (Reservation.status == "pending_payment") & (Reservation.hold_expires_at > now()),
        ),
    ).execution_options(populate_existing=True)


def table_window(profile, table, start):
    duration = table.duration_minutes or profile.reservation_duration_minutes
    buffer = table.turnover_buffer_minutes
    buffer = profile.turnover_buffer_minutes if buffer is None else buffer
    end = start + timedelta(minutes=duration)
    return end, end + timedelta(minutes=buffer)


async def free_tables(db, profile, start: datetime, guests: int, *, walk_in: bool = False):
    """Tables that can seat ``guests`` from ``start``, smallest suitable first."""
    query = select(RestaurantTable).where(
        RestaurantTable.tenant_id == profile.tenant_id,
        RestaurantTable.is_active.is_(True),
        RestaurantTable.under_maintenance.is_(False),
        RestaurantTable.seats >= guests,
    ).order_by(RestaurantTable.seats, RestaurantTable.code)
    if not walk_in:
        query = query.where(RestaurantTable.online_bookable.is_(True))
    tables = (await db.scalars(query)).all()
    if not tables:
        return []
    bookings = (await db.scalars(
        blocking_reservations(profile.tenant_id).where(
            Reservation.starts_at < start + timedelta(days=1),
            Reservation.starts_at > start - timedelta(days=1),
        )
    )).all()
    blocks = (await db.scalars(
        select(BlockedSlot).where(
            BlockedSlot.tenant_id == profile.tenant_id, BlockedSlot.ends_at > start,
        )
    )).all()
    if profile.max_reservations_per_slot and not walk_in:
        if sum(r.starts_at == start for r in bookings) >= profile.max_reservations_per_slot:
            return []
    current = now()
    free = []
    for table in tables:
        end, blocked_until = table_window(profile, table, start)
        if any(b.table_id in (None, table.id) and b.starts_at < end and start < b.ends_at for b in blocks):
            continue
        clash = False
        for r in bookings:
            if r.table_id != table.id:
                continue
            until = r.blocked_until
            # A party still seated past its slot keeps the table.
            if r.status == "seated" and until < current:
                until = current + timedelta(minutes=profile.turnover_buffer_minutes)
            if r.starts_at < blocked_until and start < until:
                clash = True
                break
        if not clash:
            free.append(table)
    return free


async def day_availability(db, profile, day: date, guests: int) -> list[dict]:
    current = now()
    earliest = current + timedelta(minutes=profile.min_advance_minutes)
    latest = current + timedelta(days=profile.max_advance_days)
    result = []
    for name, start in await slot_starts(db, profile, day):
        if not earliest <= start <= latest:
            continue
        tables = await free_tables(db, profile, start, guests)
        result.append({
            "starts_at": start,
            "period": name,
            "available": bool(tables),
            "sections": sorted({t.section for t in tables}),
            "tables_left": len(tables),
        })
    return result


async def kitchen_workload(db, tenant_id: int) -> int:
    return await db.scalar(
        select(func.count(AppOrder.id)).where(
            AppOrder.tenant_id == tenant_id, AppOrder.status == "preparing"
        )
    ) or 0


async def estimate_prep_minutes(db, profile, prep_times: list[int], quantity: int) -> int:
    """Estimate, not a promise: longest dish, order size, current queue, set delay."""
    base = max(prep_times, default=15)
    size = min(max(quantity - 1, 0) * 2, 30)
    queue = await kitchen_workload(db, profile.tenant_id) // 3 * 5
    return base + size + queue + profile.extra_delay_minutes


async def assert_pickup_capacity(db, profile, pickup_at: datetime, prep_start: datetime) -> None:
    if profile.ordering_paused_until and profile.ordering_paused_until > now():
        raise HTTPException(409, "The kitchen is not taking new orders right now")
    active = (
        AppOrder.tenant_id == profile.tenant_id,
        AppOrder.status.in_(KITCHEN_LOAD),
        or_(AppOrder.status != "pending_payment", AppOrder.hold_expires_at > now()),
    )
    half = timedelta(minutes=profile.pickup_slot_minutes)
    in_slot = await db.scalar(
        select(func.count(AppOrder.id)).where(
            *active, AppOrder.pickup_at > pickup_at - half, AppOrder.pickup_at < pickup_at + half,
        )
    )
    if in_slot >= profile.max_orders_per_slot:
        raise HTTPException(409, "That pickup time is full. Choose another time.")
    overlapping = await db.scalar(
        select(func.count(AppOrder.id)).where(
            *active, AppOrder.prep_start_at < pickup_at, AppOrder.pickup_at > prep_start,
        )
    )
    if overlapping >= profile.max_concurrent_orders:
        raise HTTPException(409, "The kitchen is at capacity then. Choose another time.")


async def assert_kitchen_open(db, profile, pickup_at: datetime) -> None:
    day = local_date(pickup_at, profile.timezone)
    for candidate in (day, day - timedelta(days=1)):
        for _, opens, closes in await periods(db, profile, candidate, "kitchen"):
            if local_to_utc(candidate, opens, profile.timezone) <= pickup_at <= local_to_utc(candidate, closes, profile.timezone):
                return
    raise HTTPException(409, "The restaurant is closed at that time")


async def pickup_times(db, profile, day: date, prep_minutes: int) -> list[datetime]:
    earliest = now() + timedelta(minutes=prep_minutes)
    result = []
    for _, opens, closes in await periods(db, profile, day, "kitchen"):
        minute = opens
        while minute <= closes:
            moment = local_to_utc(day, minute, profile.timezone)
            minute += profile.pickup_slot_minutes
            if moment < earliest or moment > now() + timedelta(days=profile.max_advance_days):
                continue
            try:
                await assert_pickup_capacity(db, profile, moment, moment - timedelta(minutes=prep_minutes))
            except HTTPException:
                continue
            result.append(moment)
    return result
