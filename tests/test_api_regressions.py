"""Regressions found by end-to-end QA: recommendations, AI-unavailable, retrain."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.core.config import settings
from app.database import get_db
from app.main import create_app
from app.models import Tenant, User, UserRole


@pytest.fixture
async def api(db_session):
    db_session.add(Tenant(id=1, tenant_id="qa-one", name="One"))
    await db_session.flush()
    owner = User(tenant_id=1, email="qa@example.com", hashed_password="x", role=UserRole.OWNER)
    db_session.add(owner)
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


@pytest.mark.asyncio
async def test_create_recommendation_succeeds(api):
    response = await api.post(
        "/api/v1/recommendations",
        json={"category": "pricing", "content": "Raise dosa price", "impact_score": 4.5},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "Pending"


@pytest.mark.asyncio
async def test_ai_endpoint_without_key_is_a_clear_503(api, monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setattr(settings, "nvidia_api_key", None)
    from app.services import ai_agent

    ai_agent._consultants.clear()
    response = await api.get("/api/v1/analytics/ai-briefing")
    assert response.status_code == 503
    assert "NVIDIA_API_KEY" in response.json()["detail"]


@pytest.mark.asyncio
async def test_retrain_without_sales_explains_why(api):
    response = await api.post("/api/v1/ml/retrain", params={"model_type": "forecast", "wait": "true"})
    assert response.status_code == 400
    assert "Unable to complete request" not in response.json()["detail"]
