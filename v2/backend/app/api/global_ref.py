"""06 External Reference REST API (/api/v2/global-ref/*, Package E5).

Exposes 4 routes:
- GET  /api/v2/global-ref/catalog   (0 LLM, read-only search across 6 external categories)
- GET  /api/v2/global-ref/detail    (0 LLM, full series + rule reading + local news + glassbox)
- POST /api/v2/global-ref/snapshots (0 LLM, batch up to 20 lightweight bubble summaries)
- POST /api/v2/global-ref/ai-brief  (paid LLM, strictly enforces confirm_paid_llm=true else 403)
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.global_ref.ai_brief import run_global_ref_ai_brief
from app.global_ref.impact_rules import evaluate_rule_reading, search_related_local_news
from app.global_ref.queries import (
    CATEGORY_LABELS,
    get_item_detail,
    get_item_snapshot,
    search_catalog,
)

CategoryLiteral = Literal[
    "commodity",
    "shipping_energy",
    "us_equity",
    "hk_ccass",
    "tariff_sanction",
    "macro_rate",
]

router = APIRouter(prefix="/global-ref", tags=["global-ref"])


class GlobalRefResponse(BaseModel):
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None


class SnapshotItemSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: CategoryLiteral
    key: str = Field(min_length=1, max_length=120)


class SnapshotsBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SnapshotItemSpec] = Field(default_factory=list, max_length=20)


class GlobalRefAiBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: CategoryLiteral
    key: str = Field(min_length=1, max_length=120)
    user_question: str | None = Field(default=None, max_length=400)
    confirm_paid_llm: bool = False


@router.get("/catalog", response_model=GlobalRefResponse)
def api_global_ref_catalog(
    category: CategoryLiteral = Query(default="commodity"),
    q: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=20, ge=1, le=60),
) -> GlobalRefResponse:
    try:
        items = search_catalog(category, q=q, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return GlobalRefResponse(
        ok=True,
        data={
            "category": category,
            "category_label": CATEGORY_LABELS[category],
            "query": q or "",
            "count": len(items),
            "items": items,
            "writes_performed": False,
            "llm_calls": 0,
        },
        error=None,
    )


@router.get("/detail", response_model=GlobalRefResponse)
def api_global_ref_detail(
    category: CategoryLiteral = Query(...),
    key: str = Query(..., min_length=1, max_length=120),
    series_limit: int = Query(default=260, ge=10, le=1000),
) -> GlobalRefResponse:
    try:
        detail = get_item_detail(category, key, series_limit=series_limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rule_reading = evaluate_rule_reading(detail)
    related_news = search_related_local_news(
        category, key, str(detail.get("label") or key), limit=5
    )
    return GlobalRefResponse(
        ok=True,
        data={
            **detail,
            "category_label": CATEGORY_LABELS[category],
            "rule_reading": rule_reading,
            "related_news": related_news,
            "writes_performed": False,
            "llm_calls": 0,
        },
        error=None,
    )


@router.post("/snapshots", response_model=GlobalRefResponse)
def api_global_ref_snapshots(payload: SnapshotsBatchRequest) -> GlobalRefResponse:
    snapshots: list[dict[str, Any]] = []
    for item in payload.items[:20]:
        snapshots.append(get_item_snapshot(item.category, item.key))
    return GlobalRefResponse(
        ok=True,
        data={
            "count": len(snapshots),
            "snapshots": snapshots,
            "writes_performed": False,
            "llm_calls": 0,
        },
        error=None,
    )


@router.post("/ai-brief", response_model=GlobalRefResponse)
def api_global_ref_ai_brief(payload: GlobalRefAiBriefRequest) -> GlobalRefResponse:
    if payload.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before triggering paid LLM external reference brief",
        )
    res = run_global_ref_ai_brief(
        payload.category,
        payload.key,
        user_question=payload.user_question,
    )
    return GlobalRefResponse(**res)
