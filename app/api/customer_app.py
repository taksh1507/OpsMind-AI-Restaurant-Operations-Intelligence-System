"""Customer-app endpoints: discovery, menu, availability, bookings and orders."""

from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.customer_auth import get_customer
from app.core.rate_limit import limit_subject
from app.database import get_db
from app.models import (
    AppOrder, Category, CustomerAccount, MenuItem, MenuItemDetail, MenuItemOption,
    Notification, Payment, Reservation, RestaurantProfile, Review, Tenant,
)
from app.services.dining import availability, billing, checkout, lifecycle, pickup, views
from app.services.dining.common import get_profile, local_date, now

router = APIRouter(prefix="/app", tags=["customer-app"])


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int = Field(ge=1, le=5)
    comment: str = Field(min_length=1, max_length=1000)


async def _ratings(db, tenant_ids) -> dict:
    rows = await db.execute(
        select(Review.tenant_id, func.avg(Review.rating), func.count(Review.id))
        .where(Review.tenant_id.in_(tenant_ids)).group_by(Review.tenant_id)
    )
    return {tid: {"average": round(float(avg), 1), "count": count} for tid, avg, count in rows}


async def _card(db, profile, name, rating) -> dict:
    current = now()
    today = local_date(current, profile.timezone)
    hours = [
        {"name": n, "open_minute": o, "close_minute": c}
        for n, o, c in await availability.periods(db, profile, today)
    ]
    open_now = False
    try:
        await availability.assert_kitchen_open(db, profile, current)
        open_now = not (profile.ordering_paused_until and profile.ordering_paused_until > current)
    except HTTPException:
        pass
    return {
        "id": profile.tenant_id, "name": name, "description": profile.description,
        "cuisine": profile.cuisine, "address": profile.address, "city": profile.city,
        "phone": profile.phone, "image_url": profile.image_url, "timezone": profile.timezone,
        "rating": rating, "today_hours": hours, "open_now": open_now,
        "methods": {
            "reservation": profile.accepts_reservations,
            "dine_in": profile.accepts_advance_orders,
            "takeaway": profile.accepts_takeaway,
        },
        "reservation_fee": profile.reservation_fee,
    }


@router.get("/restaurants")
async def restaurants(
    q: str = Query(default="", max_length=80),
    cuisine: str = Query(default="", max_length=80),
    city: str = Query(default="", max_length=80),
    method: Optional[str] = Query(default=None, pattern="^(reservation|dine_in|takeaway)$"),
    limit: int = Query(default=30, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    query = select(RestaurantProfile, Tenant.name).join(Tenant, Tenant.id == RestaurantProfile.tenant_id).where(
        RestaurantProfile.is_published.is_(True)
    ).order_by(Tenant.name, Tenant.id)
    if q:
        query = query.where(or_(
            Tenant.name.icontains(q, autoescape=True),
            RestaurantProfile.cuisine.icontains(q, autoescape=True),
            RestaurantProfile.city.icontains(q, autoescape=True),
        ))
    if cuisine:
        query = query.where(RestaurantProfile.cuisine.icontains(cuisine, autoescape=True))
    if city:
        query = query.where(RestaurantProfile.city.icontains(city, autoescape=True))
    if method:
        column = {"reservation": "accepts_reservations", "dine_in": "accepts_advance_orders",
                  "takeaway": "accepts_takeaway"}[method]
        query = query.where(getattr(RestaurantProfile, column).is_(True))
    rows = (await db.execute(query.limit(limit).offset(offset))).all()
    ratings = await _ratings(db, [p.tenant_id for p, _ in rows])
    return [await _card(db, p, name, ratings.get(p.tenant_id)) for p, name in rows]


@router.get("/restaurants/{tenant_id}")
async def restaurant(tenant_id: int, db: AsyncSession = Depends(get_db)):
    profile = await get_profile(db, tenant_id, published=True)
    name = await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id))
    card = await _card(db, profile, name, (await _ratings(db, [tenant_id])).get(tenant_id))
    card["cancellation_policy"] = checkout.cancellation_policy(profile)
    card["max_advance_days"] = profile.max_advance_days
    return card


