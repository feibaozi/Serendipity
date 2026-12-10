from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class AuditCategory(str, Enum):
    stock_basic = "stock_basic"
    history_state = "history_state"
    stock_daily = "stock_daily"
    financial = "financial"
    realtime_quote = "realtime_quote"
    market_breadth = "market_breadth"
    sector_daily = "sector_daily"
    capital_events = "capital_events"
    news_policy = "news_policy"
    commodity_overseas = "commodity_overseas"
    llm_json = "llm_json"


AuditStatus = Literal["passed", "degraded", "failed", "skipped"]
Recommendation = Literal["primary", "fallback", "manual", "disabled", "manual_review"]


class AuditProbeSpec(BaseModel):
    category: AuditCategory
    provider: str
    endpoint: str | None = None
    required_fields: list[str] = Field(default_factory=list)
    freshness_rule: str = "manual_review"


class AuditItemResult(BaseModel):
    category: AuditCategory
    provider: str
    endpoint: str | None = None
    status: AuditStatus
    latest_date: str | None = None
    row_count: int | None = None
    latency_ms: float | None = None
    connectivity_score: float = 0
    freshness_score: float = 0
    schema_score: float = 0
    sample_quality_score: float = 0
    latency_score: float = 0
    quota_stability_score: float = 0
    source_score: float = 0
    error_type: str | None = None
    error_message: str | None = None
    sample: dict[str, Any] = Field(default_factory=dict)
    recommendation: Recommendation = "manual_review"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditRunResult(BaseModel):
    run_id: str
    started_at: datetime
    finished_at: datetime | None = None
    overall_status: AuditStatus
    items: list[AuditItemResult]
    summary: dict[str, Any] = Field(default_factory=dict)
