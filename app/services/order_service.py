"""Order lifecycle: token/OTP issue, kitchen status moves, handover, invoice.

Statuses: new -> preparing -> ready -> completed.
Takeaway orders are handed over only with the customer's OTP; dine-in orders are
simply marked served. The OTP is never returned by kitchen/list endpoints.
"""

import secrets
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import MenuItem, OrderEvent, Sale, SaleItem, Tenant
from app.models.user import User, UserRole

ACTIVE = ("new", "preparing", "ready")
KITCHEN_MOVES = {"new": "preparing", "preparing": "ready"}
MAX_OTP_ATTEMPTS = 5


async def start_order(
    db: AsyncSession,
    sale: Sale,
    order_type: str,
    table_number: Optional[str],
    customer_name: Optional[str],
) -> None:
    """Stamp a new sale as a live order: token, tracking code and (takeaway) OTP."""
    sale.order_type = order_type
    sale.order_status = "new"
    sale.table_number = table_number if order_type == "dine_in" else None
    sale.customer_name = (customer_name or "").strip() or None
    sale.tracking_code = secrets.token_urlsafe(16)
    if order_type == "takeaway":
        sale.pickup_otp = f"{secrets.randbelow(10000):04d}"
    in_use = set(
        (
            await db.execute(
                select(Sale.token).where(
                    Sale.tenant_id == sale.tenant_id, Sale.order_status.in_(ACTIVE)
                )
            )
        ).scalars()
    )
    for _ in range(50):
        candidate = f"T-{secrets.randbelow(10000):04d}"
        if candidate not in in_use:
            sale.token = candidate
            return
    raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Too many open orders; try again")


