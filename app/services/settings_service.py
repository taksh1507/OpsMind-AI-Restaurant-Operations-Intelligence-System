"""Tenant Settings Service

Owner-managed, per-tenant AI/operational preferences: which the LLM model the AI
agent uses, whether AI insights and weather-aware reasoning are enabled, the
default city for weather lookups, and the restaurant's timezone (plus the
editable restaurant name, which lives on the Tenant row itself).

Settings rows are created lazily with sensible defaults the first time they are
read, so existing tenants need no data backfill. The AI-model default mirrors
the process-wide configured model (settings.nvidia_model), keeping behaviour
unchanged until an owner picks something else.
"""

import asyncio
import json
import os
import time
from typing import Any, Optional

import httpx

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Tenant, TenantSettings


_MODEL_DESCRIPTIONS = {
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": ("Nemotron 3 Nano 30B", "Fastest tested option; good for everyday insights."),
    "thinkingmachines/inkling-2-mini": ("Inkling 2 Mini", "Fast alternative."),
    "qwen/qwen4-35b-a3b": ("Qwen 4 35B", "Slower; for longer analysis."),
}


def model_label(model_id: str) -> str:
    return _MODEL_DESCRIPTIONS.get(model_id, (model_id, ""))[0]


def _default_model() -> str:
    """The process-wide configured model, used as the per-tenant default."""
    return settings.nvidia_model or "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"


def available_models() -> list[dict]:
    """Return the selectable models, guaranteeing the configured default is present.

    NVIDIA_AVAILABLE_MODELS controls the selectable list. The configured
    process default is included and moved to the front if it is absent.
    """
    default_id = _default_model()
    models = []
    for model_id in settings.nvidia_available_models:
        label, description = _MODEL_DESCRIPTIONS.get(
            model_id, (model_id, "Configured NVIDIA model.")
        )
        models.append({"id": model_id, "label": label, "description": description})
    if not any(m["id"] == default_id for m in models):
        models.insert(
            0,
            {
                "id": default_id,
                "label": default_id,
                "description": "Configured default model.",
            },
        )
    return models


def available_model_ids() -> set[str]:
    """Set of model IDs an owner is allowed to select."""
    return {m["id"] for m in available_models()}


async def get_or_create_settings(
    session: AsyncSession, tenant_id: int
) -> TenantSettings:
    """Fetch this tenant's settings row, creating it with defaults if absent."""
    result = await session.execute(
        select(TenantSettings).where(TenantSettings.tenant_id == tenant_id)
    )
    row = result.scalar_one_or_none()
    if row is not None:
        return row

    row = TenantSettings(
        tenant_id=tenant_id,
        ai_model=_default_model(),
        ai_insights_enabled=True,
        weather_enabled=settings.weather_enabled,
        default_city=None,
        timezone="America/New_York",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def build_settings_view(session: AsyncSession, tenant_id: int) -> dict:
    """Assemble the owner-facing settings payload (tenant name + prefs + models)."""
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError("Tenant not found")
    prefs = await get_or_create_settings(session, tenant_id)
    return {
        "restaurant_name": tenant.name,
        "timezone": prefs.timezone,
        "ai_model": prefs.ai_model,
        "ai_insights_enabled": prefs.ai_insights_enabled,
        "weather_enabled": prefs.weather_enabled,
        "default_city": prefs.default_city,
        "available_models": available_models(),
    }


async def update_settings(
    session: AsyncSession,
    tenant_id: int,
    *,
    restaurant_name: Optional[str] = None,
    timezone: Optional[str] = None,
    ai_model: Optional[str] = None,
    ai_insights_enabled: Optional[bool] = None,
    weather_enabled: Optional[bool] = None,
    default_city: Optional[str] = None,
) -> dict:
    """Apply a partial update to the tenant's settings (and restaurant name).

    Raises ValueError if ai_model is not one of the selectable model IDs.
    Returns the refreshed settings view.
    """
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError("Tenant not found")
    prefs = await get_or_create_settings(session, tenant_id)

    if ai_model is not None:
        if ai_model not in available_model_ids():
            raise ValueError(f"Unknown AI model: {ai_model}")
        prefs.ai_model = ai_model
    if timezone is not None:
        prefs.timezone = timezone
    if ai_insights_enabled is not None:
        prefs.ai_insights_enabled = ai_insights_enabled
    if weather_enabled is not None:
        prefs.weather_enabled = weather_enabled
    if default_city is not None:
        # Normalise empty string to NULL so "clear the city" round-trips cleanly.
        prefs.default_city = default_city.strip() or None
    if restaurant_name is not None:
        name = restaurant_name.strip()
        if not name:
            raise ValueError("Restaurant name cannot be empty")
        tenant.name = name

    await session.commit()
    return await build_settings_view(session, tenant_id)


# --- Helpers used by the AI agent wiring -----------------------------------


async def resolve_ai_model(session: AsyncSession, tenant_id: int) -> str:
    """Return the model this tenant's AI calls should use (falls back to default)."""
    prefs = await get_or_create_settings(session, tenant_id)
    return prefs.ai_model or _default_model()


async def get_ai_flags(session: AsyncSession, tenant_id: int) -> TenantSettings:
    """Return the tenant's settings row so callers can read feature toggles."""
    return await get_or_create_settings(session, tenant_id)


async def _probe_model(client: httpx.AsyncClient, url: str, headers: dict, model: str, timeout: float) -> dict:
    started = time.perf_counter()
    result: dict[str, Any] = {"model": model, "label": model_label(model), "status": None, "seconds": 0.0, "json_valid": False, "error": None}
    try:
        resp = await client.post(
            url,
            headers=headers,
            json={
                "model": model,
                "max_tokens": 120,
                "messages": [{"role": "user", "content": 'Reply with only this JSON: {"ok": true}'}],
            },
            timeout=timeout,
        )
        result["status"] = resp.status_code
        if resp.status_code != 200:
            result["error"] = {404: "Model not available for this key", 410: "Model has been retired"}.get(resp.status_code, f"HTTP {resp.status_code}")
        else:
            content = (resp.json()["choices"][0]["message"].get("content") or "").strip()
            try:
                json.loads(content)
                result["json_valid"] = True
            except ValueError:
                result["error"] = "Reply was not valid JSON" if content else "Empty reply"
    except httpx.TimeoutException:
        result["error"] = f"No reply within {timeout:.0f}s"
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        result["error"] = "Request failed"
    result["seconds"] = round(time.perf_counter() - started, 2)
    return result


async def test_models(timeout: float = 30.0, transport: Optional[httpx.AsyncBaseTransport] = None) -> list[dict]:
    """Time one tiny JSON request against every selectable model, in parallel.

    Fastest valid-JSON model first. Raises AIUnavailableError when no key is set.
    """
    from app.core.errors import AIUnavailableError

    api_key = os.getenv("NVIDIA_API_KEY") or settings.nvidia_api_key
    if not api_key:
        raise AIUnavailableError()
    url = settings.nvidia_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(transport=transport) as client:
        rows = await asyncio.gather(
            *[_probe_model(client, url, headers, m, timeout) for m in settings.nvidia_available_models]
        )
    return sorted(rows, key=lambda r: (not r["json_valid"], r["seconds"]))
