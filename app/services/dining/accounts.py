"""Customer account deletion.

Personal data is erased. Orders, payments and sales stay as accounting records,
no longer linked to a name or email.
"""

import secrets

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models import (
    AppOrder, AppOrderItem, Customer, CustomerAccount, CustomerCode, CustomerSession,
    Notification, PushToken, Reservation, Review, Sale,
)

REMOVED = "Deleted customer"
CLOSED_ORDERS = ("completed", "cancelled", "expired")
CLOSED_RESERVATIONS = ("completed", "cancelled", "expired", "no_show")


async def delete_account(db: AsyncSession, account: CustomerAccount) -> None:
    """Erase one customer's personal data and commit."""
    owner = account.id
    open_order = await db.scalar(select(AppOrder.id).where(
        AppOrder.customer_id == owner, AppOrder.status.not_in(CLOSED_ORDERS)).limit(1))
    open_booking = await db.scalar(select(Reservation.id).where(
        Reservation.customer_id == owner, Reservation.status.not_in(CLOSED_RESERVATIONS)).limit(1))
    if open_order or open_booking:
        raise HTTPException(409, "You have an active order or booking. Cancel it or wait until it is complete.")

    orders = (await db.execute(
        select(AppOrder.id, AppOrder.tenant_id).where(AppOrder.customer_id == owner))).all()
    for order_id, tenant_id in orders:
        await db.execute(delete(Review).where(Review.tenant_id == tenant_id, Review.source == f"app:{order_id}"))
    if orders:
        await db.execute(update(AppOrderItem).where(AppOrderItem.order_id.in_([o.id for o in orders]))
                         .values(instructions=""))
    await db.execute(update(AppOrder).where(AppOrder.customer_id == owner).values(notes=""))
    await db.execute(update(Reservation).where(Reservation.customer_id == owner)
                     .values(guest_name=REMOVED, notes=""))

    # Each restaurant's own profile of this person, matched by email.
    profiles = (await db.scalars(select(Customer).where(
        func.lower(Customer.email) == account.email.lower()))).all()
    for profile in profiles:
        await db.execute(update(Sale).where(Sale.tenant_id == profile.tenant_id, Sale.customer_id == profile.id)
                         .values(customer_name=REMOVED))
        profile.name, profile.preferences = REMOVED, {}
        profile.email = f"deleted-{owner}-{profile.id}@deleted.invalid"

    for model in (CustomerSession, CustomerCode, Notification, PushToken):
        await db.execute(delete(model).where(model.customer_id == owner))

    account.email = f"deleted-{owner}@deleted.invalid"
    account.name, account.phone, account.preferences = REMOVED, "", {}
    account.hashed_password = hash_password(secrets.token_urlsafe(32))
    account.is_active = account.is_verified = False
    account.token_version += 1
    await db.commit()
