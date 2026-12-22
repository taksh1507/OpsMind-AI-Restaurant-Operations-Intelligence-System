"""Forecast Service - Model loading, Caching, and Inference.

Provides serving endpoints for the ML forecasting model (XGBoost) with 1-hour
caching and fallback to simple linear regression if no model has been trained yet.
"""

from app.core.time_utils import utc_now
import logging as _module_logging
_module_logger = _module_logging.getLogger(__name__)

import os
import joblib
import pandas as pd
import json
import numpy as np
from datetime import timedelta
from sqlalchemy.ext.asyncio import AsyncSession

from app.ml.features import build_training_frame
from app.services.analytics import get_daily_sales_trend
from app.core.math_utils import forecast_next_values, calculate_confidence_score

from app.ml.manifest_helper import get_latest_model_path

# In-memory model cache to prevent repeated disk reads
# Key: tenant_id (int), Value: (predict_fn, loaded_at datetime)
_model_cache = {}
_cache_ttl = timedelta(hours=1)


def clear_forecast_model_cache(tenant_id: int):
    """Clear the cached forecast model for the given tenant."""
    if tenant_id in _model_cache:
        del _model_cache[tenant_id]


def load_forecast_model(tenant_id: int):
    """Load the trained forecast model for the tenant if present.
    
    Args:
        tenant_id: Restaurant ID
        
    Returns:
        Callable predict function, or None if model doesn't exist
    """
    model_path = get_latest_model_path(tenant_id, "forecast", "forecast_v1.pkl")
    meta_path = os.path.splitext(model_path)[0] + ".json"
    if not (os.path.exists(model_path) and os.path.exists(meta_path)):
        # Models trained before accuracy tracking have no sidecar: untrusted.
        return None
    try:
        with open(meta_path) as fh:
            meta = json.load(fh)
        if not meta.get("usable"):
            # It did not beat the simple methods on held-out days, so don't serve it.
            return None
        model = joblib.load(model_path)
        features = meta["features"]

        def predict_fn(features_df: pd.DataFrame) -> np.ndarray:
            return model.predict(features_df[features])

        predict_fn.meta = meta
        return predict_fn
    except Exception as e:
        _module_logger.info(" ".join(str(value) for value in [f"Error loading model for tenant {tenant_id}: {e}"]))
        return None


def get_cached_predict_fn(tenant_id: int):
    """Retrieve model predict function from cache, or load fresh if expired.
    
    Args:
        tenant_id: Restaurant ID
        
    Returns:
        Callable predict function, or None if no model is found
    """
    now = utc_now()
    if tenant_id in _model_cache:
        predict_fn, loaded_at = _model_cache[tenant_id]
        if now - loaded_at < _cache_ttl:
            return predict_fn
            
    # Load fresh
    predict_fn = load_forecast_model(tenant_id)
    if predict_fn:
        _model_cache[tenant_id] = (predict_fn, now)
    return predict_fn


