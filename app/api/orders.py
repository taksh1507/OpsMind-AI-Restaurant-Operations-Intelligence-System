"""Order lifecycle endpoints: kitchen board, status moves, handover, invoice.

- GET  /orders/board              Open orders for the kitchen (all roles)
- POST /orders/{id}/status        preparing | ready  (chef, manager, owner)
- POST /orders/{id}/handover      Mark served / collected (OTP for takeaway)
- GET  /orders/{id}/invoice       The bill, generated in the app (not chef)
- GET  /orders/{id}/slip          Token slip data incl. tracking link + OTP (not chef)
Public (no login): GET /public/track/{code}
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, role_required
from app.core.rate_limit import limit_request
from app.database import get_db
from app.models.user import User, UserRole
from app.services import order_service

router = APIRouter(prefix="/orders", tags=["orders"])
public_router = APIRouter(prefix="/public", tags=["public"])

_KITCHEN = role_required(UserRole.OWNER, UserRole.MANAGER, UserRole.CHEF)
_FRONT = role_required(UserRole.OWNER, UserRole.MANAGER, UserRole.STAFF)


class StatusRequest(BaseModel):
    status: Literal["preparing", "ready"]


class HandoverRequest(BaseModel):
    otp: Optional[str] = Field(default=None, max_length=6)


@router.get("/board")
async def board(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"orders": await order_service.active_board(db, user.tenant_id)}


@router.post("/{sale_id}/status")
async def move_status(
    sale_id: int,
    body: StatusRequest,
    user: User = Depends(_KITCHEN),
    db: AsyncSession = Depends(get_db),
):
    sale = await order_service.kitchen_move(db, user, sale_id, body.status)
    return {"id": sale.id, "status": sale.order_status}


@router.post("/{sale_id}/handover")
async def handover(
    sale_id: int,
    body: HandoverRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await limit_request(request, "otp-check", f"{user.id}")
    sale = await order_service.hand_over(db, user, sale_id, body.otp)
    return {"id": sale.id, "status": sale.order_status}


@router.get("/{sale_id}/invoice")
async def invoice(sale_id: int, user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db)):
    sale = await order_service.get_sale_with_items(db, user.tenant_id, sale_id)
    return await order_service.invoice_for(db, user.tenant_id, sale)


@router.get("/{sale_id}/slip")
async def slip(sale_id: int, user: User = Depends(_FRONT), db: AsyncSession = Depends(get_db)):
    sale = await order_service.get_sale_with_items(db, user.tenant_id, sale_id)
    if not sale.tracking_code:
        raise HTTPException(404, "This sale has no live order")
    return {
        "token": sale.token,
        "order_type": sale.order_type,
        "customer_name": sale.customer_name,
        "table_number": sale.table_number,
        "tracking_path": sale.tracking_path,
        "pickup_otp": sale.pickup_otp,
    }


@public_router.get("/track/{tracking_code}")
async def track(tracking_code: str, request: Request, db: AsyncSession = Depends(get_db)):
    await limit_request(request, "track")
    if not (10 <= len(tracking_code) <= 32):
        raise HTTPException(404, "Order not found")
    return await order_service.public_view(db, tracking_code)
