"""Owner analytics computed from recorded bookings, orders and payments.

Nothing is estimated or invented: a ratio with no denominator is ``None``. The
demand outlook is a plain same-weekday average, labelled as a baseline, and only
appears once there is enough history.
"""

from collections import Counter, defaultdict
from datetime import date, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AppOrder, AuditLog, OpeningHours, Payment, PickupAttempt, Refund, Reservation, RestaurantTable,
)
from .common import get_profile, local_date, local_to_utc, money, zone

PAID_STATES = ("paid", "refund_pending", "refunded", "partially_refunded")
BASELINE_MIN_DAYS = 28


def ratio(part, whole):
    return round(part / whole, 4) if whole else None


def average(values, digits=1):
    return round(sum(values) / len(values), digits) if values else None


def meal_period(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 23:
        return "dinner"
    return "late night"


def minutes(later, earlier):
    # Inherited audit columns come back without a zone on SQLite; they are UTC.
    later, earlier = (m if m.tzinfo else m.replace(tzinfo=timezone.utc) for m in (later, earlier))
    return (later - earlier).total_seconds() / 60


async def _rows(db, model, tenant_id, column, start, end):
    return (await db.scalars(select(model).where(
        model.tenant_id == tenant_id, column >= start, column < end
    ).execution_options(populate_existing=True))).all()


async def report(db: AsyncSession, tenant_id: int, start_day: date, end_day: date) -> dict:
    profile = await get_profile(db, tenant_id)
    tz = zone(profile.timezone)
    start = local_to_utc(start_day, 0, profile.timezone)
    end = local_to_utc(end_day, 1440, profile.timezone)
    length = end - start

    payments = (await db.scalars(select(Payment).where(
        Payment.tenant_id == tenant_id, Payment.created_at >= start, Payment.created_at < end,
    ))).all()
    orders = await _rows(db, AppOrder, tenant_id, AppOrder.pickup_at, start, end)
    bookings = await _rows(db, Reservation, tenant_id, Reservation.starts_at, start, end)
    return {
        "range": {"start": start_day, "end": end_day, "timezone": profile.timezone},
        "revenue": await _revenue(db, tenant_id, payments, start, length, tz),
        "reservations": _reservations(bookings, tz),
        "tables": await _tables(db, tenant_id, bookings, orders, start_day, end_day),
        "kitchen": _kitchen(orders, tz),
        "takeaway": await _takeaway(db, tenant_id, orders, start, end),
        "customers": await _customers(db, tenant_id, orders, bookings),
        "outlook": await _outlook(db, tenant_id, profile, end_day),
    }


async def _collected(db, tenant_id, start, end):
    paid = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.tenant_id == tenant_id, Payment.status.in_(PAID_STATES),
        Payment.paid_at >= start, Payment.paid_at < end,
    ))
    refunded = await db.scalar(select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.tenant_id == tenant_id, Refund.status == "processed",
        Refund.processed_at >= start, Refund.processed_at < end,
    ))
    return money(str(paid)), money(str(refunded))


async def _revenue(db, tenant_id, payments, start, length, tz):
    end = start + length
    gross, refunds = await _collected(db, tenant_id, start, end)
    previous_gross, previous_refunds = await _collected(db, tenant_id, start - length, start)
    paid = (await db.scalars(select(Payment).where(
        Payment.tenant_id == tenant_id, Payment.status.in_(PAID_STATES),
        Payment.paid_at >= start, Payment.paid_at < end,
    ))).all()
    order_types = dict((await db.execute(select(AppOrder.id, AppOrder.order_type).where(
        AppOrder.id.in_([p.order_id for p in paid if p.order_id])
    ))).all())
    channel = defaultdict(Decimal)
    periods = defaultdict(Decimal)
    for p in paid:
        channel["reservation"] += p.reservation_amount
        food = p.amount - p.reservation_amount
        if p.order_id:
            channel["advance_dine_in" if order_types[p.order_id] == "dine_in" else "takeaway"] += food
        periods[meal_period(p.paid_at.astimezone(tz).hour)] += p.amount
    net, previous_net = gross - refunds, previous_gross - previous_refunds
    food_orders = [p for p in paid if p.order_id]
    settled = [p for p in payments if p.status in PAID_STATES + ("failed", "expired")]
    return {
        "gross": gross, "refunds": refunds, "net": net,
        "advance_dine_in": money(channel["advance_dine_in"]), "takeaway": money(channel["takeaway"]),
        "reservation": money(channel["reservation"]),
        "average_order_value": money(
            sum((p.amount - p.reservation_amount for p in food_orders), Decimal("0")) / len(food_orders)
        ) if food_orders else None,
        "growth": float(round((net - previous_net) / previous_net, 4)) if previous_net > 0 else None,
        "payment_success_rate": ratio(sum(p.status in PAID_STATES for p in settled), len(settled)),
        "by_meal_period": {k: money(v) for k, v in periods.items()},
    }


