"""Restaurant staff operations for app orders, reservations and tables."""

from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_manager, get_current_owner, get_current_user, role_required
from app.database import get_db
from app.models import (
    AppOrder, AuditLog, CustomerAccount, Reservation, RestaurantTable, User,
)
from app.services.dining import availability, billing, lifecycle, pickup, views
from app.services.dining.common import (
    audit, get_profile, local_date, local_to_utc, now, tenant_lock,
)

router = APIRouter(prefix="/desk", tags=["restaurant-desk"])
_FRONT = role_required(*lifecycle.FRONT_ROLES)

ORDER_VIEWS = {
    "active": ("confirmed", "preparing", "ready"),
    "new": ("confirmed",), "preparing": ("preparing",), "ready": ("ready",),
    "completed": ("completed",), "cancelled": ("cancelled",),
    "all": ("confirmed", "preparing", "ready", "completed", "cancelled"),
}
# Kitchen accounts see what to cook, not money or payment data.
MONEY_KEYS = ("subtotal", "tax", "fees", "total", "payment")


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(max_length=20)
    reason: str = Field(default="", max_length=200)


class Delay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minutes: int = Field(ge=1, le=240)


class Code(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^\d{6}$")


class Recovery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=200)


class WalkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table_id: int
    guests: int = Field(ge=1, le=100)
    guest_name: str = Field(default="Walk-in", max_length=80)


def _redact(user: User, data: dict) -> dict:
    if user.role.value == "chef":
        for key in MONEY_KEYS:
            data.pop(key, None)
        for item in data.get("items", []):
            item.pop("unit_price", None)
    elif data.get("payment"):
        data["payment"].pop("checkout_url", None)
    return data


@router.get("/orders")
async def orders(
    view: Literal["active", "new", "preparing", "ready", "completed", "cancelled", "all"] = "active",
    q: str = Query(default="", max_length=40),
    delayed: bool = False,
    limit: int = Query(default=100, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(AppOrder).join(CustomerAccount, CustomerAccount.id == AppOrder.customer_id).where(
        AppOrder.tenant_id == user.tenant_id, AppOrder.status.in_(ORDER_VIEWS[view])
    ).execution_options(populate_existing=True)
    if q:
        query = query.where(or_(AppOrder.number.icontains(q, autoescape=True),
                                CustomerAccount.name.icontains(q, autoescape=True)))
    newest_first = view in ("completed", "cancelled", "all")
    query = query.order_by(AppOrder.prep_start_at.desc() if newest_first else AppOrder.prep_start_at, AppOrder.id)
    rows = (await db.scalars(query.limit(limit))).all()
    result = [_redact(user, await views.order_view(db, o, staff=True)) for o in rows]
    return [o for o in result if o["delayed"]] if delayed else result


@router.post("/orders/{order_id}/action")
async def order_action(order_id: int, body: Action, user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    role_holder = User(id=user.id, role=user.role, tenant_id=user.tenant_id)
    order = await lifecycle.order_action(db, role_holder, order_id, body.action, body.reason)
    return _redact(role_holder, await views.order_view(db, order, staff=True))


@router.post("/orders/{order_id}/delay")
async def delay(order_id: int, body: Delay, user: User = Depends(role_required(*lifecycle.KITCHEN_ROLES)),
                db: AsyncSession = Depends(get_db)):
    role_holder = User(id=user.id, role=user.role, tenant_id=user.tenant_id)
    order = await lifecycle.delay_order(db, role_holder, order_id, body.minutes)
    return _redact(role_holder, await views.order_view(db, order, staff=True))


@router.post("/orders/{order_id}/verify-pickup")
async def verify_pickup(order_id: int, body: Code, user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db)):
    outcome = await pickup.verify(db, user, order_id, body.code)
    content = {
        "verified": outcome.verified, "detail": outcome.message,
        "attempts_remaining": outcome.attempts_remaining, "code_replaced": outcome.code_replaced,
        "locked": outcome.locked,
    }
    return JSONResponse(content, status_code=outcome.status_code)


@router.post("/orders/{order_id}/recover-pickup")
async def recover_pickup(order_id: int, body: Recovery, user: User = Depends(get_current_owner),
                         db: AsyncSession = Depends(get_db)):
    await pickup.recover(db, user, order_id, body.reason.strip())
    return {"detail": "A new code was sent to the customer's app."}


async def _day_bounds(db, tenant_id: int, day: Optional[date]):
    profile = await get_profile(db, tenant_id)
    day = day or local_date(now(), profile.timezone)
    return profile, day, local_to_utc(day, 0, profile.timezone), local_to_utc(day, 1440, profile.timezone)


@router.get("/reservations")
async def reservations(
    day: Optional[date] = None, days: int = Query(default=1, ge=1, le=62),
    user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db),
):
    profile, day, start, _ = await _day_bounds(db, user.tenant_id, day)
    end = local_to_utc(day + timedelta(days=days - 1), 1440, profile.timezone)
    rows = (await db.scalars(select(Reservation).where(
        Reservation.tenant_id == user.tenant_id, Reservation.starts_at >= start, Reservation.starts_at < end,
        Reservation.status.notin_(("pending_payment", "expired")),
    ).order_by(Reservation.starts_at).execution_options(populate_existing=True))).all()
    result = []
    for row in rows:
        data = await views.reservation_view(db, row, staff=True)
        if data["payment"]:
            data["payment"].pop("checkout_url", None)
        result.append(data)
    return result


@router.post("/reservations/{reservation_id}/action")
async def reservation_action(reservation_id: int, body: Action, user: User = Depends(_FRONT),
                             db: AsyncSession = Depends(get_db)):
    reservation = await lifecycle.reservation_action(db, user, reservation_id, body.action, body.reason)
    return await views.reservation_view(db, reservation, staff=True)


@router.post("/walk-ins", status_code=201)
async def seat_walk_in(body: WalkIn, user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db)):
    """Mark a table occupied so online availability stays truthful."""
    staff_id, tenant_id = user.id, user.tenant_id
    await get_profile(db, tenant_id)
    async with tenant_lock(db, tenant_id):
        profile = await get_profile(db, tenant_id)
        start = now()
        free = await availability.free_tables(db, profile, start, body.guests, walk_in=True)
        table = next((t for t in free if t.id == body.table_id), None)
        if table is None:
            raise HTTPException(409, "That table is not free for this party (check upcoming bookings)")
        end, blocked_until = availability.table_window(profile, table, start)
        from app.services.dining.checkout import _reference

        row = Reservation(
            tenant_id=tenant_id, reference=_reference("W"), table_id=table.id, guest_name=body.guest_name,
            guests=body.guests, starts_at=start, ends_at=end, blocked_until=blocked_until, status="seated",
            checked_in_at=start, seated_at=start,
        )
        db.add(row)
        await db.flush()
        audit(db, tenant_id, "staff", staff_id, "walk_in_seated", "reservation", row.id)
        data = await views.reservation_view(db, row, staff=True)
        await db.commit()
    return data


