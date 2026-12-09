"""Governed market-width adapter for the V2 fact table."""

from __future__ import annotations

from typing import Any

from app.data_history.market_breadth import (
    derive_market_breadth_from_stock_daily,
    upsert_market_breadth_records,
)
from app.data_history.source_governance import require_approved_baseline
from app.data_history.stock_daily import STOCK_DAILY_MARKET_SOURCES
from app.data_history.stock_limit_events import SOURCE_ID as LIMIT_EVENT_SOURCE_ID, get_broken_board_event_count


PRIMARY_MARKET_BREADTH_SOURCE = "derived/stock_daily_v2"


def fetch_and_write_market_breadth(
    trade_date: str,
    *,
    source_id: str = PRIMARY_MARKET_BREADTH_SOURCE,
    enforce_baseline: bool = True,
) -> dict[str, Any]:
    """Aggregate one date and write it only after the market-width gate passes.

    The first production slice intentionally uses the local stock daily fact
    table as an auditable aggregation source. It does not silently switch to
    a provider or invent an intraday broken-board count.
    """

    if source_id != PRIMARY_MARKET_BREADTH_SOURCE:
        raise ValueError(
            f"Unsupported market breadth adapter source: {source_id}; "
            f"expected {PRIMARY_MARKET_BREADTH_SOURCE}"
        )
    governance = None
    stock_governance = []
    if enforce_baseline:
        governance = require_approved_baseline("market_breadth", source_id)

    record = derive_market_breadth_from_stock_daily(
        trade_date,
    )
    if record is None:
        raise ValueError(f"No stock daily facts available for market breadth date: {trade_date}")
    derived_quality = record.get("_derived_quality") or {}
    if int(derived_quality.get("unverified_input_count") or 0):
        raise ValueError("Market breadth requires verified persisted daily facts")
    for input_source in record['derivation']['input_source_ids']:
        if input_source not in STOCK_DAILY_MARKET_SOURCES:
            raise ValueError(f"Unsupported persisted daily input: {input_source}")
        stock_governance.append({'category': 'stock_daily', 'source_id': input_source,
                                 'contract': 'persisted_daily_fact_v1', 'quality_status': 'passed'})
    broken_board_count = get_broken_board_event_count(trade_date)
    if broken_board_count is not None:
        record["broken_board_count"] = broken_board_count
        derivation = dict(record.get("derivation") or {})
        derivation["formula_version"] = "market_breadth_from_stock_daily_plus_limit_coverage_v2"
        derivation["broken_board_count"] = {
            "source_id": LIMIT_EVENT_SOURCE_ID,
            "rule": "COUNT(limit_type = 'broken_board')",
            "observed_event_count": broken_board_count,
        }
        record["derivation"] = derivation
        derived_quality = {
            **derived_quality,
            "capability_gaps": [
                gap for gap in (derived_quality.get("capability_gaps") or [])
                if gap != "broken_board_count"
            ],
        }
    record["_derived_quality"] = derived_quality
    capability_gaps = list(derived_quality.get("capability_gaps") or [])
    missing_inputs = []
    if int(derived_quality.get("missing_pct_change_count") or 0):
        missing_inputs.append("pct_change")
    if int(derived_quality.get("missing_amount_count") or 0):
        missing_inputs.append("amount")
    derivation = dict(record.get("derivation") or {})
    derivation["input_governance"] = stock_governance
    record["derivation"] = derivation
    quality_flags = [
        "derived_from_stock_daily_v2",
        *[f"source_capability_gap:{field}" for field in capability_gaps],
        *[f"input_field_gap:{field}" for field in missing_inputs],
    ]
    quality_status = "partial" if capability_gaps or missing_inputs else "passed"
    write = upsert_market_breadth_records(
        [record],
        source_id=source_id,
        data_version="market_breadth_from_stock_daily_plus_limit_coverage_v2",
        quality_status=quality_status,
        baseline_id=governance.get("baseline_id") if governance else None,
        source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
    )
    return {
        "status": "succeeded" if write.get("written_count") else "degraded",
        "trade_date": trade_date,
        "source_id": source_id,
        "governance": governance,
        "input_governance": stock_governance,
        "quality_status": quality_status,
        "quality_flags": quality_flags,
        "read": {
            "input_row_count": derived_quality.get("input_row_count", 0),
            "missing_pct_change_count": derived_quality.get("missing_pct_change_count", 0),
            "missing_amount_count": derived_quality.get("missing_amount_count", 0),
            "capability_gaps": capability_gaps,
        },
        "write": write,
    }
