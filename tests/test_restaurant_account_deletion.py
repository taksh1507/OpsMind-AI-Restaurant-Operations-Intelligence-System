"""Deleting a customer account erases personal data but keeps the books."""

from sqlalchemy import select

from app.models import Customer, CustomerAccount, Review, Sale
from tests.restaurant_platform_utils import PASSWORD

from tests.test_restaurant_bookings import world  # noqa: F401  (fixture)

AUTH = "/api/v1/app/auth"


async def _delete(world, customer, password=PASSWORD):
    return await world.c.request("DELETE", f"{AUTH}/me", headers=customer, json={"password": password})


async def test_delete_erases_personal_data_and_keeps_sales(world, db_session):
    shop = await world.restaurant()
    diner = await world.customer()
    order_id = await world.paid_takeaway(diner, shop)
    await world.cook(shop, order_id)
    code = (await world.code(diner, order_id)).json()["code"]
    assert (await world.verify(shop["owner"], order_id, code)).status_code == 200
    rated = await world.c.post(f"/api/v1/app/orders/{order_id}/rating", headers=diner,
                               json={"rating": 5, "comment": "Great"})
    assert rated.status_code == 201

    assert (await _delete(world, diner, "wrong-password")).status_code == 403
    assert (await _delete(world, diner)).status_code == 204

    assert (await world.c.get(f"{AUTH}/me", headers=diner)).status_code == 401
    login = await world.c.post(f"{AUTH}/login", json={"email": "diner@example.com", "password": PASSWORD})
    assert login.status_code == 401
    db_session.expire_all()
    account = await db_session.scalar(select(CustomerAccount))
    assert (account.name, account.phone, account.is_active) == ("Deleted customer", "", False)
    profile = await db_session.scalar(select(Customer))
    assert profile.name == "Deleted customer" and "diner@example.com" not in profile.email
    sale = await db_session.scalar(select(Sale))
    assert sale.customer_name == "Deleted customer" and sale.total_amount > 0
    assert await db_session.scalar(select(Review.id)) is None


async def test_active_order_blocks_deletion(world):
    shop = await world.restaurant()
    diner = await world.customer()
    await world.paid_takeaway(diner, shop)
    refused = await _delete(world, diner)
    assert refused.status_code == 409
    assert (await world.c.get(f"{AUTH}/me", headers=diner)).status_code == 200


async def test_web_deletion_needs_the_emailed_code(world):
    diner = await world.customer()
    email = "diner@example.com"
    assert (await world.c.post(f"{AUTH}/delete-request", json={"email": email})).status_code == 202
    code = world.code_for(email)
    bad = "000000" if code != "000000" else "111111"
    assert (await world.c.post(f"{AUTH}/delete-confirm", json={"email": email, "code": bad})).status_code == 400
    assert (await world.c.post(f"{AUTH}/delete-confirm", json={"email": email, "code": code})).status_code == 204
    assert (await world.c.get(f"{AUTH}/me", headers=diner)).status_code == 401
    unknown = await world.c.post(f"{AUTH}/delete-request", json={"email": "nobody@example.com"})
    assert unknown.status_code == 202
    await world.customer(email)  # the address can be used again
