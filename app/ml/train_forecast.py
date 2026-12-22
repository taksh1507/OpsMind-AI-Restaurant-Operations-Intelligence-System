"""ML Forecast Training Pipeline.

Trains an XGBRegressor model on daily restaurant sales features,
evaluates on a 14-day holdout split, prints performance and feature
importances, and serializes the model using joblib.
"""

import logging as _module_logging
_module_logger = _module_logging.getLogger(__name__)

import os
import asyncio
import argparse
import json
import joblib
import pandas as pd
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool
from xgboost import XGBRegressor

from app.models.base import Base
from app.models.tenant import Tenant, SubscriptionStatus
from app.models.sales import Sale, SaleItem, PaymentMethod
from app.ml.features import build_training_frame
from app.ml.eval import (
    FEATURE_COLS,
    compute_naive_baseline,
    linear_holdout_predictions,
    score_model,
)


async def train_model(
    csv_path: str = "tests/data/kaggle_restaurant_sales.csv",
    tenant_id: int = 1,
    session: AsyncSession = None,
    version: int = None,
    reason: str = "manual"
) -> dict:
    """Seed DB (if session not provided), build training frame, train XGBoost model, evaluate, and save.
    
    Args:
        csv_path: Path to the sales CSV dataset (only used if session is None)
        tenant_id: Restaurant tenant ID
        session: Active database session (if None, an in-memory SQLite is used and seeded)
        version: Version number to save the model under (auto-calculated if None)
    """
    if session is not None:
        _module_logger.info(" ".join(str(value) for value in ["Running feature engineering pipeline on active DB session..."]))
        df = await build_training_frame(tenant_id=tenant_id, session=session)
    else:
        if not os.path.exists(csv_path):
            _module_logger.info(" ".join(str(value) for value in [f"Error: CSV file not found at: {csv_path}"]))
            return {}

        _module_logger.info(" ".join(str(value) for value in ["Initializing in-memory database..."]))
        engine = create_async_engine(
            "sqlite+aiosqlite:///:memory:",
            poolclass=StaticPool,
            future=True,
        )
        
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            
        async_session = async_sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        
        async with async_session() as temp_session:
            _module_logger.info(" ".join(str(value) for value in ["Seeding database with restaurant sales history..."]))
            tenant = Tenant(
                id=tenant_id,
                tenant_id=f"restaurant-{tenant_id}",
                name=f"Restaurant {tenant_id}",
                subscription_status=SubscriptionStatus.ACTIVE
            )
            temp_session.add(tenant)
            await temp_session.commit()
            
            csv_df = pd.read_csv(csv_path)
            grouped_sales = csv_df.groupby("date")
            
            for date_str, group in grouped_sales:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                total_amount = sum(row["quantity"] * row["unit_price"] for _, row in group.iterrows())
                
                sale = Sale(
                    tenant_id=tenant_id,
                    total_amount=Decimal(str(round(total_amount, 2))),
                    tax_amount=Decimal("0.00"),
                    payment_method=PaymentMethod.CASH,
                    timestamp=dt
                )
                temp_session.add(sale)
                await temp_session.flush()
                
                for _, row in group.iterrows():
                    sale_item = SaleItem(
                        tenant_id=tenant_id,
                        sale_id=sale.id,
                        menu_item_id=int(row["item_id"]),
                        quantity=int(row["quantity"]),
                        unit_price_at_sale=Decimal(str(row["unit_price"]))
                    )
                    temp_session.add(sale_item)
                    
            await temp_session.commit()
            
            _module_logger.info(" ".join(str(value) for value in ["Running feature engineering pipeline..."]))
            df = await build_training_frame(tenant_id=tenant_id, session=temp_session)
            
        await engine.dispose()
    
    if df.empty:
        _module_logger.info(" ".join(str(value) for value in ["Error: Feature engineering pipeline returned no data."]))
        return {}

    # Offload the CPU-bound fit/eval/serialize step to a worker thread so the
    # blocking XGBoost training does not stall the async event loop.
    return await asyncio.to_thread(
        _fit_and_save_model, df, tenant_id, version, reason
    )


