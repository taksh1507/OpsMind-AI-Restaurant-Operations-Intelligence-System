"""Response shapes. Pickup codes are never part of any of them."""

from datetime import timedelta

from sqlalchemy import select

from app.models import CustomerAccount, RestaurantTable
from . import billing
from .common import now, restaurant_name

STEPS = ["payment", "confirmed", "scheduled", "preparing", "ready", "completed"]


def payment_view(payment) -> dict | None:
    if payment is None:
        return None
    return {
        "id": payment.id, "status": payment.status, "amount": payment.amount,
        "currency": payment.currency, "receipt_number": payment.receipt_number,
        "checkout_url": payment.checkout_url if payment.status == "created" else None,
        "expires_at": payment.expires_at, "paid_at": payment.paid_at,
    }


def reservation_status(reservation, payment=None) -> str:
    """Stored state plus the derived "arriving soon" and refund states."""
    if reservation.status == "confirmed" and reservation.starts_at - now() <= timedelta(hours=1):
        return "arriving_soon"
    if reservation.status in ("cancelled", "no_show", "expired") and payment is not None:
        if payment.status in ("refund_pending", "refunded"):
            return payment.status
    return reservation.status


async def reservation_view(db, reservation, *, payment=None, staff: bool = False) -> dict:
    payment = payment or await billing.payment_for(db, reservation_id=reservation.id)
    table = await db.get(RestaurantTable, reservation.table_id)
    data = {
        "id": reservation.id, "reference": reservation.reference, "tenant_id": reservation.tenant_id,
        "restaurant_name": await restaurant_name(db, reservation.tenant_id),
        "status": reservation_status(reservation, payment), "state": reservation.status,
        "guests": reservation.guests, "starts_at": reservation.starts_at, "ends_at": reservation.ends_at,
        "table": {"code": table.code, "name": table.name, "section": table.section, "seats": table.seats},
        "fee": reservation.fee, "notes": reservation.notes,
        "checked_in_at": reservation.checked_in_at, "seated_at": reservation.seated_at,
        "completed_at": reservation.completed_at, "cancel_reason": reservation.cancel_reason,
        "payment": payment_view(payment),
    }
    if staff:
        data["guest_name"] = reservation.guest_name
        data["walk_in"] = reservation.customer_id is None
    return data


def estimate_ready_at(order):
    return order.pickup_at + timedelta(minutes=order.delay_minutes)


async def order_view(db, order, *, payment=None, staff: bool = False) -> dict:
    payment = payment or await billing.payment_for(db, order_id=order.id)
    ready_at = estimate_ready_at(order)
    current = now()
    delayed = order.status in ("confirmed", "preparing") and (order.delay_minutes > 0 or current > order.pickup_at)
    status = order.status
    if status == "confirmed" and current < order.prep_start_at:
        status = "scheduled"
    data = {
        "id": order.id, "number": order.number, "tenant_id": order.tenant_id,
        "restaurant_name": await restaurant_name(db, order.tenant_id),
        "order_type": order.order_type, "status": status, "state": order.status,
        "reservation_id": order.reservation_id,
        "scheduled_for": order.pickup_at, "estimated_ready_at": ready_at,
        "prep_start_at": order.prep_start_at, "prep_minutes": order.prep_minutes,
        "remaining_minutes": (
            max(0, int((ready_at - current).total_seconds() // 60))
            if order.status in ("confirmed", "preparing") else None
        ),
        "delayed": delayed, "delay_minutes": order.delay_minutes,
        "items": [
            {"name": i.name, "quantity": i.quantity, "unit_price": i.unit_price,
             "options": [o["name"] for o in i.options], "instructions": i.instructions,
             "menu_item_id": i.menu_item_id}
            for i in order.items
        ],
        "subtotal": order.subtotal, "tax": order.tax, "fees": order.fees, "total": order.total,
        "notes": order.notes, "cancel_reason": order.cancel_reason,
        "timeline": [{"status": e.status, "at": e.at} for e in order.events],
        "payment": payment_view(payment),
        "created_at": order.created_at,
    }
    if staff:
        account = await db.get(CustomerAccount, order.customer_id)
        data["customer_name"] = account.name
        data["pickup_locked"] = order.otp_locked
        data["failed_pickup_attempts"] = order.otp_failures
        if order.reservation_id:
            from app.models import Reservation
            reservation = await db.scalar(select(Reservation).where(Reservation.id == order.reservation_id))
            data["reservation_status"] = reservation.status
    return data
