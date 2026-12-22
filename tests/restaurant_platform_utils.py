"""Helpers for the customer-app tests: a published restaurant and signed-in customers."""

import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt

PASSWORD = "Str0ng!Passw0rd#1"


class World:
    def __init__(self, client, mail):
        self.c, self.mail = client, mail

    async def staff(self, email, role, owner):
        made = (await self.c.post("/api/v1/users", headers=owner, json={"email": email, "role": role})).json()
        temp = made["temp_password"]
        login = await self.c.post("/api/v1/auth/login", json={"email": email, "password": temp})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        await self.c.post("/api/v1/auth/change-password", headers=headers,
                          json={"current_password": temp, "new_password": PASSWORD})
        login = await self.c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    async def restaurant(self, email="owner@example.com", name="Wok", tables=(2, 4), **settings):
        r = await self.c.post("/api/v1/auth/register", json={
            "restaurant_name": name, "email": email, "password": "OldPassw0rd!"})
        owner = {"Authorization": f"Bearer {r.json()['access_token']}"}
        cat = (await self.c.post("/api/v1/categories", headers=owner, json={"name": "Main"})).json()["id"]
        item = (await self.c.post("/api/v1/menu-items", headers=owner, json={
            "name": "Noodles", "price": "100.00", "cost_price": "40.00", "category_id": cat})).json()["id"]
        hours = [{"weekday": d, "open_minute": 0, "close_minute": 1800} for d in range(7)]
        assert (await self.c.put("/api/v1/manage/hours", headers=owner, json={"periods": hours})).status_code == 200
        table_ids = []
        for number, seats in enumerate(tables, 1):
            made = await self.c.post("/api/v1/manage/tables", headers=owner,
                                     json={"code": f"T{number:02d}", "seats": seats})
            table_ids.append(made.json()["id"])
        profile = {"is_published": True, "address": "1 Food Street", "city": "Pune", "cuisine": "Chinese",
                   "timezone": "UTC", "otp_cooldown_seconds": 0, **settings}
        saved = await self.c.put("/api/v1/manage/profile", headers=owner, json=profile)
        assert saved.status_code == 200, saved.text
        claims = jwt.decode(owner["Authorization"].split()[1], options={"verify_signature": False})
        tenant = claims["tenant_id"]
        return {"owner": owner, "id": tenant, "item": item, "category": cat, "tables": table_ids}

    def code_for(self, email):
        body = next(body for to, _, body in reversed(self.mail) if to == email)
        return re.search(r"\b(\d{6})\b", body).group(1)

    async def customer(self, email="diner@example.com", name="Meera"):
        body = {"email": email, "password": PASSWORD, "name": name}
        assert (await self.c.post("/api/v1/app/auth/register", json=body)).status_code == 202
        r = await self.c.post("/api/v1/app/auth/verify", json={
            "email": email, "password": PASSWORD, "code": self.code_for(email)})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    async def book(self, customer, restaurant, kind, **extra):
        body = {"kind": kind, "idempotency_key": uuid4().hex, **extra}
        if kind != "reservation":
            body.setdefault("items", [{"menu_item_id": restaurant["item"], "quantity": 2}])
        return await self.c.post(f"/api/v1/app/restaurants/{restaurant['id']}/bookings", headers=customer, json=body)

    async def pay(self, payment, result="paid"):
        reference = payment["checkout_url"].rsplit("/", 1)[1]
        r = await self.c.post(f"/api/v1/payments/sandbox/{reference}/{result}")
        assert r.status_code == 200, r.text

    async def paid_takeaway(self, customer, restaurant):
        r = await self.book(customer, restaurant, "takeaway")
        assert r.status_code == 201, r.text
        await self.pay(r.json()["payment"])
        return r.json()["order"]["id"]

    async def cook(self, restaurant, order_id):
        for action in ("start", "ready"):
            r = await self.c.post(f"/api/v1/desk/orders/{order_id}/action", headers=restaurant["owner"],
                                  json={"action": action})
            assert r.status_code == 200, r.text

    async def order(self, customer, order_id):
        return (await self.c.get(f"/api/v1/app/orders/{order_id}", headers=customer)).json()

    async def code(self, customer, order_id):
        return await self.c.get(f"/api/v1/app/orders/{order_id}/pickup-code", headers=customer)

    async def verify(self, staff, order_id, code):
        return await self.c.post(f"/api/v1/desk/orders/{order_id}/verify-pickup", headers=staff, json={"code": code})


def slot(days=2, hour=13):
    day = datetime.now(timezone.utc) + timedelta(days=days)
    return day.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()


def wrong(*codes):
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in codes)
