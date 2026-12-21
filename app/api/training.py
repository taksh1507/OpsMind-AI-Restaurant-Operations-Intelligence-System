"""Training Router.

Provides on-demand model retraining endpoints for forecasting and customer segmentation.
"""

from app.core.errors import safe_error_detail
import logging as _module_logging
_module_logger = _module_logging.getLogger(__name__)

from typing import Optional, Dict, Any
import asyncio
import math
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.api.deps import get_current_user
from app.models import User
from app.ml.train_forecast import train_model
from app.ml.train_segmentation import train_customer_segmentation
from app.ml.segmentation_features import build_segmentation_features
from app.services.forecast_service import clear_forecast_model_cache

router = APIRouter(prefix="/ml", tags=["🏋️ Model Training"])


def _json_safe_float(value: Any) -> Optional[float]:
    """Return a JSON-compliant float, or None for NaN/Infinity/None.

    Starlette's JSONResponse encodes with ``allow_nan=False``, so a NaN or
    Infinity metric (which happens when a tenant has too little data for a
    holdout split) would otherwise raise and turn a successful retrain into a
    500. Surfacing ``null`` is the correct contract for "not computable".
    """
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


@router.post("/retrain", status_code=status.HTTP_200_OK)
async def retrain_models(
    model_type: Optional[str] = "all",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Trigger on-demand retraining of forecasting and/or customer segmentation models.
    
    Accepts model_type: "forecast", "segmentation", or "all".
    Saves incremented version files and updates manifest.json.
    """
    model_type = model_type.lower().strip()
    if model_type not in ("forecast", "segmentation", "all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid model_type. Must be 'forecast', 'segmentation', or 'all'."
        )

    tenant_id = current_user.tenant_id
    response_data: Dict[str, Any] = {
        "status": "success",
        "tenant_id": tenant_id
    }

    # 1. Retrain Forecast
    if model_type in ("forecast", "all"):
        try:
            forecast_res = await train_model(tenant_id=tenant_id, session=db)
            if not forecast_res:
                raise ValueError("Feature engineering pipeline returned no sales data for training.")
                
            # Invalidate forecast cache immediately
            clear_forecast_model_cache(tenant_id)
            
            # Generate and save backtest report for model performance tracking
            from app.ml.backtest import run_backtest
            import os
            try:
                results_df, _, _, _ = await run_backtest(tenant_id=tenant_id, session=db, num_weeks=8)
                report_dir = os.path.join(os.environ.get("OPSMIND_REPORTS_DIR", "reports"), str(tenant_id))
                os.makedirs(report_dir, exist_ok=True)
                results_df.to_csv(os.path.join(report_dir, "backtest.csv"), index=False)
            except Exception as e_bt:
                _module_logger.info(" ".join(str(value) for value in [f"Failed to generate backtest report during retraining: {e_bt}"]))
            
            response_data["forecast"] = {
                "version": forecast_res["version"],
                "mae": _json_safe_float(forecast_res["mae"]),
                "rmse": _json_safe_float(forecast_res["rmse"])
            }
        except ValueError as exc:
            # Expected data problem (e.g. no/too little sales history): say why.
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=safe_error_detail("Forecast training failed"),
            )

    # 2. Retrain Customer Segmentation
    if model_type in ("segmentation", "all"):
        try:
            df_features = await build_segmentation_features(db, tenant_id)
            # K-Means fitting + silhouette scoring is CPU-bound and synchronous;
            # offload to a worker thread so the event loop is not blocked.
            segmentation_res = await asyncio.to_thread(
                train_customer_segmentation, df_features, tenant_id
            )
            
            response_data["segmentation"] = {
                "version": segmentation_res["version"],
                "best_k": segmentation_res["best_k"],
                "silhouette_score": _json_safe_float(segmentation_res["silhouette_score"])
            }
        except ValueError as exc:
            # Expected when there are not enough repeat customers to cluster.
            if model_type == "segmentation":
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
            # In "all" mode the forecast result is still valid: report segmentation
            # as skipped instead of failing the whole request.
            response_data["segmentation"] = {"status": "skipped", "reason": str(exc)}
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=safe_error_detail("Segmentation training failed"),
            )

    return response_data
