"""Restaurant setup for the customer app: profile, hours, tables and menu extras.

Managers run operations; money, policy, security and publishing are owner-only.
"""

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_manager
from app.core.config import settings
from app.database import get_db
from app.models import (
    BlockedSlot, MenuItem, MenuItemDetail, MenuItemOption, OpeningHours, Reservation,
    RestaurantProfile, RestaurantTable, SpecialDay, User,
)
from app.models.user import UserRole
from app.services.dining.common import audit, require_aware, zone

router = APIRouter(prefix="/manage", tags=["restaurant-setup"])

OWNER_FIELDS = {
    "is_published", "tax_rate", "packaging_fee", "reservation_fee", "cancel_cutoff_hours",
    "late_cancel_refund_percent", "preparing_cancel_refund_percent", "no_show_refund_percent",
    "otp_ttl_minutes", "otp_max_rotations", "otp_cooldown_seconds",
}
MAX_IMAGE = 2 * 1024 * 1024
Fee = Field(default=None, ge=0, le=100000, decimal_places=2)
Percent = Field(default=None, ge=0, le=100)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileUpdate(Strict):
    is_published: Optional[bool] = None
    description: Optional[str] = Field(default=None, max_length=2000)
    cuisine: Optional[str] = Field(default=None, max_length=120)
    address: Optional[str] = Field(default=None, max_length=300)
    city: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    image_url: Optional[str] = Field(default=None, max_length=500)
    timezone: Optional[str] = Field(default=None, max_length=64)
    accepts_reservations: Optional[bool] = None
    accepts_advance_orders: Optional[bool] = None
    accepts_takeaway: Optional[bool] = None
    tax_rate: Optional[Decimal] = Field(default=None, ge=0, le=1, decimal_places=4)
    packaging_fee: Optional[Decimal] = Fee
    reservation_fee: Optional[Decimal] = Fee
    reservation_slot_minutes: Optional[int] = Field(default=None, ge=15, le=480)
    reservation_duration_minutes: Optional[int] = Field(default=None, ge=15, le=480)
    turnover_buffer_minutes: Optional[int] = Field(default=None, ge=0, le=240)
    min_advance_minutes: Optional[int] = Field(default=None, ge=0, le=10080)
    max_advance_days: Optional[int] = Field(default=None, ge=1, le=365)
    max_reservations_per_slot: Optional[int] = Field(default=None, ge=0, le=1000)
    grace_minutes: Optional[int] = Field(default=None, ge=0, le=240)
    hold_minutes: Optional[int] = Field(default=None, ge=2, le=60)
    pickup_slot_minutes: Optional[int] = Field(default=None, ge=5, le=120)
    max_orders_per_slot: Optional[int] = Field(default=None, ge=1, le=1000)
    max_concurrent_orders: Optional[int] = Field(default=None, ge=1, le=1000)
    extra_delay_minutes: Optional[int] = Field(default=None, ge=0, le=240)
    ordering_paused_until: Optional[datetime] = None
    cancel_cutoff_hours: Optional[int] = Field(default=None, ge=0, le=168)
    late_cancel_refund_percent: Optional[int] = Percent
    preparing_cancel_refund_percent: Optional[int] = Percent
    no_show_refund_percent: Optional[int] = Percent
    otp_ttl_minutes: Optional[int] = Field(default=None, ge=5, le=1440)
    otp_max_rotations: Optional[int] = Field(default=None, ge=0, le=5)
    otp_cooldown_seconds: Optional[int] = Field(default=None, ge=0, le=900)


class Period(Strict):
    kind: Literal["dining", "kitchen"] = "dining"
    weekday: int = Field(ge=0, le=6)
    name: str = Field(default="", max_length=40)
    open_minute: int = Field(ge=0, lt=1440)
    close_minute: int = Field(gt=0, le=1800)

    @model_validator(mode="after")
    def ordered(self):
        if self.close_minute <= self.open_minute:
            raise ValueError("Closing time must be after opening time")
        return self


class Hours(Strict):
    periods: list[Period] = Field(max_length=60)


class Special(Strict):
    day: date
    is_closed: bool = True
    open_minute: Optional[int] = Field(default=None, ge=0, lt=1440)
    close_minute: Optional[int] = Field(default=None, gt=0, le=1800)
    note: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def complete(self):
        if not self.is_closed and (
            self.open_minute is None or self.close_minute is None or self.close_minute <= self.open_minute
        ):
            raise ValueError("Special hours need an opening time before the closing time")
        return self


class Table(Strict):
    code: str = Field(min_length=1, max_length=12)
    name: str = Field(default="", max_length=60)
    seats: int = Field(ge=1, le=100)
    section: str = Field(default="Main", min_length=1, max_length=60)
    is_outdoor: bool = False
    is_active: bool = True
    under_maintenance: bool = False
    online_bookable: bool = True
    duration_minutes: Optional[int] = Field(default=None, ge=15, le=480)
    turnover_buffer_minutes: Optional[int] = Field(default=None, ge=0, le=240)


