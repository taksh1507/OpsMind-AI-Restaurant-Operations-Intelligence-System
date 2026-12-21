"""Training Router.

Provides on-demand model retraining endpoints for forecasting and customer segmentation.
"""

from app.core.errors import safe_error_detail
import logging as _module_logging
_module_logger = _module_logging.getLogger(__name__)

from typing import Optional, Dict, Any
import asyncio
import math
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import get_db
from app.api.deps import get_current_manager
from app.models import User, TrainingJob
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


VALID_MODEL_TYPES = ("forecast", "segmentation", "all")
# A job that has not progressed for this long (e.g. its worker died) is stale and
# must not block new training requests for the tenant.
STALE_JOB_AFTER = timedelta(minutes=30)
# Strong references so fire-and-forget tasks are not garbage collected mid-run.
_background_tasks: set = set()


class TrainingError(Exception):
    """A training failure with the HTTP status/message to report."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def run_training(db: AsyncSession, tenant_id: int, model_type: str) -> Dict[str, Any]:
    """Train the requested models for one tenant and return the result payload."""
    response_data: Dict[str, Any] = {"status": "success", "tenant_id": tenant_id}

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
                "rmse": _json_safe_float(forecast_res["rmse"]),
            }
        except ValueError as exc:
            # Expected data problem (e.g. no/too little sales history): say why.
            raise TrainingError(status.HTTP_400_BAD_REQUEST, str(exc))
        except Exception:
            raise TrainingError(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                safe_error_detail("Forecast training failed"),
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
                "silhouette_score": _json_safe_float(segmentation_res["silhouette_score"]),
            }
        except ValueError as exc:
            # Expected when there are not enough repeat customers to cluster.
            if model_type == "segmentation":
                raise TrainingError(status.HTTP_400_BAD_REQUEST, str(exc))
            # In "all" mode the forecast result is still valid: report
            # segmentation as skipped instead of failing the whole request.
            response_data["segmentation"] = {"status": "skipped", "reason": str(exc)}
        except Exception:
            raise TrainingError(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                safe_error_detail("Segmentation training failed"),
            )

    return response_data


def _serialize(job: TrainingJob) -> Dict[str, Any]:
    return {
        "job_id": job.id,
        "tenant_id": job.tenant_id,
        "model_type": job.model_type,
        "status": job.status,
        "result": job.result,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


async def _execute_job(session_factory, job_id: str, tenant_id: int, model_type: str) -> None:
    """Background worker: run training with its own DB session and record the outcome."""
    async with session_factory() as session:
        await session.execute(
            update(TrainingJob).where(TrainingJob.id == job_id)
            .values(status="running", started_at=datetime.now(timezone.utc))
        )
        await session.commit()
        status_value, result, error = "succeeded", None, None
        try:
            result = await run_training(session, tenant_id, model_type)
        except TrainingError as exc:
            status_value, error = "failed", exc.detail
        except Exception:
            _module_logger.exception("Background training job %s crashed", job_id)
            status_value, error = "failed", "Training failed unexpectedly."
        await session.rollback()
        await session.execute(
            update(TrainingJob).where(TrainingJob.id == job_id).values(
                status=status_value, result=result, error=error,
                finished_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()


@router.post("/retrain", status_code=status.HTTP_202_ACCEPTED)
async def retrain_models(
    model_type: Optional[str] = "all",
    wait: bool = False,
    current_user: User = Depends(get_current_manager),
    db: AsyncSession = Depends(get_db),
):
    """Retrain forecasting and/or customer segmentation models.

    Training is slow, so by default this queues a background job and returns
    ``202`` with a ``job_id``; poll ``GET /ml/retrain/{job_id}`` for the outcome.
    Pass ``wait=true`` to train inline and get the result in this response.
    Only one job per restaurant can be active at a time (``409`` otherwise).
    """
    model_type = (model_type or "all").lower().strip()
    if model_type not in VALID_MODEL_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid model_type. Must be 'forecast', 'segmentation', or 'all'.",
        )
    tenant_id = current_user.tenant_id

    if wait:
        try:
            result = await run_training(db, tenant_id, model_type)
        except TrainingError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        return JSONResponse(status_code=status.HTTP_200_OK, content=result)

    # Fail jobs whose worker died so they cannot block this tenant forever.
    stale_before = datetime.now(timezone.utc) - STALE_JOB_AFTER
    await db.execute(
        update(TrainingJob)
        .where(
            TrainingJob.tenant_id == tenant_id,
            TrainingJob.status.in_(("queued", "running")),
            TrainingJob.updated_at < stale_before,
        )
        .values(status="failed", error="Job abandoned (worker stopped).",
                finished_at=datetime.now(timezone.utc))
    )
    job = TrainingJob(id=uuid.uuid4().hex, tenant_id=tenant_id, model_type=model_type, status="queued")
    db.add(job)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        active = await db.scalar(
            select(TrainingJob).where(
                TrainingJob.tenant_id == tenant_id,
                TrainingJob.status.in_(("queued", "running")),
            )
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A training job is already in progress (job_id={active.id})." if active
            else "A training job is already in progress.",
        )

    session_factory = async_sessionmaker(db.bind, class_=AsyncSession, expire_on_commit=False)
    task = asyncio.create_task(_execute_job(session_factory, job.id, tenant_id, model_type))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return {"job_id": job.id, "status": "queued", "model_type": model_type,
            "status_url": f"/api/v1/ml/retrain/{job.id}"}


@router.get("/retrain/{job_id}")
async def get_training_job(
    job_id: str,
    current_user: User = Depends(get_current_manager),
    db: AsyncSession = Depends(get_db),
):
    """Status and result of one training job (this restaurant's jobs only)."""
    job = await db.scalar(
        select(TrainingJob).where(
            TrainingJob.id == job_id, TrainingJob.tenant_id == current_user.tenant_id
        ).execution_options(populate_existing=True)
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training job not found.")
    return _serialize(job)


@router.get("/jobs")
async def list_training_jobs(
    limit: int = 10,
    current_user: User = Depends(get_current_manager),
    db: AsyncSession = Depends(get_db),
):
    """Most recent training jobs for this restaurant."""
    limit = max(1, min(limit, 50))
    rows = (
        await db.scalars(
            select(TrainingJob)
            .where(TrainingJob.tenant_id == current_user.tenant_id)
            .order_by(TrainingJob.created_at.desc(), TrainingJob.id.desc())
            .limit(limit)
            .execution_options(populate_existing=True)
        )
    ).all()
    return [_serialize(job) for job in rows]
