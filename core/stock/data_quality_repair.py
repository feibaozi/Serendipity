"""Reusable stock data quality repair flow for domain chain tickers."""

from __future__ import annotations

from typing import Any, Iterable


def _domain_quality_row(domain_id: str) -> dict[str, Any]:
    try:
        from core.runtime_status import get_runtime_status

        panel = get_runtime_status().get("quality_panel") or {}
        for row in panel.get("domain_rows") or []:
            if row.get("domain_id") == domain_id:
                return dict(row)
    except Exception as exc:
        return {"domain_id": domain_id, "error": str(exc)}
    return {"domain_id": domain_id}


def _should_repair(row: dict[str, Any]) -> bool:
    if int(row.get("data_gap_count", 0) or 0) > 0:
        return True
    if float(row.get("financial_coverage_pct", 0) or 0) < 100.0:
        return True
    if float(row.get("stock_score_coverage_pct", 0) or 0) < 100.0:
        return True
    return False


def repair_domain_stock_data(
    domain_id: str,
    *,
    market_days: int = 120,
    score_days: int = 30,
    include_daily: bool = True,
    include_financial: bool = True,
    include_score: bool = True,
    refresh_quality: bool = True,
) -> dict[str, Any]:
    """Backfill the stock data layers needed by the stock desk and quality panel.

    The order matters: market daily data and financial data should be available
    before stock five-dimension scores are generated, and score-quality metadata
    should be refreshed after score rows exist.
    """

    before = _domain_quality_row(domain_id)
    steps: list[dict[str, Any]] = []

    if include_daily:
        try:
            from scripts.backfill_stock_daily import backfill as backfill_stock_daily

            payload = backfill_stock_daily([domain_id], days=market_days)
            steps.append({"action": "stock_daily", "status": "success", "payload": payload})
        except Exception as exc:
            steps.append({"action": "stock_daily", "status": "error", "message": str(exc)})

    if include_financial:
        try:
            from scripts.backfill_domain_financial import backfill as backfill_financial

            payload = backfill_financial(domain_id=domain_id)
            steps.append({"action": "financial_data", "status": "success", "payload": payload})
        except Exception as exc:
            steps.append({"action": "financial_data", "status": "error", "message": str(exc)})

    if include_score:
        try:
            from scripts.backfill_stock_five_dim import backfill as backfill_stock_score

            payload = backfill_stock_score(domain_id=domain_id, days=score_days)
            steps.append({"action": "stock_five_dim", "status": "success", "payload": payload})
        except Exception as exc:
            steps.append({"action": "stock_five_dim", "status": "error", "message": str(exc)})

    if refresh_quality:
        try:
            from scripts.backfill_stock_score_quality import backfill as backfill_score_quality

            payload = backfill_score_quality(domain_id=domain_id)
            steps.append({"action": "score_quality", "status": "success", "payload": payload})
        except Exception as exc:
            steps.append({"action": "score_quality", "status": "error", "message": str(exc)})

    after = _domain_quality_row(domain_id)
    return {
        "domain_id": domain_id,
        "before": before,
        "after": after,
        "steps": steps,
        "ok": not any(step.get("status") == "error" for step in steps),
    }


def repair_domains_stock_data(
    domain_ids: Iterable[str],
    *,
    market_days: int = 120,
    score_days: int = 30,
    only_when_needed: bool = False,
) -> dict[str, Any]:
    results = []
    for domain_id in [str(item).strip() for item in domain_ids if str(item).strip()]:
        before = _domain_quality_row(domain_id)
        if only_when_needed and not _should_repair(before):
            results.append({
                "domain_id": domain_id,
                "before": before,
                "after": before,
                "steps": [],
                "ok": True,
                "skipped": True,
                "message": "quality gate already satisfied",
            })
            continue
        results.append(
            repair_domain_stock_data(
                domain_id,
                market_days=market_days,
                score_days=score_days,
            )
        )
    return {
        "domains": results,
        "ok": not any(not item.get("ok", False) for item in results),
        "repaired_count": sum(1 for item in results if not item.get("skipped")),
        "skipped_count": sum(1 for item in results if item.get("skipped")),
    }

