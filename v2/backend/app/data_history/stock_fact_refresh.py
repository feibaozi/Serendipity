"""Refresh the stock-level source facts required by V2 scoring."""

from __future__ import annotations

from typing import Any, Callable

from app.data_history.capital_flow import fetch_capital_flow, persist_capital_flow
from app.data_history.corporate_actions import fetch_corporate_actions, persist_corporate_actions
from app.data_history.stock_valuation import fetch_stock_valuation, persist_stock_valuation


_FACT_SPECS: tuple[
    tuple[str, str, Callable[[str, str], dict[str, Any]], Callable[[dict[str, Any]], dict[str, Any]], str],
    ...,
] = (
    ("valuation", "stock_valuation_daily_v2", fetch_stock_valuation, persist_stock_valuation, "rows"),
    ("adjustment_factor", "stock_adjustment_factor_daily_v2", fetch_corporate_actions, persist_corporate_actions, "adj_rows"),
    ("capital_flow", "stock_moneyflow_daily_v2", fetch_capital_flow, persist_capital_flow, "stock_rows"),
)


def _required_status(name: str, result: dict[str, Any]) -> str:
    """Evaluate only the rows required by the V2 scoring gate."""

    date_results = list(result.get("date_results") or [])
    if not date_results:
        return "failed"
    if name == "valuation":
        complete = all(int(item.get("row_count") or 0) > 0 for item in date_results)
    elif name == "adjustment_factor":
        complete = all(int(item.get("adj_factor_rows") or 0) > 0 for item in date_results)
    else:
        complete = all(int(item.get("stock_rows") or 0) > 0 for item in date_results)
    return "passed" if complete else "partial"


def refresh_stock_facts(start_date: str, end_date: str) -> dict[str, Any]:
    """Fetch and persist all scoring source facts for an open-date range."""

    components: list[dict[str, Any]] = []
    for name, table_key, fetch, persist, row_key in _FACT_SPECS:
        try:
            fetched = fetch(start_date, end_date)
            required_status = _required_status(name, fetched)
            persisted = persist(fetched) if fetched.get("date_results") else {"writes_performed": False}
            date_results = list(fetched.get("date_results") or [])
            components.append({
                "name": name,
                "table_key": table_key,
                "status": required_status,
                "source_status": str(fetched.get("status") or "partial"),
                "expected_date_count": len(fetched.get("expected_dates") or date_results),
                "date_results": date_results,
                "row_count": len(fetched.get(row_key) or []),
                "writes_performed": bool(persisted.get("writes_performed")),
            })
        except Exception as exc:
            components.append({
                "name": name,
                "table_key": table_key,
                "status": "failed",
                "source_status": "failed",
                "expected_date_count": 0,
                "date_results": [],
                "row_count": 0,
                "writes_performed": False,
                "error": f"{exc.__class__.__name__}: {exc}"[:500],
            })

    statuses = {str(item.get("status") or "failed") for item in components}
    status = "succeeded" if statuses == {"passed"} else "failed" if statuses == {"failed"} else "partial"
    return {
        "status": status,
        "quality_status": "passed" if status == "succeeded" else status,
        "start_date": start_date,
        "end_date": end_date,
        "components": components,
        "writes_performed": any(bool(item.get("writes_performed")) for item in components),
    }


__all__ = ["refresh_stock_facts"]