def _reservations(bookings, tz):
    online = [b for b in bookings if b.customer_id is not None]
    real = [b for b in online if b.status not in ("pending_payment", "expired")]
    count = Counter(b.status for b in real)
    finished = count["completed"] + count["cancelled"] + count["no_show"]
    hours = Counter(b.starts_at.astimezone(tz).hour for b in real if b.status != "cancelled")
    return {
        "total": len(real),
        "confirmed": count["confirmed"] + count["checked_in"] + count["seated"],
        "completed": count["completed"], "cancelled": count["cancelled"], "no_show": count["no_show"],
        "cancellation_rate": ratio(count["cancelled"], finished),
        "no_show_rate": ratio(count["no_show"], finished),
        "average_party_size": average([b.guests for b in real]),
        "average_days_booked_ahead": average(
            [max(0.0, minutes(b.starts_at, b.created_at) / 1440) for b in real]
        ),
        "conversion_rate": ratio(len(real), len(online)),
        "peak_hours": [{"hour": h, "count": c} for h, c in hours.most_common(5)],
    }


async def _tables(db, tenant_id, bookings, orders, start_day, end_day):
    tables = (await db.scalars(select(RestaurantTable).where(
        RestaurantTable.tenant_id == tenant_id, RestaurantTable.is_active.is_(True)
    ))).all()
    hours = (await db.scalars(select(OpeningHours).where(
        OpeningHours.tenant_id == tenant_id, OpeningHours.kind == "dining"
    ))).all()
    open_minutes = 0
    day = start_day
    while day <= end_day:
        open_minutes += sum(h.close_minute - h.open_minute for h in hours if h.weekday == day.weekday())
        day += timedelta(days=1)
    stays = [
        (b, minutes(b.completed_at, b.seated_at))
        for b in bookings if b.seated_at and b.completed_at
    ]
    used = sum(d for _, d in stays)
    seats = sum(t.seats for t in tables)
    food = {o.reservation_id: o.subtotal for o in orders if o.status == "completed" and o.reservation_id}
    by_table = defaultdict(Decimal)
    for b in bookings:
        if b.id in food:
            by_table[b.table_id] += food[b.id]
    total_food = sum(by_table.values(), Decimal("0"))
    return {
        "tables": len(tables), "seats": seats,
        "utilisation_rate": ratio(used, open_minutes * len(tables)),
        "average_occupancy_minutes": average([d for _, d in stays]),
        "turnover_per_table_per_day": (
            round(len(stays) / (len(tables) * ((end_day - start_day).days + 1)), 2) if tables else None
        ),
        "app_food_revenue_per_table": money(total_food / len(tables)) if tables else None,
        "app_food_revenue_per_seat": money(total_food / seats) if seats else None,
        "by_table": [
            {"code": t.code, "seats": t.seats, "bookings": sum(b.table_id == t.id for b, _ in stays),
             "app_food_revenue": money(by_table[t.id])} for t in tables
        ],
    }


def _kitchen(orders, tz):
    cooked = [o for o in orders if o.preparing_at and o.ready_at]
    actual = [minutes(o.ready_at, o.preparing_at) for o in cooked]
    fulfilled = [o for o in orders if o.ready_at]
    items, dine_in = Counter(), 0
    for o in orders:
        if o.status in ("confirmed", "preparing", "ready", "completed"):
            dine_in += o.order_type == "dine_in"
            for i in o.items:
                items[i.name] += i.quantity
    hours = Counter(o.pickup_at.astimezone(tz).hour for o in orders if o.status not in ("pending_payment", "expired", "cancelled"))
    return {
        "average_preparation_minutes": average(actual),
        "average_estimated_minutes": average([o.prep_minutes for o in cooked]),
        "delay_rate": ratio(sum(minutes(o.ready_at, o.pickup_at) > 5 for o in fulfilled), len(fulfilled)),
        "orders_prepared": len(fulfilled),
        "average_items_per_order": average([sum(i.quantity for i in o.items) for o in fulfilled]),
        "peak_hours": [{"hour": h, "count": c} for h, c in hours.most_common(5)],
        "top_items": [{"name": n, "quantity": q} for n, q in items.most_common(10)],
    }