async def _load(db: AsyncSession, tenant_id: int, sale_id: int) -> Sale:
    sale = (
        await db.execute(
            select(Sale)
            .where(Sale.id == sale_id, Sale.tenant_id == tenant_id)
            .options(selectinload(Sale.sale_items), selectinload(Sale.events))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sale is None or sale.order_status is None:
        raise HTTPException(404, "Order not found")
    return sale


def _event(sale: Sale, user: User, status_value: str, db: AsyncSession) -> None:
    db.add(OrderEvent(tenant_id=sale.tenant_id, sale_id=sale.id, status=status_value, changed_by=user.id))


async def kitchen_move(db: AsyncSession, user: User, sale_id: int, new_status: str) -> Sale:
    """Chef/manager/owner: new -> preparing -> ready (one step at a time)."""
    sale = await _load(db, user.tenant_id, sale_id)
    if KITCHEN_MOVES.get(sale.order_status) != new_status:
        raise HTTPException(409, f"Order is {sale.order_status}; it cannot move to {new_status}")
    sale.order_status = new_status
    _event(sale, user, new_status, db)
    await db.commit()
    return sale


async def hand_over(db: AsyncSession, user: User, sale_id: int, otp: Optional[str]) -> Sale:
    """Mark a ready order completed. Takeaway needs the customer's OTP."""
    sale = await _load(db, user.tenant_id, sale_id)
    if sale.order_status != "ready":
        raise HTTPException(409, f"Order is {sale.order_status}; only ready orders can be handed over")
    if sale.order_type == "takeaway":
        manager = user.role in (UserRole.OWNER, UserRole.MANAGER)
        locked = sale.otp_attempts >= MAX_OTP_ATTEMPTS
        if locked and not manager:
            raise HTTPException(423, "Too many wrong OTPs. Ask a manager to hand this order over.")
        if not (locked and manager):
            if not otp or not secrets.compare_digest(str(otp).strip(), sale.pickup_otp or ""):
                sale.otp_attempts += 1
                await db.commit()
                raise HTTPException(403, "Incorrect OTP")
    sale.order_status = "completed"
    _event(sale, user, "completed", db)
    await db.commit()
    return sale


async def active_board(db: AsyncSession, tenant_id: int) -> list[dict]:
    """Open orders, oldest first, with item names only (no money, no OTP)."""
    sales = (
        await db.execute(
            select(Sale)
            .where(Sale.tenant_id == tenant_id, Sale.order_status.in_(ACTIVE))
            .options(selectinload(Sale.sale_items))
            .order_by(Sale.timestamp, Sale.id)
        )
    ).scalars().all()
    names = await _menu_names(db, tenant_id, sales)
    return [
        {
            "id": s.id,
            "token": s.token,
            "order_type": s.order_type,
            "table_number": s.table_number,
            "customer_name": s.customer_name,
            "status": s.order_status,
            "placed_at": s.timestamp,
            "items": [{"name": names.get(i.menu_item_id, "Item"), "quantity": i.quantity} for i in s.sale_items],
        }
        for s in sales
    ]


async def _menu_names(db: AsyncSession, tenant_id: int, sales: list[Sale]) -> dict[int, str]:
    ids = {i.menu_item_id for s in sales for i in s.sale_items}
    if not ids:
        return {}
    rows = await db.execute(select(MenuItem.id, MenuItem.name).where(MenuItem.tenant_id == tenant_id, MenuItem.id.in_(ids)))
    return {r.id: r.name for r in rows}


async def invoice_for(db: AsyncSession, tenant_id: int, sale: Sale) -> dict:
    names = await _menu_names(db, tenant_id, [sale])
    tenant_name = (await db.execute(select(Tenant.name).where(Tenant.id == tenant_id))).scalar_one()
    lines = [
        {
            "name": names.get(i.menu_item_id, "Item"),
            "quantity": i.quantity,
            "unit_price": i.unit_price_at_sale,
            "line_total": i.unit_price_at_sale * i.quantity,
        }
        for i in sale.sale_items
    ]
    subtotal = sale.total_amount
    rate = (sale.tax_amount / subtotal * 100).quantize(Decimal("0.1")) if subtotal else Decimal("0")
    return {
        "invoice_number": sale.invoice_number,
        "restaurant_name": tenant_name,
        "issued_at": sale.timestamp,
        "order_type": sale.order_type,
        "table_number": sale.table_number,
        "token": sale.token,
        "customer_name": sale.customer_name,
        "payment_method": sale.payment_method.value if hasattr(sale.payment_method, "value") else sale.payment_method,
        "items": lines,
        "subtotal": subtotal,
        "tax_amount": sale.tax_amount,
        "tax_rate_percent": rate,
        "total": subtotal + sale.tax_amount,
    }


async def get_sale_with_items(db: AsyncSession, tenant_id: int, sale_id: int) -> Sale:
    sale = (
        await db.execute(
            select(Sale).where(Sale.id == sale_id, Sale.tenant_id == tenant_id).options(selectinload(Sale.sale_items), selectinload(Sale.events))
        )
    ).scalar_one_or_none()
    if sale is None:
        raise HTTPException(404, "Order not found")
    return sale


async def public_view(db: AsyncSession, tracking_code: str) -> dict:
    """What the customer sees from their tracking link. OTP only while it is needed."""
    sale = (
        await db.execute(
            select(Sale).where(Sale.tracking_code == tracking_code).options(selectinload(Sale.sale_items), selectinload(Sale.events))
        )
    ).scalar_one_or_none()
    if sale is None:
        raise HTTPException(404, "Order not found")
    invoice = await invoice_for(db, sale.tenant_id, sale)
    show_otp = sale.order_type == "takeaway" and sale.order_status in ACTIVE
    return {
        "token": sale.token,
        "restaurant_name": invoice["restaurant_name"],
        "order_type": sale.order_type,
        "table_number": sale.table_number,
        "customer_name": sale.customer_name,
        "status": sale.order_status,
        "pickup_otp": sale.pickup_otp if show_otp else None,
        "timeline": [{"status": e.status, "at": e.created_at} for e in sale.events],
        "invoice": invoice,
    }
