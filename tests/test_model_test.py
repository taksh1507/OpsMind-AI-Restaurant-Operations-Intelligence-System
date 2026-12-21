"""Owner-only model speed check: parallel probes, ordering, failures, RBAC."""

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.errors import AIUnavailableError
from app.database import get_db
from app.main import create_app
from app.services import settings_service


def _transport(behaviour):
    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        return behaviour(_json.loads(request.content)["model"])

    return httpx.MockTransport(handler)


def _ok(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


async def test_results_sorted_valid_first_and_failures_explained(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_api_key", "test-key")
    monkeypatch.setattr(settings, "nvidia_available_models", ["good", "empty", "gone", "missing"])
    monkeypatch.setenv("NVIDIA_API_KEY", "test-key")

    def behaviour(model):
        return {
            "good": _ok('{"ok": true}'),
            "empty": _ok(""),
            "gone": httpx.Response(410),
            "missing": httpx.Response(404),
        }[model]

    rows = await settings_service.test_models(transport=_transport(behaviour))
    assert rows[0]["model"] == "good" and rows[0]["json_valid"] is True
    errors = {r["model"]: r["error"] for r in rows}
    assert errors["empty"] == "Empty reply"
    assert "retired" in errors["gone"]
    assert "not available" in errors["missing"]
    assert all(r["seconds"] >= 0 for r in rows)


async def test_requires_api_key(monkeypatch):
    monkeypatch.setattr(settings, "nvidia_api_key", None)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(AIUnavailableError):
        await settings_service.test_models()


async def test_endpoint_is_owner_only(db_session, monkeypatch):
    async def fake(*a, **k):
        return [{"model": "m", "label": "m", "status": 200, "seconds": 0.1, "json_valid": True, "error": None}]

    monkeypatch.setattr(settings_service, "test_models", fake)
    app = create_app()

    async def database():
        yield db_session

    app.dependency_overrides[get_db] = database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        owner = (await c.post("/api/v1/auth/register", json={"restaurant_name": "B", "email": "o@example.com", "password": "OldPassw0rd!"})).json()["access_token"]
        H = {"Authorization": f"Bearer {owner}"}
        made = (await c.post("/api/v1/users", headers=H, json={"email": "m@example.com", "role": "manager"})).json()
        mgr = (await c.post("/api/v1/auth/login", json={"email": "m@example.com", "password": made["temp_password"]})).json()["access_token"]
        assert (await c.post("/api/v1/settings/test-models", headers=H)).status_code == 200
        assert (await c.post("/api/v1/settings/test-models", headers={"Authorization": f"Bearer {mgr}"})).status_code == 403
        assert (await c.post("/api/v1/settings/test-models")).status_code in (401, 403)