async def _takeaway(db, tenant_id, orders, start, end):
    takeaway = [o for o in orders if o.order_type == "takeaway" and o.status not in ("pending_payment", "expired")]
    collected = [o for o in takeaway if o.status == "completed" and o.ready_at]
    waits = [minutes(o.completed_at, o.ready_at) for o in collected]
    on_time = sum(minutes(o.completed_at, o.pickup_at) <= 15 for o in collected)
    failed = await db.scalar(select(func.count(PickupAttempt.id)).where(
        PickupAttempt.tenant_id == tenant_id, PickupAttempt.succeeded.is_(False),
        PickupAttempt.at >= start, PickupAttempt.at < end,
    ))
    anomalies = (await db.execute(select(AuditLog.action, func.count(AuditLog.id)).where(
        AuditLog.tenant_id == tenant_id, AuditLog.created_at >= start, AuditLog.created_at < end,
        AuditLog.action.in_(("pickup_locked", "pickup_abuse_blocked", "pickup_recovered")),
    ).group_by(AuditLog.action))).all()
    return {
        "total": len(takeaway), "completed": len(collected),
        "average_wait_after_ready_minutes": average(waits),
        "on_time_pickup_rate": ratio(on_time, len(collected)),
        "late_pickups": len(collected) - on_time,
        "failed_code_attempts": failed,
        "code_rotations": sum(o.otp_rotations for o in takeaway),
        "anomalies": dict(anomalies),
    }


async def _customers(db, tenant_id, orders, bookings):
    active = {o.customer_id for o in orders if o.status == "completed"}
    active |= {b.customer_id for b in bookings if b.customer_id and b.status == "completed"}
    spend = dict((await db.execute(select(Payment.customer_id, func.sum(Payment.amount)).where(
        Payment.tenant_id == tenant_id, Payment.status == "paid"
    ).group_by(Payment.customer_id))).all())
    lifetime = dict((await db.execute(select(AppOrder.customer_id, func.count(AppOrder.id)).where(
        AppOrder.tenant_id == tenant_id, AppOrder.status == "completed"
    ).group_by(AppOrder.customer_id))).all())
    returning = sum(lifetime.get(c, 0) > 1 for c in active)
    values = [Decimal(str(v)) for v in spend.values()]
    preference = Counter(o.order_type for o in orders if o.status == "completed")
    return {
        "active": len(active), "returning": returning, "new": len(active) - returning,
        "retention_rate": ratio(returning, len(active)),
        "average_lifetime_value": money(sum(values, Decimal("0")) / len(values)) if values else None,
        "bookings_per_customer": average(
            [c for c in Counter(b.customer_id for b in bookings if b.customer_id).values()]
        ),
        "order_type_preference": dict(preference),
    }


async def _outlook(db, tenant_id, profile, end_day):
    """Next seven days: mean of the same weekday over the last four weeks."""
    start_day = end_day - timedelta(days=BASELINE_MIN_DAYS - 1)
    start = local_to_utc(start_day, 0, profile.timezone)
    end = local_to_utc(end_day, 1440, profile.timezone)
    first = await db.scalar(select(func.min(AppOrder.pickup_at)).where(
        AppOrder.tenant_id == tenant_id, AppOrder.status == "completed"
    ))
    if first is None or local_date(first, profile.timezone) > start_day:
        return {"available": False, "reason": f"Needs {BASELINE_MIN_DAYS} days of completed app orders."}
    orders = await _rows(db, AppOrder, tenant_id, AppOrder.pickup_at, start, end)
    per_day = Counter(local_date(o.pickup_at, profile.timezone) for o in orders if o.status == "completed")
    days = []
    for offset in range(1, 8):
        day = end_day + timedelta(days=offset)
        history = [per_day[day - timedelta(weeks=w)] for w in range(1, 5)]
        days.append({"date": day, "expected_orders": average(history), "low": min(history), "high": max(history)})
    return {"available": True, "method": "Baseline: same weekday, last 4 weeks. Not a model prediction.", "days": days}