def _fit_and_save_model(
    df: pd.DataFrame,
    tenant_id: int,
    version: int = None,
    reason: str = "manual",
) -> dict:
    """Train, evaluate, and serialize the forecast model (CPU-bound).

    Split out of train_model so the blocking XGBoost fit runs off the event
    loop via asyncio.to_thread. Operates purely on the prepared feature frame.
    """
    # Define features and target
    feature_cols = list(FEATURE_COLS)

    # Holdout Split: last 14 days per item. Items with 14 or fewer rows have no
    # room for a holdout, so they go entirely into training; without this guard
    # train_size goes negative and silently pushes real data into the test set.
    train_dfs = []
    test_dfs = []

    items = sorted(df["item_id"].unique())
    for item_id in items:
        item_df = df[df["item_id"] == item_id].sort_values("date").reset_index(drop=True)
        if len(item_df) <= 14:
            train_dfs.append(item_df)
            continue
        train_size = len(item_df) - 14
        train_dfs.append(item_df.iloc[:train_size])
        test_dfs.append(item_df.iloc[train_size:])

    train_df = (
        pd.concat(train_dfs).reset_index(drop=True)
        if train_dfs else pd.DataFrame(columns=df.columns)
    )
    test_df = (
        pd.concat(test_dfs).reset_index(drop=True)
        if test_dfs else pd.DataFrame(columns=df.columns)
    )

    if train_df.empty:
        _module_logger.info(" ".join(str(value) for value in ["Error: Not enough data remaining to train after the holdout split."]))
        return {}

    X_train = train_df[feature_cols]
    y_train = train_df["revenue"]

    _module_logger.info(" ".join(str(value) for value in [f"Training XGBRegressor on {len(X_train)} samples..."]))
    # Controlling depth and estimators for regularization on a small dataset
    model = XGBRegressor(
        n_estimators=100,
        max_depth=3,
        learning_rate=0.08,
        random_state=42,
        n_jobs=-1
    )

    model.fit(X_train, y_train)

    # Score three methods on the same holdout (the last 14 days of each item):
    #   naive  = same day last week, linear = per-item trend, xgb = this model.
    # The model is only trusted for forecasts if it beats BOTH simple methods.
    lr_mae = lr_rmse = float("nan")
    mean_actual = float("nan")
    if not test_df.empty:
        X_test = test_df[feature_cols]
        y_test = test_df["revenue"]
        y_pred = model.predict(X_test)
        mae, rmse = score_model(y_test.tolist(), y_pred.tolist())
        naive_mae, naive_rmse = score_model(
            y_test.tolist(), compute_naive_baseline(test_df)
        )
        lr_true, lr_pred = linear_holdout_predictions(train_df, test_df)
        lr_mae, lr_rmse = score_model(lr_true, lr_pred)
        mean_actual = float(y_test.mean())
    else:
        _module_logger.info(" ".join(str(value) for value in ["Warning: no holdout samples available; skipping evaluation."]))
        mae, rmse = float("nan"), float("nan")
        naive_mae, naive_rmse = float("nan"), float("nan")

    scored = {"xgb": mae, "naive": naive_mae, "linear": lr_mae}
    valid = {k: v for k, v in scored.items() if v == v}
    best_method = min(valid, key=valid.get) if valid else "none"
    usable = best_method == "xgb"
    wape = (mae / mean_actual) if mean_actual == mean_actual and mean_actual > 0 else float("nan")
    naive_wape = (naive_mae / mean_actual) if mean_actual == mean_actual and mean_actual > 0 else float("nan")
    data_days = int(df["date"].nunique())

    _module_logger.info(" ".join(str(value) for value in ["\n" + "=" * 55]))
    _module_logger.info(" ".join(str(value) for value in ["              XGBOOST FORECASTER PERFORMANCE"]))
    _module_logger.info(" ".join(str(value) for value in ["=" * 55]))
    _module_logger.info(" ".join(str(value) for value in [f"Model MAE:          {mae:.2f} (Naive baseline {naive_mae:.2f})"]))
    _module_logger.info(" ".join(str(value) for value in [f"Model RMSE:         {rmse:.2f} (Naive baseline {naive_rmse:.2f})"]))
    _module_logger.info(" ".join(str(value) for value in ["-" * 55]))

    _module_logger.info(" ".join(str(value) for value in ["Feature Importances:"]))
    importances = model.feature_importances_
    for col, imp in sorted(zip(feature_cols, importances), key=lambda x: x[1], reverse=True):
        _module_logger.info(" ".join(str(value) for value in [f"  {col:<28}: {imp:.4f}"]))
    # Serialize model using manifest_helper
    from app.ml.manifest_helper import _tenant_dir, get_next_version, update_manifest

    if version is None:
        version = get_next_version(tenant_id, "forecast")

    model_dir = _tenant_dir(tenant_id)
    os.makedirs(model_dir, exist_ok=True)
    filename = f"forecast_v{version}.pkl"
    model_path = os.path.join(model_dir, filename)

    # Save the model
    joblib.dump(model, model_path)

    # Update manifest
    update_manifest(tenant_id, "forecast", filename, reason=reason)

    # Sidecar: which inputs the model expects and how well it did. Serving only
    # trusts a model whose sidecar says it beat the simple methods.
    def _num(x):
        return None if x != x else float(x)

    sidecar = {
        "features": feature_cols,
        "usable": bool(usable),
        "best_method": best_method,
        "mae": _num(mae), "rmse": _num(rmse),
        "naive_mae": _num(naive_mae), "linear_mae": _num(lr_mae),
        "typical_error_percent": None if wape != wape else round(wape * 100, 1),
        "naive_error_percent": None if naive_wape != naive_wape else round(naive_wape * 100, 1),
        "holdout_days": 14,
        "data_days": data_days,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    with open(os.path.join(model_dir, f"forecast_v{version}.json"), "w") as fh:
        json.dump(sidecar, fh, indent=2)

    _module_logger.info(" ".join(str(value) for value in ["-" * 55]))
    _module_logger.info(" ".join(str(value) for value in [f"Successfully saved trained model to: {model_path}"]))
    _module_logger.info(" ".join(str(value) for value in ["=" * 55 + "\n"]))

    return {
        "status": "success",
        "version": version,
        "mae": float(mae),
        "rmse": float(rmse),
        "naive_mae": float(naive_mae),
        "naive_rmse": float(naive_rmse),
        "linear_mae": float(lr_mae),
        "best_method": best_method,
        "usable": bool(usable),
        "typical_error_percent": sidecar["typical_error_percent"],
        "data_days": data_days,
        "model_path": model_path
    }



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train forecasting model.")
    parser.add_argument(
        "--csv",
        type=str,
        default="tests/data/kaggle_restaurant_sales.csv",
        help="Path to the sales dataset CSV (default: tests/data/kaggle_restaurant_sales.csv)"
    )
    parser.add_argument(
        "--tenant",
        type=int,
        default=1,
        help="Tenant ID to save model under (default: 1)"
    )
    args = parser.parse_args()
    asyncio.run(train_model(args.csv, args.tenant))
