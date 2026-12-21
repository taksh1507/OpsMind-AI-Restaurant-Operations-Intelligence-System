"""List endpoints: bounded pages, stable order, tenant-scoped X-Total-Count."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.database import get_db
from app.main import create_app
from app.models import Category, MenuItem, Recommendation, Tenant, User, UserRole


@pytest.fixture
async def paged(db_session):
    db_session.add_all([
        Tenant(id=1, tenant_id="pg-one", name="One"),
        Tenant(id=2, tenant_id="pg-two", name="Two"),
    ])
    await db_session.flush()
    owner = User(tenant_id=1, email="pg@example.com", hashed_password="x", role=UserRole.OWNER)
    db_session.add(owner)
    cat = Category(tenant_id=1, name="Mains")
    other_cat = Category(tenant_id=2, name="Other")
    db_session.add_all([cat, other_cat])
    await db_session.flush()
    same_instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
    # 25 items with IDENTICAL created_at: ordering must still be deterministic.
    for i in range(25):
        db_session.add(MenuItem(
            tenant_id=1, category_id=cat.id, name=f"Item {i:02d}",
            price=Decimal("10"), cost_price=Decimal("4"), created_at=same_instant,
        ))
    for i in range(7):  # another tenant's rows must never be counted
        db_session.add(MenuItem(
            tenant_id=2, category_id=other_cat.id, name=f"Other {i}",
            price=Decimal("10"), cost_price=Decimal("4"),
        ))
    for i in range(12):
        db_session.add(Recommendation(
            tenant_id=1, category="pricing", content=f"rec {i}", impact_score=1.0,
            status="Pending", created_at=same_instant,
        ))
    await db_session.commit()
    db_session.expunge(owner)
    app = create_app()

    async def database():
        yield db_session

    async def user():
        return owner

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = user
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        yield client


async def collect(client, path, page_size):
    seen, offset, total = [], 0, None
    while True:
        r = await client.get(path, params={"limit": page_size, "offset": offset})
        assert r.status_code == 200, r.text
        total = int(r.headers["x-total-count"])
        rows = r.json()
        seen += [row["id"] for row in rows]
        if len(rows) < page_size:
            return seen, total
        offset += page_size


@pytest.mark.asyncio
async def test_total_count_header_is_tenant_scoped(paged):
    r = await paged.get("/api/v1/menu-items", params={"limit": 5})
    assert r.status_code == 200
    assert len(r.json()) == 5
    assert r.headers["x-total-count"] == "25"  # not 32: tenant 2's rows excluded


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/menu-items", "/api/v1/recommendations"])
async def test_paging_through_ties_has_no_duplicates_or_gaps(paged, path):
    ids, total = await collect(paged, path, page_size=4)
    assert len(ids) == len(set(ids)) == total


@pytest.mark.asyncio
async def test_page_past_the_end_is_empty_but_reports_total(paged):
    r = await paged.get("/api/v1/menu-items", params={"limit": 10, "offset": 1000})
    assert r.status_code == 200 and r.json() == []
    assert r.headers["x-total-count"] == "25"


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
async def test_out_of_range_paging_is_rejected(paged, params):
    assert (await paged.get("/api/v1/menu-items", params=params)).status_code == 422


@pytest.mark.asyncio
async def test_other_lists_report_total_count(paged):
    for path in ("/api/v1/categories", "/api/v1/users", "/api/v1/sales",
                 "/api/v1/customers", "/api/v1/reviews"):
        r = await paged.get(path)
        assert r.status_code == 200, (path, r.text)
        assert "x-total-count" in r.headers, path