@router.get("/restaurants/{tenant_id}/menu")
async def menu(tenant_id: int, db: AsyncSession = Depends(get_db)):
    profile = await get_profile(db, tenant_id, published=True)
    rows = (await db.execute(
        select(Category, MenuItem, MenuItemDetail)
        .join(MenuItem, MenuItem.category_id == Category.id)
        .outerjoin(MenuItemDetail, MenuItemDetail.menu_item_id == MenuItem.id)
        .where(Category.tenant_id == tenant_id, MenuItem.tenant_id == tenant_id, Category.is_active.is_(True))
        .order_by(Category.name, MenuItem.name)
    )).all()
    options: dict[int, list] = {}
    for o in (await db.scalars(select(MenuItemOption).where(
        MenuItemOption.tenant_id == tenant_id, MenuItemOption.is_available.is_(True)
    ).order_by(MenuItemOption.group_name, MenuItemOption.id))).all():
        options.setdefault(o.menu_item_id, []).append({
            "id": o.id, "group": o.group_name, "name": o.name, "price": o.price,
            "single_choice": o.single_choice,
        })
    categories: dict[int, dict] = {}
    for category, item, detail in rows:
        entry = categories.setdefault(category.id, {"id": category.id, "name": category.name, "items": []})
        # Cost price is internal and deliberately absent.
        entry["items"].append({
            "id": item.id, "name": item.name, "description": item.description, "price": item.price,
            "available": item.is_available,
            "image_url": detail.image_url if detail else None,
            "dietary": detail.dietary if detail else [],
            "prep_minutes": detail.prep_minutes if detail else 15,
            "takeaway": detail.allow_takeaway if detail else True,
            "dine_in": detail.allow_dine_in if detail else True,
            "options": options.get(item.id, []),
        })
    return {"tax_rate": profile.tax_rate, "categories": list(categories.values())}


@router.get("/restaurants/{tenant_id}/availability")
async def table_availability(
    tenant_id: int, day: date, guests: int = Query(ge=1, le=100), db: AsyncSession = Depends(get_db),
):
    profile = await get_profile(db, tenant_id, published=True)
    if not (profile.accepts_reservations or profile.accepts_advance_orders):
        return {"slots": []}
    return {"slots": await availability.day_availability(db, profile, day, guests)}


@router.get("/restaurants/{tenant_id}/pickup-times")
async def pickup_times(
    tenant_id: int, day: date, prep_minutes: int = Query(default=20, ge=1, le=600),
    db: AsyncSession = Depends(get_db),
):
    profile = await get_profile(db, tenant_id, published=True)
    if not profile.accepts_takeaway:
        return {"times": []}
    return {"times": await availability.pickup_times(db, profile, day, prep_minutes)}


@router.post("/restaurants/{tenant_id}/quote")
async def quote(
    tenant_id: int, body: checkout.BookingRequest,
    customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db),
):
    priced = await checkout.quote(db, tenant_id, body)
    cart = priced.pop("cart")
    priced.pop("profile")
    priced["items"] = cart["lines"] if cart else []
    return priced


@router.post("/restaurants/{tenant_id}/bookings", status_code=201)
async def book(
    tenant_id: int, body: checkout.BookingRequest,
    customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db),
):
    customer_id = customer.id
    await limit_subject("customer-checkout", customer_id)
    order, reservation, payment = await checkout.create_booking(db, customer, tenant_id, body)
    return {
        "order": await views.order_view(db, order, payment=payment) if order else None,
        "reservation": await views.reservation_view(db, reservation, payment=payment) if reservation else None,
        "payment": views.payment_view(payment),
    }


async def _own(db, model, key, customer_id):
    row = await db.scalar(select(model).where(model.id == key, model.customer_id == customer_id)
                          .execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, "Not found")
    return row


@router.get("/orders")
async def orders(customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db),
                 limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    rows = (await db.scalars(select(AppOrder).where(AppOrder.customer_id == customer.id)
                             .order_by(AppOrder.id.desc()).limit(limit).offset(offset))).all()
    return [await views.order_view(db, o) for o in rows]


