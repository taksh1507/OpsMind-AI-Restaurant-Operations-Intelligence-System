"""Pickup codes: two attempts, rotation, isolation, replay and audit."""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models import AuditLog, Notification, PickupAttempt, PickupSession, Sale
from tests.restaurant_platform_utils import slot, wrong
from tests.test_restaurant_bookings import world  # noqa: F401 - shared fixture


async def _ready(world, **settings):
    shop = await world.restaurant(**settings)
    diner = await world.customer()
    order_id = await world.paid_takeaway(diner, shop)
    staff = await world.staff("counter@example.com", "staff", shop["owner"])
    await world.cook(shop, order_id)
    code = (await world.code(diner, order_id)).json()["code"]
    return shop, diner, staff, order_id, code


async def test_correct_code_completes_once_and_records_who(world):
    shop, diner, staff, order_id, code = await _ready(world)
    assert len(code) == 6
    ok = await world.verify(staff, order_id, code)
    assert ok.status_code == 200 and ok.json()["verified"]
    assert (await world.order(diner, order_id))["state"] == "completed"
    assert (await world.verify(staff, order_id, code)).status_code == 409  # replay
    session = await world.db.scalar(select(PickupSession).execution_options(populate_existing=True))
    assert session.status == "consumed" and session.consumed_by is not None
    assert len((await world.db.scalars(select(Sale))).all()) == 1
    assert await world.db.scalar(select(AuditLog.id).where(AuditLog.action == "pickup_verified"))


async def test_two_wrong_codes_rotate_and_old_code_dies(world):
    shop, diner, staff, order_id, code = await _ready(world)
    first = await world.verify(staff, order_id, wrong(code))
    assert first.status_code == 403 and first.json()["attempts_remaining"] == 1
    assert (await world.code(diner, order_id)).json()["code"] == code
    second = await world.verify(staff, order_id, wrong(code))
    assert second.status_code == 403 and second.json()["code_replaced"]
    replacement = (await world.code(diner, order_id)).json()["code"]
    assert replacement != code and replacement not in second.text
    assert (await world.verify(staff, order_id, code)).status_code == 403
    assert (await world.verify(staff, order_id, replacement)).status_code == 200
    notes = (await world.db.scalars(select(Notification))).all()
    assert any(n.kind == "otp_replaced" for n in notes)
    assert not any(c in n.title + n.body for n in notes for c in (code, replacement))


async def test_rotations_are_bounded_and_only_the_owner_can_recover(world):
    shop, diner, staff, order_id, code = await _ready(world, otp_max_rotations=1)
    for _ in range(4):
        current = (await world.code(diner, order_id)).json().get("code", code)
        response = await world.verify(staff, order_id, wrong(current))
    assert response.status_code == 423 and response.json()["locked"]
    assert (await world.code(diner, order_id)).status_code == 423
    assert (await world.verify(staff, order_id, code)).status_code == 423
    recover = f"/api/v1/desk/orders/{order_id}/recover-pickup"
    reason = {"reason": "Customer showed ID and receipt at the counter"}
    assert (await world.c.post(recover, headers=staff, json=reason)).status_code == 403
    assert (await world.c.post(recover, headers=shop["owner"], json=reason)).status_code == 200
    assert (await world.order(diner, order_id))["state"] == "ready"  # recovery never completes
    fresh = (await world.code(diner, order_id)).json()["code"]
    assert (await world.verify(staff, order_id, fresh)).status_code == 200


async def test_cooldown_after_rotation(world):
    shop, diner, staff, order_id, code = await _ready(world, otp_cooldown_seconds=60)
    await world.verify(staff, order_id, wrong(code))
    await world.verify(staff, order_id, wrong(code))
    new = (await world.code(diner, order_id)).json()["code"]
    assert (await world.verify(staff, order_id, new)).status_code == 429


async def test_expired_code_is_replaced_not_accepted(world):
    shop, diner, staff, order_id, code = await _ready(world)
    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    await world.db.execute(update(PickupSession).values(expires_at=past))
    await world.db.commit()
    assert (await world.verify(staff, order_id, code)).status_code == 410
    new = (await world.code(diner, order_id)).json()["code"]
    assert (await world.verify(staff, order_id, new)).status_code == 200


async def test_staff_never_receive_the_code(world):
    shop, diner, staff, order_id, code = await _ready(world)
    for headers in (staff, shop["owner"]):
        assert (await world.code(headers, order_id)).status_code == 401
        listing = await world.c.get("/api/v1/desk/orders?view=all", headers=headers)
        activity = await world.c.get("/api/v1/desk/activity", headers=shop["owner"])
        assert code not in listing.text and code not in activity.text
    stored = await world.db.scalar(select(PickupSession))
    assert code not in stored.code_encrypted and code != stored.code_mac
    # No action on the desk can complete a takeaway without the code.
    bypass = await world.c.post(f"/api/v1/desk/orders/{order_id}/action", headers=shop["owner"],
                                json={"action": "serve"})
    assert bypass.status_code == 409
    legacy = await world.c.post(f"/api/v1/orders/{order_id}/handover", headers=shop["owner"], json={})
    assert legacy.status_code == 404


async def test_other_customer_and_other_restaurant_are_rejected(world):
    shop, diner, staff, order_id, code = await _ready(world)
    other = await world.restaurant("rival@example.com", "Rival")
    intruder = await world.customer("x@example.com")
    assert (await world.code(intruder, order_id)).status_code == 404
    assert (await world.verify(other["owner"], order_id, code)).status_code == 404
    chef = await world.staff("chef@example.com", "chef", shop["owner"])
    assert (await world.verify(chef, order_id, code)).status_code == 403


async def test_concurrent_verifications_complete_the_order_once(world):
    shop, diner, staff, order_id, code = await _ready(world)
    results = await asyncio.gather(*[world.verify(staff, order_id, code) for _ in range(4)])
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]
    assert len((await world.db.scalars(select(Sale))).all()) == 1
    assert len((await world.db.scalars(select(PickupAttempt))).all()) == 1


async def test_code_is_not_available_before_the_order_is_ready(world):
    shop = await world.restaurant()
    diner = await world.customer()
    order_id = await world.paid_takeaway(diner, shop)
    assert (await world.code(diner, order_id)).status_code == 409
    assert (await world.verify(shop["owner"], order_id, "123456")).status_code == 409


async def test_analytics_reflect_recorded_activity_only(world):
    shop, diner, staff, order_id, code = await _ready(world)
    url = "/api/v1/restaurant-analytics?start=2000-01-01&end=2000-01-31"
    empty = (await world.c.get(url, headers=shop["owner"])).json()
    assert float(empty["revenue"]["net"]) == 0 and empty["kitchen"]["delay_rate"] is None
    await world.verify(staff, order_id, code)
    r = (await world.book(diner, shop, "reservation", starts_at=slot(), guests=2)).json()
    assert r["reservation"]["state"] == "confirmed"
    today = datetime.now(timezone.utc).date()
    url = f"/api/v1/restaurant-analytics?start={today}&end={today + timedelta(days=5)}"
    report = (await world.c.get(url, headers=shop["owner"])).json()
    assert float(report["revenue"]["net"]) == 210 == float(report["revenue"]["takeaway"])
    assert report["takeaway"]["completed"] == 1 and report["reservations"]["total"] == 1
    assert report["kitchen"]["top_items"] == [{"name": "Noodles", "quantity": 2}]
    assert report["outlook"]["available"] is False
    assert (await world.c.get(url, headers=staff)).status_code == 403
