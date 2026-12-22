"""Order lifecycle: tokens, kitchen board, OTP handover, invoice, public tracking, RBAC."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.main import create_app

PW = "Str0ng!Passw0rd#1"


@pytest.fixture
async def api(db_session):
    app = create_app()

    async def database():
        yield db_session

    app.dependency_overrides[get_db] = database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def _owner(c, email="own@example.com"):
    r = await c.post("/api/v1/auth/register", json={"restaurant_name": "Wok", "email": email, "password": "OldPassw0rd!"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _member(c, owner_h, email, role):
    made = (await c.post("/api/v1/users", headers=owner_h, json={"email": email, "role": role})).json()
    tmp = made["temp_password"]
    tok = (await c.post("/api/v1/auth/login", json={"email": email, "password": tmp})).json()["access_token"]
    await c.post("/api/v1/auth/change-password", headers={"Authorization": f"Bearer {tok}"}, json={"current_password": tmp, "new_password": PW})
    tok = (await c.post("/api/v1/auth/login", json={"email": email, "password": PW})).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


async def _menu(c, h):
    cat = (await c.post("/api/v1/categories", headers=h, json={"name": "Main"})).json()["id"]
    item = (await c.post("/api/v1/menu-items", headers=h, json={"name": "Noodles", "price": "100.00", "cost_price": "40.00", "category_id": cat})).json()
    return item["id"]


async def _order(c, h, item, **extra):
    body = {"items": [{"menu_item_id": item, "quantity": 2}], "payment_method": "upi", "tax_rate": "0.05", **extra}
    return await c.post("/api/v1/sales", headers=h, json=body)


async def test_creating_orders_issues_token_tracking_and_otp(api):
    h = await _owner(api)
    item = await _menu(api, h)
    assert (await _order(api, h, item, order_type="dine_in")).status_code == 422  # table required
    dine = (await _order(api, h, item, order_type="dine_in", table_number="7", customer_name="Aarav")).json()
    assert dine["order_status"] == "new" and dine["token"].startswith("T-") and dine["pickup_otp"] is None
    assert dine["tracking_path"].startswith("/track/")
    take = (await _order(api, h, item, order_type="takeaway")).json()
    assert len(take["pickup_otp"]) == 4 and take["token"] != dine["token"]
    legacy = (await _order(api, h, item)).json()  # old behaviour: plain completed sale
    assert legacy["order_status"] == "completed" and legacy["token"] is None and legacy["pickup_otp"] is None
    # Lists never expose the OTP or the tracking code.
    listed = (await api.get("/api/v1/sales", headers=h)).json()
    assert all("pickup_otp" not in s and "tracking_code" not in s for s in listed)


async def test_kitchen_flow_roles_and_board(api):
    owner = await _owner(api)
    item = await _menu(api, owner)
    chef = await _member(api, owner, "chef@example.com", "chef")
    staff = await _member(api, owner, "staff@example.com", "staff")
    sale = (await _order(api, staff, item, order_type="takeaway")).json()
    sid = sale["id"]

    assert (await _order(api, chef, item, order_type="takeaway")).status_code == 403  # chef cannot take orders
    assert (await api.post(f"/api/v1/orders/{sid}/status", headers=staff, json={"status": "preparing"})).status_code == 403

    board = (await api.get("/api/v1/orders/board", headers=chef)).json()["orders"]
    assert board[0]["token"] == sale["token"] and board[0]["items"] == [{"name": "Noodles", "quantity": 2}]
    assert "pickup_otp" not in board[0] and "total_amount" not in board[0]

    assert (await api.post(f"/api/v1/orders/{sid}/status", headers=chef, json={"status": "ready"})).status_code == 409  # no skipping
    assert (await api.post(f"/api/v1/orders/{sid}/status", headers=chef, json={"status": "preparing"})).status_code == 200
    assert (await api.post(f"/api/v1/orders/{sid}/status", headers=chef, json={"status": "ready"})).status_code == 200
    assert (await api.get(f"/api/v1/orders/{sid}/invoice", headers=chef)).status_code == 403


async def test_takeaway_needs_the_otp_and_locks_after_wrong_tries(api):
    owner = await _owner(api)
    item = await _menu(api, owner)
    staff = await _member(api, owner, "staff@example.com", "staff")
    sale = (await _order(api, staff, item, order_type="takeaway")).json()
    sid, otp = sale["id"], sale["pickup_otp"]
    for s in ("preparing", "ready"):
        await api.post(f"/api/v1/orders/{sid}/status", headers=owner, json={"status": s})
    wrong = "0000" if otp != "0000" else "1111"
    for _ in range(5):
        assert (await api.post(f"/api/v1/orders/{sid}/handover", headers=staff, json={"otp": wrong})).status_code == 403
    assert (await api.post(f"/api/v1/orders/{sid}/handover", headers=staff, json={"otp": otp})).status_code == 423  # locked
    assert (await api.post(f"/api/v1/orders/{sid}/handover", headers=owner, json={})).status_code == 200  # manager override


async def test_takeaway_correct_otp_and_dine_in_without_otp(api):
    owner = await _owner(api)
    item = await _menu(api, owner)
    take = (await _order(api, owner, item, order_type="takeaway")).json()
    dine = (await _order(api, owner, item, order_type="dine_in", table_number="3")).json()
    for sid in (take["id"], dine["id"]):
        for s in ("preparing", "ready"):
            await api.post(f"/api/v1/orders/{sid}/status", headers=owner, json={"status": s})
    assert (await api.post(f"/api/v1/orders/{take['id']}/handover", headers=owner, json={"otp": take["pickup_otp"]})).json()["status"] == "completed"
    assert (await api.post(f"/api/v1/orders/{dine['id']}/handover", headers=owner, json={})).json()["status"] == "completed"
    assert (await api.get("/api/v1/orders/board", headers=owner)).json()["orders"] == []
    assert (await api.post(f"/api/v1/orders/{dine['id']}/handover", headers=owner, json={})).status_code == 409  # already done


async def test_public_tracking_shows_progress_and_otp_only_while_needed(api):
    owner = await _owner(api)
    item = await _menu(api, owner)
    sale = (await _order(api, owner, item, order_type="takeaway", customer_name="Meera")).json()
    code = sale["tracking_path"].split("/")[-1]
    view = (await api.get(f"/api/v1/public/track/{code}")).json()  # no auth header
    assert view["status"] == "new" and view["pickup_otp"] == sale["pickup_otp"] and view["customer_name"] == "Meera"
    assert [e["status"] for e in view["timeline"]] == ["new"]
    inv = view["invoice"]
    assert inv["invoice_number"].startswith("INV-") and float(inv["subtotal"]) == 200 and float(inv["tax_amount"]) == 10 and float(inv["total"]) == 210
    for s in ("preparing", "ready"):
        await api.post(f"/api/v1/orders/{sale['id']}/status", headers=owner, json={"status": s})
    await api.post(f"/api/v1/orders/{sale['id']}/handover", headers=owner, json={"otp": sale["pickup_otp"]})
    done = (await api.get(f"/api/v1/public/track/{code}")).json()
    assert done["status"] == "completed" and done["pickup_otp"] is None
    assert [e["status"] for e in done["timeline"]] == ["new", "preparing", "ready", "completed"]
    assert (await api.get("/api/v1/public/track/not-a-real-code-1234")).status_code == 404


async def test_other_restaurants_cannot_touch_an_order(api):
    a = await _owner(api, "a@example.com")
    b = await _owner(api, "b@example.com")
    item = await _menu(api, a)
    sale = (await _order(api, a, item, order_type="dine_in", table_number="1")).json()
    assert (await api.post(f"/api/v1/orders/{sale['id']}/status", headers=b, json={"status": "preparing"})).status_code == 404
    assert (await api.get(f"/api/v1/orders/{sale['id']}/invoice", headers=b)).status_code == 404
    assert (await api.get("/api/v1/orders/board", headers=b)).json()["orders"] == []
