"""Customer accounts, table booking, payments and refunds."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.database import get_db
from app.main import create_app
from app.models import Payment, Refund, Sale
from app.services.dining import billing, payments
from tests.restaurant_platform_utils import PASSWORD, World, slot


@pytest.fixture
async def world(db_session, monkeypatch):
    mail = []

    async def capture(to, subject, body):
        mail.append((to, subject, body))
        return True

    monkeypatch.setattr("app.api.customer_auth.send_email", capture)
    application = create_app()

    async def database():
        yield db_session

    application.dependency_overrides[get_db] = database
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as client:
        w = World(client, mail)
        w.db = db_session
        yield w


async def test_customer_and_staff_tokens_are_not_interchangeable(world):
    shop = await world.restaurant()
    diner = await world.customer()
    assert (await world.c.get("/api/v1/desk/orders", headers=diner)).status_code == 401
    assert (await world.c.get("/api/v1/sales", headers=diner)).status_code == 401
    assert (await world.c.get("/api/v1/app/orders", headers=shop["owner"])).status_code == 401
    assert (await world.c.get("/api/v1/app/orders")).status_code == 401


async def test_unverified_account_cannot_sign_in_and_refresh_rotates(world):
    body = {"email": "new@example.com", "password": PASSWORD, "name": "New"}
    await world.c.post("/api/v1/app/auth/register", json=body)
    login = {"email": body["email"], "password": PASSWORD}
    assert (await world.c.post("/api/v1/app/auth/login", json=login)).status_code == 403
    await world.c.post("/api/v1/app/auth/verify", json={**login, "code": world.code_for(body["email"])})
    first = (await world.c.post("/api/v1/app/auth/login", json=login)).json()["refresh_token"]
    second = await world.c.post("/api/v1/app/auth/refresh", json={"refresh_token": first})
    assert second.status_code == 200
    replay = await world.c.post("/api/v1/app/auth/refresh", json={"refresh_token": first})
    assert replay.status_code == 401
    # Replay ends every session, including the newer one.
    after = await world.c.post("/api/v1/app/auth/refresh", json={"refresh_token": second.json()["refresh_token"]})
    assert after.status_code == 401


async def test_reservation_capacity_overlap_and_slot_rules(world):
    shop = await world.restaurant(tables=(2, 4))
    a = await world.customer("a@example.com")
    b = await world.customer("b@example.com")
    first = await world.book(a, shop, "reservation", starts_at=slot(), guests=4)
    assert first.status_code == 201 and first.json()["reservation"]["state"] == "confirmed"
    assert first.json()["reservation"]["table"]["seats"] == 4
    # Only the 4-seater fits four guests, and it is taken.
    assert (await world.book(b, shop, "reservation", starts_at=slot(), guests=4)).status_code == 409
    assert (await world.book(b, shop, "reservation", starts_at=slot(), guests=9)).status_code == 409
    off_grid = (datetime.fromisoformat(slot()) + timedelta(minutes=7)).isoformat()
    assert (await world.book(b, shop, "reservation", starts_at=off_grid, guests=2)).status_code == 409
    assert (await world.book(b, shop, "reservation", starts_at=slot(), guests=2)).status_code == 201


async def test_concurrent_requests_cannot_take_the_same_table(world):
    shop = await world.restaurant(tables=(4,))
    diners = [await world.customer(f"c{i}@example.com") for i in range(4)]
    results = await asyncio.gather(*[
        world.book(d, shop, "reservation", starts_at=slot(), guests=2) for d in diners
    ])
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]


async def test_holiday_closure_and_blocked_time_remove_slots(world):
    shop = await world.restaurant()
    diner = await world.customer()
    day = slot()[:10]
    url = f"/api/v1/app/restaurants/{shop['id']}/availability?day={day}&guests=2"
    assert (await world.c.get(url)).json()["slots"]
    await world.c.put("/api/v1/manage/special-days", headers=shop["owner"], json={"day": day, "is_closed": True})
    assert (await world.c.get(url)).json()["slots"] == []
    assert (await world.book(diner, shop, "reservation", starts_at=slot(), guests=2)).status_code == 409


async def test_prices_come_from_the_server_and_unpaid_orders_are_not_sales(world):
    shop = await world.restaurant(tax_rate="0.05", packaging_fee="10.00")
    diner = await world.customer()
    tampered = await world.book(diner, shop, "takeaway", items=[
        {"menu_item_id": shop["item"], "quantity": 2, "price": 1}])
    assert tampered.status_code == 422
    r = (await world.book(diner, shop, "takeaway")).json()
    assert float(r["order"]["total"]) == 220 and r["order"]["state"] == "pending_payment"
    assert (await world.db.scalars(select(Sale))).all() == []
    board = (await world.c.get("/api/v1/desk/orders", headers=shop["owner"])).json()
    assert board == []  # not sent to the kitchen before payment
    await world.pay(r["payment"])
    assert (await world.order(diner, r["order"]["id"]))["state"] == "confirmed"


async def test_unavailable_item_is_rejected(world):
    shop = await world.restaurant()
    diner = await world.customer()
    await world.c.put(f"/api/v1/menu-items/{shop['item']}", headers=shop["owner"], json={"is_available": False})
    assert (await world.book(diner, shop, "takeaway")).status_code == 409


async def test_repeated_submit_creates_one_booking(world):
    shop = await world.restaurant()
    diner = await world.customer()
    body = {"kind": "takeaway", "idempotency_key": "same-key-123",
            "items": [{"menu_item_id": shop["item"], "quantity": 1}]}
    url = f"/api/v1/app/restaurants/{shop['id']}/bookings"
    one = (await world.c.post(url, headers=diner, json=body)).json()
    two = (await world.c.post(url, headers=diner, json=body)).json()
    assert one["order"]["id"] == two["order"]["id"] and one["payment"]["id"] == two["payment"]["id"]


def _signed(event):
    body = json.dumps(event).encode()
    return body, {"x-sandbox-signature": payments.sign(body, payments.SandboxProvider().secret)}


async def test_webhook_signature_duplicates_and_amount_mismatch(world):
    shop = await world.restaurant()
    diner = await world.customer()
    r = (await world.book(diner, shop, "takeaway")).json()
    reference = r["payment"]["checkout_url"].rsplit("/", 1)[1]
    event = {"event_id": "evt-1", "kind": "paid", "reference": reference, "payment_id": "pay_1",
             "amount": str(r["payment"]["amount"]), "currency": "INR"}
    url = "/api/v1/payments/webhook/sandbox"
    body, headers = _signed(event)
    assert (await world.c.post(url, content=body, headers={"x-sandbox-signature": "forged"})).status_code == 400
    assert (await world.c.post(url, content=body, headers=headers)).json() == {"result": "confirmed"}
    assert (await world.c.post(url, content=body, headers=headers)).json() == {"result": "duplicate"}
    # A second charge for the same booking is returned.
    body, headers = _signed({**event, "event_id": "evt-2", "payment_id": "pay_2"})
    assert (await world.c.post(url, content=body, headers=headers)).json()["result"] == "duplicate_payment_refunded"
    refunds = (await world.db.scalars(select(Refund))).all()
    assert [(x.provider_payment_id, x.status) for x in refunds] == [("pay_2", "processed")]

    short = (await world.book(diner, shop, "takeaway")).json()
    reference = short["payment"]["checkout_url"].rsplit("/", 1)[1]
    body, headers = _signed({**event, "event_id": "evt-3", "reference": reference, "payment_id": "pay_3",
                             "amount": "1.00"})
    assert (await world.c.post(url, content=body, headers=headers)).json()["result"] == "mismatch_refunded"
    assert (await world.order(diner, short["order"]["id"]))["state"] == "expired"


async def test_failed_and_expired_payments_release_the_table(world):
    shop = await world.restaurant(tables=(4,), reservation_fee="200.00")
    a = await world.customer("a@example.com")
    b = await world.customer("b@example.com")
    held = (await world.book(a, shop, "reservation", starts_at=slot(), guests=2)).json()
    assert held["reservation"]["state"] == "pending_payment"
    assert (await world.book(b, shop, "reservation", starts_at=slot(), guests=2)).status_code == 409
    await world.pay(held["payment"], "failed")
    retry = (await world.book(b, shop, "reservation", starts_at=slot(), guests=2))
    assert retry.status_code == 201

    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    await world.db.execute(update(Payment).where(Payment.status == "created").values(expires_at=past))
    await world.db.commit()
    await billing.expire_holds(world.db)
    states = (await world.c.get("/api/v1/app/reservations", headers=b)).json()
    assert states[0]["state"] == "expired"


async def test_cancellation_refunds_follow_policy(world):
    shop = await world.restaurant(reservation_fee="200.00", cancel_cutoff_hours=2)
    diner = await world.customer()
    r = (await world.book(diner, shop, "reservation", starts_at=slot(), guests=2)).json()
    await world.pay(r["payment"])
    cancelled = await world.c.post(f"/api/v1/app/reservations/{r['reservation']['id']}/cancel", headers=diner)
    assert float(cancelled.json()["refund_amount"]) == 200
    mine = (await world.c.get("/api/v1/app/reservations", headers=diner)).json()[0]
    assert mine["status"] == "refunded" and mine["payment"]["status"] == "refunded"


async def test_advance_order_links_table_and_is_not_cooked_early(world):
    shop = await world.restaurant()
    diner = await world.customer()
    r = (await world.book(diner, shop, "dine_in", starts_at=slot(), guests=2)).json()
    assert r["order"]["reservation_id"] == r["reservation"]["id"]
    await world.pay(r["payment"])
    order = await world.order(diner, r["order"]["id"])
    assert order["status"] == "scheduled"
    url = f"/api/v1/desk/orders/{order['id']}/action"
    early = await world.c.post(url, headers=shop["owner"], json={"action": "start"})
    assert early.status_code == 409


async def test_customers_and_restaurants_are_isolated(world):
    shop = await world.restaurant()
    other = await world.restaurant("rival@example.com", "Rival")
    a = await world.customer("a@example.com")
    b = await world.customer("b@example.com")
    order_id = await world.paid_takeaway(a, shop)
    assert (await world.c.get(f"/api/v1/app/orders/{order_id}", headers=b)).status_code == 404
    assert (await world.c.post(f"/api/v1/app/orders/{order_id}/cancel", headers=b)).status_code == 404
    r = await world.c.post(f"/api/v1/desk/orders/{order_id}/action", headers=other["owner"], json={"action": "start"})
    assert r.status_code == 404
    assert (await world.c.get("/api/v1/desk/orders", headers=other["owner"])).json() == []
    foreign_item = await world.book(a, other, "takeaway", items=[{"menu_item_id": shop["item"], "quantity": 1}])
    assert foreign_item.status_code == 409


async def test_managers_cannot_change_money_policy_and_bad_images_are_rejected(world, tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "media_dir", str(tmp_path / "media"))
    shop = await world.restaurant()
    manager = await world.staff("m@example.com", "manager", shop["owner"])
    url = "/api/v1/manage/profile"
    assert (await world.c.put(url, headers=manager, json={"reservation_fee": "5.00"})).status_code == 403
    assert (await world.c.put(url, headers=manager, json={"extra_delay_minutes": 10})).status_code == 200
    fake = await world.c.post("/api/v1/manage/images", headers=manager,
                              files={"file": ("x.png", b"<script>", "image/png")})
    assert fake.status_code == 415
    real = await world.c.post("/api/v1/manage/images", headers=manager,
                              files={"file": ("../../x.png", b"\x89PNG\r\n\x1a\n0000", "image/png")})
    assert real.status_code == 201 and ".." not in real.json()["url"]