@router.get("/floor")
async def floor(user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db)):
    """Current state of every table and its next bookings today."""
    profile, _, start, end = await _day_bounds(db, user.tenant_id, None)
    tables = (await db.scalars(select(RestaurantTable).where(RestaurantTable.tenant_id == user.tenant_id)
                               .order_by(RestaurantTable.section, RestaurantTable.code))).all()
    bookings = (await db.scalars(availability.blocking_reservations(user.tenant_id).where(
        or_(Reservation.status == "seated", Reservation.starts_at >= start - timedelta(hours=12)),
        Reservation.starts_at < end,
    ).order_by(Reservation.starts_at))).all()
    current = now()
    result = []
    for t in tables:
        mine = [r for r in bookings if r.table_id == t.id and (r.status == "seated" or r.blocked_until > current)]
        if not t.is_active or t.under_maintenance:
            state = "unavailable"
        elif any(r.status == "seated" for r in mine):
            state = "occupied"
        elif any(r.starts_at - timedelta(minutes=30) <= current < r.blocked_until for r in mine):
            state = "reserved"
        else:
            state = "available"
        result.append({
            "id": t.id, "code": t.code, "name": t.name, "seats": t.seats, "section": t.section,
            "is_outdoor": t.is_outdoor, "state": state,
            "schedule": [{"id": r.id, "reference": r.reference, "starts_at": r.starts_at,
                          "guests": r.guests, "status": r.status} for r in mine],
        })
    return result


@router.get("/activity")
async def activity(limit: int = Query(default=100, ge=1, le=200), user: User = Depends(get_current_manager),
                   db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(AuditLog).where(AuditLog.tenant_id == user.tenant_id)
                             .order_by(AuditLog.id.desc()).limit(limit))).all()
    emails = dict((await db.execute(select(User.id, User.email).where(User.tenant_id == user.tenant_id))).all())
    return [
        {"id": r.id, "at": r.created_at, "actor": emails.get(r.actor_id) if r.actor_type == "staff" else r.actor_type,
         "action": r.action, "entity": r.entity, "entity_id": r.entity_id, "details": r.details}
        for r in rows
    ]