async def generate_forecast_report(tenant_id: int, db: AsyncSession, days: int = 14) -> dict:
    """Generate 3-day revenue forecast.
    
    Loads ML model (XGBoost) if present, else falls back to linear regression.
    
    Args:
        tenant_id: Restaurant ID
        db: Database session
        days: Number of historical days to analyze
        
    Returns:
        Dict structured to match analytics.py response fields
    """
    predict_fn = get_cached_predict_fn(tenant_id)
    
    # Fetch historical daily revenues totals for baseline metrics and fallback
    trend_data = await get_daily_sales_trend(db, tenant_id, days=days)
    revenue_values = list(trend_data.values()) if trend_data else []

    # Data-driven confidence from the consistency (R² + variance) of recent
    # revenue, replacing the previously hardcoded 85/50 scores.
    conf_level, conf_pct = calculate_confidence_score(revenue_values)
    

    meta = getattr(predict_fn, "meta", None)
    accuracy = (
        {
            "method": "xgboost",
            "typical_error_percent": meta.get("typical_error_percent"),
            "naive_error_percent": meta.get("naive_error_percent"),
            "based_on_days": meta.get("data_days"),
            "note": "Measured on the last 14 days the model had not seen.",
        }
        if meta
        else None
    )

    if predict_fn:
        try:
            # 1. Fetch feature training frame to extract recent values
            df = await build_training_frame(tenant_id=tenant_id, session=db)
            if not df.empty:
                df = df.sort_values(by=["item_id", "date"]).reset_index(drop=True)
                max_date = df["date"].max()
                
                # Retrieve last 14 days of revenues per item
                item_histories = {}
                for item_id in df["item_id"].unique():
                    item_df = df[df["item_id"] == item_id].sort_values("date")
                    revenues = item_df["revenue"].tolist()
                    if len(revenues) < 14:
                        revenues = [0.0] * (14 - len(revenues)) + revenues
                    else:
                        revenues = revenues[-14:]
                    item_histories[item_id] = revenues
                
                # Forecast 3 days forward recursively
                day_preds = {1: 0.0, 2: 0.0, 3: 0.0}
                for d in [1, 2, 3]:
                    future_date = max_date + timedelta(days=d)
                    for item_id, history in item_histories.items():
                        features = pd.DataFrame([{
                            "item_id": item_id,
                            "lag_1": history[-1],
                            "lag_7": history[-7],
                            "lag_14": history[-14],
                            "rolling_mean_7": sum(history[-7:]) / 7.0,
                            "rolling_mean_14": sum(history[-14:]) / 14.0,
                            "day_of_week": future_date.weekday(),
                            "month": future_date.month,
                        }])
                        
                        pred = predict_fn(features)[0]
                        pred = max(0.0, float(pred))
                        
                        # Store prediction in history for future recursive steps
                        history.append(pred)
                        day_preds[d] += pred
                
                # Compute growth metrics
                day1 = day_preds[1]
                day3 = day_preds[3]
                growth_rate = ((day3 - day1) / day1 * 100.0) if day1 > 0 else 0.0
                
                # Return ML forecast dict matching expected keys
                return {
                    "status": "success",
                    "forecast": {
                        "next_day_1_revenue": round(day_preds[1], 2),
                        "next_day_2_revenue": round(day_preds[2], 2),
                        "next_day_3_revenue": round(day_preds[3], 2),
                        "confidence_score": round(conf_pct),
                        "confidence_reasoning": (
                            f"{conf_level} ({conf_pct:.0f}%) measures how steady the last "
                            f"{len(revenue_values)} days of revenue were. It is not a measure "
                            f"of forecast accuracy; see the accuracy field."
                        ),
                        "growth_rate_percent": round(growth_rate, 2),
                        "growth_direction": "Growing" if growth_rate > 2.0 else "Declining" if growth_rate < -2.0 else "Stable",
                        "pattern_detected": "XGBoost item-level time-series patterns",
                        "risk_factors": [],
                        "business_impact": "Optimizing inventory and staffing based on XGBoost item demand forecasting.",
                        "mathematical_reasoning": "XGBoost regression using lag and rolling averages across menu items.",
                        "accuracy": accuracy,
                    },
                    "model_used": "ml_xgb"
                }
        except Exception as e:
            _module_logger.info(" ".join(str(value) for value in [f"XGBoost prediction failed, falling back: {e}"]))
            
    # Fallback to math_utils linear regression
    lr_predictions = forecast_next_values(revenue_values, periods_ahead=3)
    if len(lr_predictions) < 3:
        lr_predictions = lr_predictions + [0.0] * (3 - len(lr_predictions))
        
    day1 = lr_predictions[0]
    day3 = lr_predictions[2]
    growth_rate = ((day3 - day1) / day1 * 100.0) if day1 > 0 else 0.0
    
    return {
        "status": "success",
        "forecast": {
            "next_day_1_revenue": round(lr_predictions[0], 2),
            "next_day_2_revenue": round(lr_predictions[1], 2),
            "next_day_3_revenue": round(lr_predictions[2], 2),
            "confidence_score": round(conf_pct),
            "confidence_reasoning": (
                f"{conf_level} ({conf_pct:.0f}%) measures how steady the last "
                f"{len(revenue_values)} days of revenue were. It is not a measure of "
                f"forecast accuracy. This is a simple trend line, not a trained model."
            ),
            "growth_rate_percent": round(growth_rate, 2),
            "growth_direction": "Growing" if growth_rate > 2.0 else "Declining" if growth_rate < -2.0 else "Stable",
            "pattern_detected": "Recent daily baseline totals",
            "risk_factors": [],
            "business_impact": "Plan operations according to the mathematically projected trend.",
            "mathematical_reasoning": "Simple linear regression forecast on overall daily revenues.",
            "accuracy": None,
        },
        "model_used": "lr_fallback"
    }
