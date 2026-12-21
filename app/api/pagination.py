"""Shared helpers for bounded, deterministic list pagination.

List endpoints accept ``limit``/``offset`` and return a JSON array. The total
number of matching rows is reported in the ``X-Total-Count`` response header so
clients can page without guessing, and ``Link`` is not needed for simple UIs.
"""

from typing import Any, Sequence

from fastapi import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

TOTAL_COUNT_HEADER = "X-Total-Count"


async def paginate(
    db: AsyncSession, query, response: Response, limit: int, offset: int
) -> Sequence[Any]:
    """Run ``query`` for one page and set ``X-Total-Count`` for the full result.

    ``query`` must already be filtered (tenant scope included) and ordered by a
    unique, stable key so pages never overlap or skip rows.
    """
    total = await db.scalar(
        select(func.count()).select_from(
            query.order_by(None).limit(None).offset(None).subquery()
        )
    )
    response.headers[TOTAL_COUNT_HEADER] = str(total or 0)
    result = await db.scalars(query.limit(limit).offset(offset))
    return result.all()
