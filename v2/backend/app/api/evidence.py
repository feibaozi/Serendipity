from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.evidence.facts import get_fact_evidence


class EvidenceResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/evidence", tags=["evidence"])


def fact_daily_reader():
    return None


def fact_valuation_reader():
    return None


def fact_main_order_flow_reader():
    return None


@router.get("/facts", response_model=EvidenceResponse)
def fact_evidence(
    trade_date: str | None = Query(default=None, max_length=10),
    stock_code: str | None = Query(
        default=None,
        min_length=6,
        max_length=12,
        pattern=r"(?i)^\d{6}(?:\.(?:SH|SZ|BJ|XSHG|XSHE|XBSE))?$",
    ),
    stock_limit: int = Query(default=20, ge=1, le=200),
    published_daily_reader=Depends(fact_daily_reader),
    published_valuation_reader=Depends(fact_valuation_reader),
    published_main_order_flow_reader=Depends(fact_main_order_flow_reader),
) -> EvidenceResponse:
    try:
        data = get_fact_evidence(
            trade_date=trade_date,
            stock_code=stock_code,
            stock_limit=stock_limit,
            published_daily_reader=published_daily_reader,
            published_valuation_reader=published_valuation_reader,
            published_main_order_flow_reader=published_main_order_flow_reader,
        )
    except (ValueError, TypeError) as exc:
        return EvidenceResponse(ok=False, data=None, error=str(exc))
    return EvidenceResponse(ok=True, data=data, error=None)
