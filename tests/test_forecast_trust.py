"""A forecast model is served only if it beat the simple methods on held-out days."""

import json
import os

import numpy as np
import pandas as pd

from app.ml.eval import FEATURE_COLS, linear_holdout_predictions
from app.ml.train_forecast import _fit_and_save_model
from app.services import forecast_service


def _frame(days: int, noise: float, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for item in (1, 2):
        hist = []
        for i in range(days):
            d = pd.Timestamp("2026-01-01") + pd.Timedelta(days=i)
            base = 1000 + 400 * (d.weekday() >= 5) + 100 * item
            hist.append(max(0.0, base + rng.normal(0, noise)))
        s = pd.Series(hist)
        for i in range(14, days):
            d = pd.Timestamp("2026-01-01") + pd.Timedelta(days=i)
            rows.append(
                {
                    "date": d.date(), "item_id": item, "revenue": s[i],
                    "lag_1": s[i - 1], "lag_7": s[i - 7], "lag_14": s[i - 14],
                    "rolling_mean_7": s[i - 7:i].mean(), "rolling_mean_14": s[i - 14:i].mean(),
                    "day_of_week": d.weekday(), "month": d.month,
                }
            )
    return pd.DataFrame(rows)


def test_feature_list_has_no_synthetic_weather():
    assert "temp_c" not in FEATURE_COLS and "weather_condition_encoded" not in FEATURE_COLS


def test_training_writes_honest_metrics_and_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ml.manifest_helper._models_root", lambda: str(tmp_path))
    res = _fit_and_save_model(_frame(120, noise=20), tenant_id=7, reason="test")
    assert res["best_method"] in {"xgb", "naive", "linear"}
    assert res["typical_error_percent"] is not None and res["typical_error_percent"] >= 0
    meta = json.load(open(res["model_path"].replace(".pkl", ".json")))
    assert meta["features"] == FEATURE_COLS
    assert meta["usable"] == (res["best_method"] == "xgb")
    assert meta["data_days"] > 0


def test_untrusted_models_are_not_served(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ml.manifest_helper._models_root", lambda: str(tmp_path))
    forecast_service.clear_forecast_model_cache(9)
    res = _fit_and_save_model(_frame(120, noise=20), tenant_id=9, reason="test")
    sidecar = res["model_path"].replace(".pkl", ".json")

    meta = json.load(open(sidecar))
    meta["usable"] = False
    json.dump(meta, open(sidecar, "w"))
    assert forecast_service.load_forecast_model(9) is None  # lost to a simple method

    meta["usable"] = True
    json.dump(meta, open(sidecar, "w"))
    fn = forecast_service.load_forecast_model(9)
    assert fn is not None and fn.meta["usable"] is True

    os.remove(sidecar)  # legacy model without a sidecar
    assert forecast_service.load_forecast_model(9) is None


def test_linear_helper_matches_lengths():
    df = _frame(60, noise=10)
    train = df[df["date"] < df["date"].max() - pd.Timedelta(days=7)]
    test = df[df["date"] >= df["date"].max() - pd.Timedelta(days=7)]
    y_true, y_pred = linear_holdout_predictions(train, test)
    assert len(y_true) == len(y_pred) == len(test)


async def test_model_performance_returns_plain_summary(db_session, tmp_path, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.database import get_db
    from app.main import create_app

    app = create_app()

    async def database():
        yield db_session

    app.dependency_overrides[get_db] = database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        reg = await c.post("/api/v1/auth/register", json={"restaurant_name": "Wok", "email": "mp@example.com", "password": "OldPassw0rd!"})
        H = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        tenant_id = (await c.get("/api/v1/auth/me", headers=H)).json()["tenant_id"] if False else None
        monkeypatch.chdir(tmp_path)
        # The report is per tenant: find the tenant id from the JWT-free /auth/me payload.
        me = (await c.get("/api/v1/auth/me", headers=H)).json()
        tenant_id = me.get("tenant_id") or 1
        os.makedirs(f"reports/{tenant_id}", exist_ok=True)
        pd.DataFrame(
            [
                {"week_idx": 1, "start_date": "2026-01-01", "end_date": "2026-01-08", "actual_mean": 1000, "naive_mae": 300, "naive_rmse": 400, "lr_mae": 260, "lr_rmse": 350, "xgb_mae": 200, "xgb_rmse": 300},
                {"week_idx": 2, "start_date": "2026-01-08", "end_date": "2026-01-15", "actual_mean": 1000, "naive_mae": 320, "naive_rmse": 420, "lr_mae": 280, "lr_rmse": 360, "xgb_mae": 220, "xgb_rmse": 320},
            ]
        ).to_csv(f"reports/{tenant_id}/backtest.csv", index=False)
        body = (await c.get("/api/v1/analytics/model-performance", headers=H)).json()
    s = body["summary"]
    assert s["best_method"] == "xgboost"
    assert s["typical_error_percent"] == 21.0 and s["naive_error_percent"] == 31.0
    assert s["beats_naive_percent"] == 32.3
    assert s["data_days"] == 0 and "unreliable" in s["warning"]
