"""Read-only capability probe for historical order-level evidence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


PROBE_VERSION = "order_source_probe_v1"
REQUIRED_ORDER_FIELDS = (
    "order_timestamp",
    "order_status",
    "order_quantity",
    "filled_quantity",
    "queue_evidence",
    "partial_fill_rule",
)

_CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "source_id": "tushare/daily",
        "label": "Tushare daily",
        "kind": "historical_daily_bar",
        "supported_fields": (
            "trade_date",
            "stock_code",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "amount",
        ),
        "notes": "可提供日线估值，不提供订单时点、委托/成交数量或排队证据。",
    },
    {
        "source_id": "tushare/limit_list_d",
        "label": "Tushare limit_list_d",
        "kind": "historical_limit_event",
        "supported_fields": (
            "trade_date",
            "stock_code",
            "limit_type",
            "first_time",
            "last_time",
            "open_times",
        ),
        "notes": "可提供涨跌停观察事件，不等于订单成交回报或队列撮合。",
    },
    {
        "source_id": "local/backtest_order_fact_v2",
        "label": "本地订单事实表",
        "kind": "explicit_fact_store",
        "supported_fields": REQUIRED_ORDER_FIELDS,
        "notes": "这是受控写入目标，不是外部订单来源；不能据此证明已有真实订单数据。",
    },
)


def list_order_source_probe_candidates() -> list[dict[str, Any]]:
    """Return the registered candidates without calling any source."""

    return [
        {
            "source_id": str(candidate["source_id"]),
            "label": str(candidate["label"]),
            "kind": str(candidate["kind"]),
            "supported_fields": list(candidate["supported_fields"]),
            "notes": str(candidate["notes"]),
        }
        for candidate in _CANDIDATES
    ]


def run_order_source_probe() -> dict[str, Any]:
    """Compare registered source capabilities with order-fact requirements.

    This is intentionally a schema/capability probe. It performs no network
    request and never writes an order fact or changes a backtest run.
    """

    results: list[dict[str, Any]] = []
    required = set(REQUIRED_ORDER_FIELDS)
    for candidate in _CANDIDATES:
        source_id = str(candidate["source_id"])
        supported = {str(field) for field in candidate["supported_fields"]}
        missing = sorted(required - supported)
        if source_id.startswith("local/"):
            status = "not_an_external_source"
            usable = False
        elif missing:
            status = "unsupported"
            usable = False
        else:
            status = "ready_for_review"
            usable = True
        results.append(
            {
                "source_id": source_id,
                "label": str(candidate["label"]),
                "kind": str(candidate["kind"]),
                "status": status,
                "usable_for_order_replay": usable,
                "supported_fields": sorted(supported),
                "missing_required_fields": missing,
                "notes": str(candidate["notes"]),
            }
        )

    ready = [row for row in results if row["usable_for_order_replay"]]
    return {
        "version": PROBE_VERSION,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "required_fields": list(REQUIRED_ORDER_FIELDS),
        "status": "ready_for_review" if ready else "blocked",
        "strict_ready": bool(ready),
        "candidate_count": len(results),
        "usable_candidate_count": len(ready),
        "results": results,
        "network_requests_performed": False,
        "writes_performed": False,
        "future_data_used": False,
        "blocking_reasons": [] if ready else ["no_external_order_source_supports_required_fields"],
        "next_step": (
            "对可用候选执行真实只读字段与覆盖探针"
            if ready
            else "补充具备订单时点、成交数量、排队或撮合证据的外部订单源"
        ),
    }
