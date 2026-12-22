"""Owner and manager analytics for bookings, app orders and payments."""

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_manager
from app.database import get_db
from app.models import User
from app.services.dining import analytics
from app.services.dining.common import get_profile, local_date, now

router = APIRouter(prefix="/restaurant-analytics", tags=["restaurant-analytics"])


@router.get("")
async def report(
    start: Optional[date] = None, end: Optional[date] = None,
    user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db),
):
    profile = await get_profile(db, user.tenant_id)
    end = end or local_date(now(), profile.timezone)
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 366:
        raise HTTPException(422, "Choose a range of up to one year")
    return await analytics.report(db, user.tenant_id, start, end)
