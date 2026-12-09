"""Run a repeatable read-only stability check for the Choice sector path."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_history.trade_calendar import get_open_trade_dates
from app.market_universe.full_sector_audit import run_full_market_sector_audit


def _status(value: Any) -> str:
    normalized = str(value or "").lower()
    if normalized in {"passed", "verified", "ready", "succeeded"}:
        return "passed"
    if normalized in {"partial", "degraded", "pending", "empty", "calendar_missing"}:
        return "degraded"
    return "failed"


def _overall_status(statuses: list[str]) -> str:
    statuses = [status for status in statuses if status != "not_applicable"]
    if any(status == "failed" for status in statuses):
        return "failed"
    if any(status == "degraded" for status in statuses):
        return "degraded"
    return "passed" if statuses else "failed"


def resolve_trade_dates(
    *,
    dates: list[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    date_loader: Callable[..., list[str]] = get_open_trade_dates,
) -> list[str]:
    explicit = [str(value).strip() for value in (dates or []) if str(value).strip()]
    if explicit:
        if start_date or end_date:
            raise ValueError("不能同时使用 --date 和 --start-date/--end-date")
        normalized = list(dict.fromkeys(explicit))
    else:
        if not start_date or not end_date:
            raise ValueError("必须提供 --date，或同时提供 --start-date 和 --end-date")
        normalized = [str(value) for value in date_loader(start_date, end_date, market="CN_A_SHARE")]
    if not normalized:
        raise ValueError("指定范围内没有开市日")
    if len(normalized) > 31:
        raise ValueError("稳定性检查最多支持 31 个交易日")
    return normalized


def build_stability_report(
    trade_dates: list[str],
    *,
    audit_runner: Callable[..., dict[str, Any]] = run_full_market_sector_audit,
    sample_sector_limit: int = 3,
    sample_member_limit: int = 5,
) -> dict[str, Any]:
    """Run one local Choice audit per date and produce one decision report."""

    date_results: list[dict[str, Any]] = []
    for trade_date in trade_dates:
        if not get_open_trade_dates(trade_date, trade_date, market="CN_A_SHARE"):
            date_results.append(
                {
                    "trade_date": trade_date,
                    "status": "not_applicable",
                    "audit_status": "not_applicable",
                    "source_ids": [],
                    "source_statuses": {},
                    "invalid_source_ids": [],
                    "daily_coverage_pct": None,
                    "membership_coverage_pct": None,
                    "writes_performed": False,
                    "reason": "target_date_not_open",
                }
            )
            continue
        report = audit_runner(
            trade_dates=[trade_date],
            sample_sector_limit=sample_sector_limit,
            sample_member_limit=sample_member_limit,
        )
        sources = {
            str(item.get("source_id")): item
            for item in report.get("sources", [])
        }
        source_statuses = {
            name: _status(source.get("status"))
            for name, source in sources.items()
        }
        source_ids = sorted(sources)
        invalid_sources = [
            source_id
            for source_id in source_ids
            if not source_id.startswith("choice/sector/")
        ]
        audit_status = _status(report.get("status"))
        read_only = bool(report.get("read_only", True))
        writes_performed = bool(report.get("writes_performed"))
        statuses = [*source_statuses.values(), audit_status]
        if invalid_sources:
            statuses.append("failed")
        if not read_only or writes_performed:
            statuses.append("failed")
        date_results.append(
            {
                "trade_date": trade_date,
                "status": _overall_status(statuses),
                "audit_status": audit_status,
                "source_ids": source_ids,
                "source_statuses": source_statuses,
                "invalid_source_ids": invalid_sources,
                "daily_coverage_pct": next(
                    (
                        float(item.get("coverage_pct") or 0.0)
                        for item in (sources.get("choice/sector/daily", {}).get("trade_dates") or [])
                    ),
                    None,
                ),
                "membership_coverage_pct": float(
                    sources.get("choice/sector/membership", {}).get("coverage_pct") or 0.0
                ),
                "read_only": read_only,
                "writes_performed": writes_performed,
            }
        )

    statuses = [str(item["status"]) for item in date_results]
    failures = [
        {
            "trade_date": item["trade_date"],
            "status": item["status"],
            "source_statuses": item["source_statuses"],
            "invalid_source_ids": item["invalid_source_ids"],
        }
        for item in date_results
        if item["status"] != "passed"
    ]
    return {
        "audit_version": "choice_sector_stability_audit_v1",
        "status": _overall_status(statuses),
        "read_only": True,
        "writes_performed": any(item["writes_performed"] for item in date_results),
        "source_id": "choice/sector",
        "trade_dates": trade_dates,
        "date_count": len(trade_dates),
        "audited_date_count": sum(item["status"] != "not_applicable" for item in date_results),
        "not_applicable_date_count": sum(item["status"] == "not_applicable" for item in date_results),
        "passed_date_count": sum(item["status"] == "passed" for item in date_results),
        "degraded_date_count": sum(item["status"] == "degraded" for item in date_results),
        "failed_date_count": sum(item["status"] == "failed" for item in date_results),
        "date_results": date_results,
        "failures": failures,
        "policy": {
            "catalog": "choice_fixed_catalog",
            "membership": "choice_point_in_time_snapshot",
            "sector_daily": "choice_canonical_materialization",
            "history": "choice_industry_intervals",
            "legacy_fallback": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", action="append", dest="dates", help="指定一个交易日，可重复")
    parser.add_argument("--start-date", help="交易日范围起点")
    parser.add_argument("--end-date", help="交易日范围终点")
    parser.add_argument("--sample-sector-limit", type=int, default=3)
    parser.add_argument("--sample-member-limit", type=int, default=5)
    parser.add_argument("--output", type=Path, help="可选 JSON 输出路径")
    args = parser.parse_args()
    try:
        trade_dates = resolve_trade_dates(
            dates=args.dates,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        report = build_stability_report(
            trade_dates,
            sample_sector_limit=args.sample_sector_limit,
            sample_member_limit=args.sample_member_limit,
        )
    except ValueError as exc:
        parser.error(str(exc))
        return 2
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