class Block(Strict):
    table_id: Optional[int] = None
    starts_at: datetime
    ends_at: datetime
    reason: str = Field(default="", max_length=120)


class Option(Strict):
    group_name: str = Field(default="Add-ons", min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    price: Decimal = Field(default=Decimal("0"), ge=0, le=100000, decimal_places=2)
    single_choice: bool = False
    is_available: bool = True


class ItemDetail(Strict):
    image_url: Optional[str] = Field(default=None, max_length=500)
    dietary: list[str] = Field(default_factory=list, max_length=10)
    prep_minutes: int = Field(default=15, ge=1, le=600)
    allow_takeaway: bool = True
    allow_dine_in: bool = True
    options: list[Option] = Field(default_factory=list, max_length=30)


def _image_url(value: Optional[str]):
    if value and not (value.startswith("https://") or value.startswith("/media/")):
        raise HTTPException(422, "Images must be uploaded here or use an https URL")


def _columns(row, *skip) -> dict:
    hidden = {"created_at", "updated_at", "tenant_id", "lock_version", *skip}
    return {c.key: getattr(row, c.key) for c in row.__table__.columns if c.key not in hidden}


async def _profile(db, tenant_id) -> RestaurantProfile:
    profile = await db.scalar(select(RestaurantProfile).where(RestaurantProfile.tenant_id == tenant_id)
                              .execution_options(populate_existing=True))
    if profile is None:
        profile = RestaurantProfile(tenant_id=tenant_id)
        db.add(profile)
        await db.flush()
        await db.refresh(profile)
    return profile


async def _own(db, model, key, tenant_id):
    row = await db.scalar(select(model).where(model.id == key, model.tenant_id == tenant_id)
                          .execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, "Not found")
    return row


@router.get("/profile")
async def read_profile(user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    result = _columns(await _profile(db, user.tenant_id), "id")
    await db.commit()
    return result


@router.put("/profile")
async def update_profile(body: ProfileUpdate, user: User = Depends(get_current_manager),
                         db: AsyncSession = Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)
    if user.role != UserRole.OWNER and OWNER_FIELDS & changes.keys():
        raise HTTPException(403, "Only the owner can change publishing, prices, policy or security settings")
    nullable = {"image_url", "ordering_paused_until"}
    if any(value is None and key not in nullable for key, value in changes.items()):
        raise HTTPException(422, "Settings cannot be empty")
    if "timezone" in changes:
        zone(changes["timezone"])
    _image_url(changes.get("image_url"))
    if changes.get("ordering_paused_until"):
        changes["ordering_paused_until"] = require_aware(changes["ordering_paused_until"])
    profile = await _profile(db, user.tenant_id)
    for key, value in changes.items():
        setattr(profile, key, value)
    if profile.is_published:
        hours = await db.scalar(select(func.count(OpeningHours.id)).where(OpeningHours.tenant_id == user.tenant_id))
        if not (hours and profile.address and profile.city):
            raise HTTPException(409, "Add an address, city and opening hours before publishing")
    audit(db, user.tenant_id, "staff", user.id, "settings_changed", "profile", profile.id,
          fields=sorted(changes))
    await db.flush()
    result = _columns(profile, "id")
    await db.commit()
    return result


@router.get("/hours")
async def read_hours(user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    periods = (await db.scalars(select(OpeningHours).where(OpeningHours.tenant_id == user.tenant_id)
                                .order_by(OpeningHours.weekday, OpeningHours.open_minute))).all()
    special = (await db.scalars(select(SpecialDay).where(SpecialDay.tenant_id == user.tenant_id)
                                .order_by(SpecialDay.day))).all()
    return {"periods": [_columns(p) for p in periods], "special_days": [_columns(s) for s in special]}


@router.put("/hours")
async def replace_hours(body: Hours, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    tenant_id = user.tenant_id
    await _profile(db, tenant_id)
    await db.execute(delete(OpeningHours).where(OpeningHours.tenant_id == tenant_id))
    db.add_all([OpeningHours(tenant_id=tenant_id, **p.model_dump()) for p in body.periods])
    audit(db, tenant_id, "staff", user.id, "hours_changed", "profile")
    await db.commit()
    return {"saved": len(body.periods)}


@router.put("/special-days")
async def save_special_day(body: Special, user: User = Depends(get_current_manager),
                           db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(SpecialDay).where(
        SpecialDay.tenant_id == user.tenant_id, SpecialDay.day == body.day
    ))
    if row is None:
        row = SpecialDay(tenant_id=user.tenant_id, day=body.day)
        db.add(row)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    await db.commit()
    return {"saved": True}


@router.delete("/special-days/{row_id}", status_code=204)
async def delete_special_day(row_id: int, user: User = Depends(get_current_manager),
                             db: AsyncSession = Depends(get_db)):
    await db.delete(await _own(db, SpecialDay, row_id, user.tenant_id))
    await db.commit()


@router.get("/tables")
async def tables(user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(RestaurantTable).where(RestaurantTable.tenant_id == user.tenant_id)
                             .order_by(RestaurantTable.code))).all()
    return [_columns(r) for r in rows]


async def _save_table(db, user, row: RestaurantTable, body: Table):
    clash = await db.scalar(select(RestaurantTable.id).where(
        RestaurantTable.tenant_id == user.tenant_id, RestaurantTable.code == body.code,
        RestaurantTable.id != (row.id or 0),
    ))
    if clash:
        raise HTTPException(409, "That table number is already used")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    db.add(row)
    await db.flush()
    audit(db, user.tenant_id, "staff", user.id, "table_saved", "table", row.id)
    result = _columns(row)
    await db.commit()
    return result


@router.post("/tables", status_code=201)
async def create_table(body: Table, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    await _profile(db, user.tenant_id)
    return await _save_table(db, user, RestaurantTable(tenant_id=user.tenant_id), body)


@router.put("/tables/{table_id}")
async def update_table(table_id: int, body: Table, user: User = Depends(get_current_manager),
                       db: AsyncSession = Depends(get_db)):
    return await _save_table(db, user, await _own(db, RestaurantTable, table_id, user.tenant_id), body)


@router.delete("/tables/{table_id}", status_code=204)
async def delete_table(table_id: int, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    table = await _own(db, RestaurantTable, table_id, user.tenant_id)
    if await db.scalar(select(Reservation.id).where(Reservation.table_id == table.id).limit(1)):
        raise HTTPException(409, "This table has bookings. Deactivate it instead.")
    await db.delete(table)
    await db.commit()


@router.get("/blocks")
async def blocks(user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(BlockedSlot).where(BlockedSlot.tenant_id == user.tenant_id)
                             .order_by(BlockedSlot.starts_at.desc()).limit(100))).all()
    return [_columns(r) for r in rows]


@router.post("/blocks", status_code=201)
async def create_block(body: Block, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    start, end = require_aware(body.starts_at), require_aware(body.ends_at)
    if end <= start:
        raise HTTPException(422, "The block must end after it starts")
    if body.table_id is not None:
        await _own(db, RestaurantTable, body.table_id, user.tenant_id)
    db.add(BlockedSlot(tenant_id=user.tenant_id, table_id=body.table_id, starts_at=start,
                       ends_at=end, reason=body.reason))
    await db.commit()
    return {"saved": True}


@router.delete("/blocks/{row_id}", status_code=204)
async def delete_block(row_id: int, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    await db.delete(await _own(db, BlockedSlot, row_id, user.tenant_id))
    await db.commit()


@router.get("/menu-items/{item_id}")
async def read_item(item_id: int, user: User = Depends(get_current_manager), db: AsyncSession = Depends(get_db)):
    await _own(db, MenuItem, item_id, user.tenant_id)
    detail = await db.scalar(select(MenuItemDetail).where(MenuItemDetail.menu_item_id == item_id)
                             .execution_options(populate_existing=True))
    options = (await db.scalars(select(MenuItemOption).where(MenuItemOption.menu_item_id == item_id)
                                .order_by(MenuItemOption.id))).all()
    data = ItemDetail().model_dump()
    if detail is not None:
        data.update({k: getattr(detail, k) for k in data if k != "options"})
    data["options"] = [_columns(o, "id", "menu_item_id") for o in options]
    return data


@router.put("/menu-items/{item_id}")
async def save_item(item_id: int, body: ItemDetail, user: User = Depends(get_current_manager),
                    db: AsyncSession = Depends(get_db)):
    tenant_id = user.tenant_id
    await _own(db, MenuItem, item_id, tenant_id)
    _image_url(body.image_url)
    detail = await db.scalar(select(MenuItemDetail).where(MenuItemDetail.menu_item_id == item_id))
    if detail is None:
        detail = MenuItemDetail(tenant_id=tenant_id, menu_item_id=item_id)
        db.add(detail)
    for key, value in body.model_dump(exclude={"options"}).items():
        setattr(detail, key, value)
    await db.execute(delete(MenuItemOption).where(MenuItemOption.menu_item_id == item_id))
    db.add_all([
        MenuItemOption(tenant_id=tenant_id, menu_item_id=item_id, **o.model_dump()) for o in body.options
    ])
    audit(db, tenant_id, "staff", user.id, "menu_item_app_settings", "menu_item", item_id)
    await db.commit()
    return {"saved": True}


def _image_type(data: bytes) -> Optional[str]:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


@router.post("/images", status_code=201)
async def upload_image(file: UploadFile = File(...), user: User = Depends(get_current_manager)):
    """Accept a small JPEG, PNG or WebP. Upload only photos you have the right to use."""
    data = await file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "Images must be 2 MB or smaller")
    kind = _image_type(data)
    if kind is None:
        raise HTTPException(415, "Upload a JPEG, PNG or WebP image")
    folder = Path(settings.media_dir) / str(user.tenant_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid4().hex}.{kind}"  # the client's filename is never used
    (folder / name).write_bytes(data)
    return {"url": f"/media/{user.tenant_id}/{name}"}
