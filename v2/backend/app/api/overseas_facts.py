from __future__ import annotations

from fastapi import APIRouter, Query

from app.data_history.overseas_facts import (
    get_overseas_fact_catalog,
    get_overseas_fact_coverage,
)
from app.data_history.overseas_fact_metrics import get_overseas_fact_metrics
from app.data_history.overseas_fact_linkage import get_overseas_fact_context_links
from app.data_history.overseas_fact_replay import inspect_overseas_fact_replay_readiness

from pydantic import BaseModel


class OverseasFactsResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


router = APIRouter(prefix="/overseas-facts", tags=["overseas-facts"])


@router.get("/catalog", response_model=OverseasFactsResponse)
def overseas_fact_catalog() -> OverseasFactsResponse:
    return OverseasFactsResponse(ok=True, data={"series": get_overseas_fact_catalog()}, error=None)


@router.get("/coverage", response_model=OverseasFactsResponse)
def overseas_fact_coverage(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    series_id: str | None = Query(default=None, max_length=30),
) -> OverseasFactsResponse:
    try:
        data = get_overseas_fact_coverage(start_date, end_date, series_id=series_id)
    except (ValueError, TypeError) as exc:
        return OverseasFactsResponse(ok=False, data=None, error=str(exc))
    return OverseasFactsResponse(ok=True, data=data, error=None)


@router.get("/metrics", response_model=OverseasFactsResponse)
def overseas_fact_metrics(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    series_id: str | None = Query(default=None, max_length=30),
) -> OverseasFactsResponse:
    try:
        data = get_overseas_fact_metrics(start_date, end_date, series_id=series_id)
    except (ValueError, TypeError) as exc:
        return OverseasFactsResponse(ok=False, data=None, error=str(exc))
    return OverseasFactsResponse(ok=True, data=data, error=None)


@router.get("/context-links", response_model=OverseasFactsResponse)
def overseas_fact_context_links(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    series_id: str | None = Query(default=None, max_length=30),
    target_type: str | None = Query(default=None, max_length=30),
    target_id: str | None = Query(default=None, max_length=200),
) -> OverseasFactsResponse:
    try:
        data = get_overseas_fact_context_links(
            start_date,
            end_date,
            series_id=series_id,
            target_type=target_type,
            target_id=target_id,
        )
    except (ValueError, TypeError) as exc:
        return OverseasFactsResponse(ok=False, data=None, error=str(exc))
    return OverseasFactsResponse(ok=True, data=data, error=None)


@router.get("/replay-readiness", response_model=OverseasFactsResponse)
def overseas_fact_replay_readiness(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    as_of_date: str = Query(..., min_length=8, max_length=20),
) -> OverseasFactsResponse:
    try:
        data = inspect_overseas_fact_replay_readiness(
            start_date,
            end_date,
            as_of_date=as_of_date,
        )
    except (ValueError, TypeError) as exc:
        return OverseasFactsResponse(ok=False, data=None, error=str(exc))
    return OverseasFactsResponse(ok=True, data=data, error=None)


__all__ = ["router"]
