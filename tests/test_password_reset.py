"""Password reset: emailed tokens, owner-issued staff resets, and their limits."""

import re
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.api import auth
from app.database import get_db
from app.main import create_app
from app.models import User
from app.models.password_reset import PasswordResetToken

OWNER = {"restaurant_name": "Reset Bistro", "email": "owner@example.com", "password": "OldPassw0rd!"}


@pytest.fixture
async def api(db_session, monkeypatch):
    sent = []

    async def fake_send(to, subject, body):
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(auth, "send_email", fake_send)
    app = create_app()

    async def database():
        yield db_session

    app.dependency_overrides[get_db] = database
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        r = await client.post("/api/v1/auth/register", json=OWNER)
        assert r.status_code == 201, r.text
        yield client, sent, r.json()["access_token"]


def token_from(sent):
    return re.search(r"token=([\w-]+)", sent[-1][2]).group(1)


async def login(client, email, password):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


@pytest.mark.asyncio
async def test_forgot_then_reset_changes_password_and_revokes_sessions(api):
    client, sent, old_access = api
    r = await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    assert r.status_code == 202
    assert sent and sent[-1][0] == OWNER["email"]

    token = token_from(sent)
    done = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "BrandNewPassw0rd!"})
    assert done.status_code == 200, done.text

    assert (await login(client, OWNER["email"], OWNER["password"])).status_code == 401
    assert (await login(client, OWNER["email"], "BrandNewPassw0rd!")).status_code == 200
    # The session that existed before the reset no longer works.
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_access}"})).status_code == 401


@pytest.mark.asyncio
async def test_token_is_single_use(api):
    client, sent, _ = api
    await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    token = token_from(sent)
    first = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "FirstNewPassw0rd!"})
    second = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "SecondNewPassw0rd!"})
    assert first.status_code == 200
    assert second.status_code == 400
    assert (await login(client, OWNER["email"], "FirstNewPassw0rd!")).status_code == 200


@pytest.mark.asyncio
async def test_expired_token_is_rejected(api, db_session):
    client, sent, _ = api
    await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    token = token_from(sent)
    await db_session.execute(
        update(PasswordResetToken).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )
    await db_session.commit()
    r = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "BrandNewPassw0rd!"})
    assert r.status_code == 400
    assert (await login(client, OWNER["email"], OWNER["password"])).status_code == 200


@pytest.mark.asyncio
async def test_new_request_invalidates_the_previous_link(api):
    client, sent, _ = api
    await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    old = token_from(sent)
    await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    new = token_from(sent)
    assert old != new
    bad = await client.post("/api/v1/auth/reset-password", json={"token": old, "new_password": "BrandNewPassw0rd!"})
    good = await client.post("/api/v1/auth/reset-password", json={"token": new, "new_password": "BrandNewPassw0rd!"})
    assert (bad.status_code, good.status_code) == (400, 200)


@pytest.mark.asyncio
async def test_unknown_email_gets_same_reply_and_no_email(api):
    client, sent, _ = api
    known = await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    before = len(sent)
    unknown = await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(sent) == before


@pytest.mark.asyncio
async def test_token_is_stored_hashed_and_garbage_is_rejected(api, db_session):
    client, sent, _ = api
    await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    token = token_from(sent)
    stored = (await db_session.scalars(select(PasswordResetToken.token_hash))).all()
    assert token not in stored and len(stored) == 1
    r = await client.post("/api/v1/auth/reset-password", json={"token": "x" * 40, "new_password": "BrandNewPassw0rd!"})
    assert r.status_code == 400
    short = await client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "short"})
    assert short.status_code == 422


@pytest.mark.asyncio
async def test_forgot_password_is_rate_limited(api):
    client, _, _ = api
    codes = [
        (await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})).status_code
        for _ in range(7)
    ]
    assert codes[:5] == [202] * 5 and 429 in codes[5:]


@pytest.mark.asyncio
async def test_inactive_account_gets_no_reset_email(api, db_session):
    client, sent, _ = api
    await db_session.execute(update(User).where(User.email == OWNER["email"]).values(is_active=False))
    await db_session.commit()
    r = await client.post("/api/v1/auth/forgot-password", json={"email": OWNER["email"]})
    assert r.status_code == 202 and sent == []


@pytest.mark.asyncio
async def test_owner_can_reset_a_staff_password(api):
    client, _, owner_token = api
    H = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post("/api/v1/users", headers=H, json={"email": "cook@example.com", "role": "staff"})
    assert created.status_code == 201
    member_id, first_pw = created.json()["member"]["id"], created.json()["temp_password"]
    old_access = (await login(client, "cook@example.com", first_pw)).json()["access_token"]

    reset = await client.post(f"/api/v1/users/{member_id}/reset-password", headers=H)
    assert reset.status_code == 200, reset.text
    new_pw = reset.json()["temp_password"]
    assert new_pw != first_pw

    assert (await login(client, "cook@example.com", first_pw)).status_code == 401
    relog = await login(client, "cook@example.com", new_pw)
    assert relog.status_code == 200 and relog.json()["must_change_password"] is True
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_access}"})).status_code == 401


@pytest.mark.asyncio
async def test_staff_reset_is_owner_only_tenant_scoped_and_excludes_owners(api):
    client, _, owner_token = api
    H = {"Authorization": f"Bearer {owner_token}"}
    created = await client.post("/api/v1/users", headers=H, json={"email": "mgr@example.com", "role": "manager"})
    mgr_pw = created.json()["temp_password"]
    # A manager cannot reset passwords (after completing the forced change).
    mgr_token = (await login(client, "mgr@example.com", mgr_pw)).json()["access_token"]
    changed = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {mgr_token}"},
        json={"current_password": mgr_pw, "new_password": "ManagerNewPassw0rd!"},
    )
    mgr_access = changed.json()["access_token"]
    forbidden = await client.post(f"/api/v1/users/{created.json()['member']['id']}/reset-password",
                                  headers={"Authorization": f"Bearer {mgr_access}"})
    assert forbidden.status_code == 403
    # Unknown / other-tenant ids are a plain 400, and so is resetting an owner.
    assert (await client.post("/api/v1/users/9999/reset-password", headers=H)).status_code == 400
    members = (await client.get("/api/v1/users", headers=H)).json()
    owner_row = next(m for m in members if m["email"] == OWNER["email"])
    assert (await client.post(f"/api/v1/users/{owner_row['id']}/reset-password", headers=H)).status_code == 400
