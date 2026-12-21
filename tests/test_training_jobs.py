"""Background retraining jobs: queueing, status, conflicts, failures, isolation."""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.api import training
from app.api.deps import get_current_user
from app.database import get_db
from app.main import create_app
from app.models import Tenant, User, UserRole


@pytest.fixture
async def jobs(db_session):
    db_session.add_all([
        Tenant(id=1, tenant_id="job-one", name="One"),
        Tenant(id=2, tenant_id="job-two", name="Two"),
    ])
    await db_session.flush()
    users = [
        User(tenant_id=1, email="o1@example.com", hashed_password="x", role=UserRole.OWNER),
        User(tenant_id=2, email="o2@example.com", hashed_password="x", role=UserRole.OWNER),
        User(tenant_id=1, email="s1@example.com", hashed_password="x", role=UserRole.STAFF),
    ]
    db_session.add_all(users)
    await db_session.commit()
    for u in users:
        db_session.expunge(u)
    app = create_app()
    current = [users[0]]

    async def database():
        yield db_session

    async def user():
        return current[0]

    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = user
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        yield client, current, users


async def wait_for(client, job_id, wanted, tries=100):
    for _ in range(tries):
        body = (await client.get(f"/api/v1/ml/retrain/{job_id}")).json()
        if body["status"] in wanted:
            return body
        await asyncio.sleep(0.05)
    raise AssertionError(f"job never reached {wanted}: {body}")


@pytest.mark.asyncio
async def test_retrain_queues_job_and_reports_result(jobs, monkeypatch):
    client, _, _ = jobs

    async def fake(db, tenant_id, model_type):
        return {"status": "success", "tenant_id": tenant_id, "forecast": {"version": 7}}

    monkeypatch.setattr(training, "run_training", fake)
    response = await client.post("/api/v1/ml/retrain", params={"model_type": "forecast"})
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    done = await wait_for(client, job_id, {"succeeded", "failed"})
    assert done["status"] == "succeeded"
    assert done["result"]["forecast"]["version"] == 7
    assert done["started_at"] and done["finished_at"]
    listing = (await client.get("/api/v1/ml/jobs")).json()
    assert [j["job_id"] for j in listing] == [job_id]


@pytest.mark.asyncio
async def test_second_request_while_running_is_409(jobs, monkeypatch):
    client, _, _ = jobs
    gate = asyncio.Event()

    async def slow(db, tenant_id, model_type):
        await gate.wait()
        return {"status": "success"}

    monkeypatch.setattr(training, "run_training", slow)
    first = await client.post("/api/v1/ml/retrain")
    assert first.status_code == 202
    # Wait for the worker to commit "running" so the 409 path's rollback (which
    # shares SQLite's single test connection) cannot discard it.
    await wait_for(client, first.json()["job_id"], {"running"})
    second = await client.post("/api/v1/ml/retrain")
    assert second.status_code == 409
    assert first.json()["job_id"] in second.json()["detail"]
    gate.set()
    await wait_for(client, first.json()["job_id"], {"succeeded"})
    # Once finished, a new job can be queued again.
    gate.set()
    third = await client.post("/api/v1/ml/retrain")
    assert third.status_code == 202
    await wait_for(client, third.json()["job_id"], {"succeeded"})


@pytest.mark.asyncio
async def test_failed_training_is_recorded_with_reason(jobs, monkeypatch):
    client, _, _ = jobs

    async def boom(db, tenant_id, model_type):
        raise training.TrainingError(400, "Not enough sales history to train.")

    monkeypatch.setattr(training, "run_training", boom)
    job_id = (await client.post("/api/v1/ml/retrain")).json()["job_id"]
    done = await wait_for(client, job_id, {"succeeded", "failed"})
    assert done["status"] == "failed"
    assert done["error"] == "Not enough sales history to train."


@pytest.mark.asyncio
async def test_jobs_are_tenant_scoped_and_staff_are_blocked(jobs, monkeypatch):
    client, current, users = jobs

    async def ok(db, tenant_id, model_type):
        return {"status": "success"}

    monkeypatch.setattr(training, "run_training", ok)
    job_id = (await client.post("/api/v1/ml/retrain")).json()["job_id"]
    await wait_for(client, job_id, {"succeeded"})

    current[0] = users[1]  # owner of tenant 2
    assert (await client.get(f"/api/v1/ml/retrain/{job_id}")).status_code == 404
    assert (await client.get("/api/v1/ml/jobs")).json() == []

    current[0] = users[2]  # staff member of tenant 1
    assert (await client.post("/api/v1/ml/retrain")).status_code == 403
    assert (await client.get(f"/api/v1/ml/retrain/{job_id}")).status_code == 403


@pytest.mark.asyncio
async def test_invalid_model_type_is_rejected(jobs):
    client, _, _ = jobs
    response = await client.post("/api/v1/ml/retrain", params={"model_type": "nope"})
    assert response.status_code == 400