@router.get("/orders/{order_id}")
async def order_detail(order_id: int, customer: CustomerAccount = Depends(get_customer),
                       db: AsyncSession = Depends(get_db)):
    return await views.order_view(db, await _own(db, AppOrder, order_id, customer.id))


@router.get("/orders/{order_id}/pickup-code")
async def pickup_code(order_id: int, customer: CustomerAccount = Depends(get_customer),
                      db: AsyncSession = Depends(get_db)):
    from fastapi.responses import JSONResponse
    from fastapi.encoders import jsonable_encoder

    result = await pickup.customer_code(db, customer.id, order_id)
    return JSONResponse(jsonable_encoder(result), headers={"Cache-Control": "no-store"})


@router.post("/orders/{order_id}/cancel")
async def cancel_order(order_id: int, customer: CustomerAccount = Depends(get_customer),
                       db: AsyncSession = Depends(get_db)):
    amount = await lifecycle.customer_cancel(db, customer.id, order_id=order_id)
    return {"refund_amount": amount}


@router.get("/reservations")
async def reservations(customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db),
                       limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0)):
    rows = (await db.scalars(select(Reservation).where(Reservation.customer_id == customer.id)
                             .order_by(Reservation.starts_at.desc()).limit(limit).offset(offset))).all()
    return [await views.reservation_view(db, r) for r in rows]


@router.get("/reservations/{reservation_id}")
async def reservation_detail(reservation_id: int, customer: CustomerAccount = Depends(get_customer),
                             db: AsyncSession = Depends(get_db)):
    return await views.reservation_view(db, await _own(db, Reservation, reservation_id, customer.id))


@router.post("/reservations/{reservation_id}/cancel")
async def cancel_reservation(reservation_id: int, customer: CustomerAccount = Depends(get_customer),
                             db: AsyncSession = Depends(get_db)):
    amount = await lifecycle.customer_cancel(db, customer.id, reservation_id=reservation_id)
    return {"refund_amount": amount}


@router.get("/payments/{payment_id}")
async def payment_status(payment_id: int, customer: CustomerAccount = Depends(get_customer),
                         db: AsyncSession = Depends(get_db)):
    """Status as the server knows it; asks the provider if a webhook is missing."""
    payment = await _own(db, Payment, payment_id, customer.id)
    try:
        await billing.reconcile(db, payment)
    except HTTPException:
        pass
    return views.payment_view(await _own(db, Payment, payment_id, customer.id))


@router.post("/orders/{order_id}/rating", status_code=201)
async def rate(order_id: int, body: Rating, customer: CustomerAccount = Depends(get_customer),
               db: AsyncSession = Depends(get_db)):
    order = await _own(db, AppOrder, order_id, customer.id)
    if order.status != "completed":
        raise HTTPException(409, "You can rate an order after it is completed")
    source = f"app:{order.id}"
    if await db.scalar(select(Review.id).where(Review.tenant_id == order.tenant_id, Review.source == source)):
        raise HTTPException(409, "You have already rated this order")
    db.add(Review(tenant_id=order.tenant_id, customer_name=customer.name, rating=body.rating,
                  comment=body.comment.strip(), source=source))
    await db.commit()
    return {"message": "Thank you for your feedback"}


@router.get("/notifications")
async def notifications(customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(Notification).where(Notification.customer_id == customer.id)
                             .order_by(Notification.id.desc()).limit(50))).all()
    unread = await db.scalar(select(func.count(Notification.id)).where(
        Notification.customer_id == customer.id, Notification.read_at.is_(None)
    ))
    return {"unread": unread, "items": [
        {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "data": n.data,
         "created_at": n.created_at, "read": n.read_at is not None}
        for n in rows
    ]}


@router.post("/notifications/read", status_code=204)
async def mark_read(customer: CustomerAccount = Depends(get_customer), db: AsyncSession = Depends(get_db)):
    from sqlalchemy import update

    await db.execute(update(Notification).where(
        Notification.customer_id == customer.id, Notification.read_at.is_(None)
    ).values(read_at=now()))
    await db.commit()
