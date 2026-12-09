from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

from app.data_sources.router import normalize_stock_code
from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.db.connection import get_conn, init_db
from app.domains.catalog import list_domains
from app.evidence.repository import persist_stock_score_evidence
from app.scoring.snapshots import persist_stock_score_snapshot
from app.stock_research.evaluation import evaluate_stock
from app.scoring.context import StockEvaluationContext
from app.signals.trade_execution import (
    persist_trade_signal_snapshot,
)
from app.themes.service import get_theme_detail, list_domain_themes
from app.themes.snapshots import persist_theme_score_snapshot


def _tradable_codes_for_scope(stock_codes: list[str], universe_snapshot_id: str | None) -> set[str]:
    normalized = sorted({
        normalize_stock_code(code)
        for code in stock_codes
        if normalize_stock_code(code)
    })
    if not universe_snapshot_id or not normalized:
        return set(normalized)
    init_db()
    conn = get_conn()
    try:
        result: set[str] = set()
        for offset in range(0, len(normalized), 500):
            chunk = normalized[offset : offset + 500]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT DISTINCT stock_code
                FROM market_universe_member_v2
                WHERE snapshot_id=?
                  AND is_included=1
                  AND is_tradable=1
                  AND stock_code IN ({placeholders})
                """,
                [str(universe_snapshot_id).strip(), *chunk],
            ).fetchall()
            result.update(
                normalize_stock_code(row["stock_code"])
                for row in rows
                if normalize_stock_code(row["stock_code"])
            )
        return result
    finally:
        conn.close()


def _remove_out_of_scope_trade_signals(
    domain_id: str,
    theme_id: str,
    snapshot_date: str | None,
    universe_snapshot_id: str,
    allowed_codes: set[str],
) -> int:
    """Remove stale derived signals left by an older static mapping."""
    if not snapshot_date:
        return 0
    init_db()
    conn = get_conn()
    try:
        params: list[Any] = [
            domain_id,
            theme_id,
            str(snapshot_date)[:10],
            str(universe_snapshot_id).strip(),
        ]
        if allowed_codes:
            placeholders = ",".join("?" for _ in allowed_codes)
            where = f" AND stock_code NOT IN ({placeholders})"
            params.extend(sorted(allowed_codes))
        else:
            where = ""
        cursor = conn.execute(
            """
            DELETE FROM trade_signal_snapshot_v2
            WHERE domain_id=?
              AND theme_id=?
              AND snapshot_date=?
              AND universe_snapshot_id=?
            """ + where,
            params,
        )
        conn.commit()
        return int(cursor.rowcount or 0)
    finally:
        conn.close()


def _snapshot_one(
    domain_id: str,
    theme_id: str,
    *,
    stock_limit: int = 5,
    persist_stock_scores: bool = False,
    persist_trade_signals: bool | None = None,
    persist_theme_score: bool = True,
    universe_snapshot_id: str | None = None,
    fact_date: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    try:
        should_persist_trade_signals = (
            persist_stock_scores
            if persist_trade_signals is None
            else bool(persist_trade_signals)
        )
        evaluations: dict[str, dict] = {}
        from app.scoring.context import analysis_cutoff_for_date
        from zoneinfo import ZoneInfo

        target = fact_date or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        cutoff = analysis_cutoff_for_date(target, analysis_cutoff)
        def read_stock(code: str) -> dict:
            if code not in evaluations:
                evaluations[code] = evaluate_stock(code, as_of=cutoff, universe_snapshot_id=universe_snapshot_id,
                                                  domain_id=domain_id, chain_node_id=theme_id)
            result = evaluations[code]
            return {"ok": result.get("ok"), "error": result.get("error"),
                    "data": {**(result.get("data") or {}), "score": (result.get("data") or {}).get("fact_score")}}
        result = get_theme_detail(
            domain_id=domain_id,
            theme_id=theme_id,
            stock_limit=stock_limit,
            include_stock_scores=persist_stock_scores,
            score_reader=read_stock,
            include_dynamic_score=True,
            fact_date=fact_date,
            analysis_cutoff=cutoff,
        )
        if not result.get("ok"):
            return {
                "domain_id": domain_id,
                "theme_id": theme_id,
                "status": "failed",
                "error": result.get("error") or "theme detail failed",
            }
        data = result.get("data") or {}
        theme = data.get("theme") or {}
        if universe_snapshot_id and (persist_stock_scores or should_persist_trade_signals):
            scoped_codes = _tradable_codes_for_scope(
                [
                    *(stock.get("stock_code") for stock in theme.get("stocks") or []),
                    *(stock.get("stock_code") for stock in data.get("stock_scores") or []),
                ],
                universe_snapshot_id,
            )
            removed_signal_count = 0
            if should_persist_trade_signals:
                boundary_codes = {
                    normalize_stock_code(item.get("stock_code"))
                    for item in list_confirmed_financial_exemption_cells()
                    if normalize_stock_code(item.get("stock_code"))
                }
                removed_signal_count = _remove_out_of_scope_trade_signals(
                    domain_id,
                    str(theme.get("theme_id") or theme_id),
                    fact_date,
                    universe_snapshot_id,
                    scoped_codes.difference(boundary_codes),
                )
            theme["stocks"] = [
                stock
                for stock in theme.get("stocks") or []
                if normalize_stock_code(stock.get("stock_code")) in scoped_codes
            ]
            data["stock_scores"] = [
                stock
                for stock in data.get("stock_scores") or []
                if normalize_stock_code(stock.get("stock_code")) in scoped_codes
            ]
        else:
            removed_signal_count = 0
        snapshot = {}
        if persist_theme_score:
            snapshot = persist_theme_score_snapshot(
                domain_id=domain_id,
                theme=theme,
                score=theme.get("mainline_score") or {},
                universe_snapshot_id=universe_snapshot_id,
            )
        stock_results: list[dict[str, Any]] = []
        alpha_stock_results: list[dict[str, Any]] = []
        trade_signal_results: list[dict[str, Any]] = []
        if persist_stock_scores or should_persist_trade_signals:
            for stock in theme.get("stocks") or []:
                code = str(stock.get("stock_code") or "").strip()
                try:
                    read_stock(code)
                    result = evaluations[code]
                    if not result.get("ok"):
                        raise ValueError(result.get("error") or "stock evaluation unavailable")
                    item = result["data"]
                    profile = item["profile"]
                    name = (profile.get("identity") or {}).get("stock_name") or stock.get("stock_name")
                    for field, output in (("fact_score", stock_results), ("research_fit", alpha_stock_results)):
                        score = item.get(field)
                        if not score:
                            output.append({"stock_code": code, "status": "failed", "error": "score_input_missing"})
                            continue
                        if score.get("input_status") == "individual_boundary":
                            output.append({"stock_code": code, "status": "excluded", "quality_status": "individual_boundary",
                                           "boundary_cells": score.get("boundary_cells") or []})
                            continue
                        saved = {}
                        evidence = {}
                        if persist_stock_scores:
                            context = StockEvaluationContext(**score["evaluation_context"])
                            evidence = persist_stock_score_evidence(code, profile, score, context=context)
                            saved = persist_stock_score_snapshot(code, score, context=context, stock_name=name,
                                                                evidence_record_key=evidence["score_record_key"])
                        output.append({"stock_code": code, "stock_name": name, "status": "partial" if score.get("quality_status") == "partial" else "succeeded",
                            "snapshot_id": saved.get("snapshot_id"), "evidence_record_key": evidence.get("score_record_key"),
                            "total_score": score.get("total_score"), "quality_status": score.get("quality_status"),
                            "missing_items": score.get("missing_items") or [],
                            "proxy_factor_ids": (score.get("source_quality") or {}).get("proxy_factor_ids") or [],
                            "fact_trade_date": item["context"]["trade_date"], "factor_details": score.get("factors") or []})
                    if should_persist_trade_signals:
                        signal = item.get("signal")
                        if not signal:
                            boundary = item["quality"]["status"] == "individual_boundary"
                            trade_signal_results.append({"stock_code": code, "status": "excluded" if boundary else "failed",
                                                         "error": None if boundary else "signal_inputs_missing"})
                        else:
                            saved = persist_trade_signal_snapshot(code, signal, stock_name=name, domain_id=domain_id,
                                theme_id=theme_id, chain_node_id=theme_id, universe_snapshot_id=item["context"]["universe_snapshot_id"])
                            trade_signal_results.append({"stock_code": code, "stock_name": name,
                                "status": "succeeded" if signal.get("quality_status") == "passed" else "partial",
                                "snapshot_id": saved["snapshot_id"], "total_score": signal.get("total_score"),
                                "action_label": signal.get("action_label"), "quality_status": signal.get("quality_status")})
                except Exception as exc:
                    alpha_stock_results.append({"stock_code": code, "status": "failed", "error": str(exc)[:300]})
        return {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "theme_name": theme.get("theme_name") or theme_id,
            "status": "succeeded",
            "snapshot_id": snapshot.get("snapshot_id") if persist_theme_score else None,
            "total_score": snapshot.get("total_score"),
            "stock_count": len(stock_results),
            "stock_succeeded_count": sum(item.get("status") == "succeeded" for item in stock_results),
            "stock_partial_count": sum(item.get("status") == "partial" for item in stock_results),
            "stock_failed_count": sum(item.get("status") == "failed" for item in stock_results),
            "stock_excluded_count": sum(item.get("status") == "excluded" for item in stock_results),
            "stock_results": stock_results,
            "alpha_stock_count": len(alpha_stock_results),
            "alpha_stock_succeeded_count": sum(item.get("status") == "succeeded" for item in alpha_stock_results),
            "alpha_stock_partial_count": sum(item.get("status") == "partial" for item in alpha_stock_results),
            "alpha_stock_failed_count": sum(item.get("status") == "failed" for item in alpha_stock_results),
            "alpha_stock_excluded_count": sum(item.get("status") == "excluded" for item in alpha_stock_results),
            "alpha_stock_proxy_count": sum(item.get("quality_status") == "usable_with_proxy" for item in alpha_stock_results),
            "alpha_stock_results": alpha_stock_results,
            "trade_signal_count": len(trade_signal_results),
            "trade_signal_succeeded_count": sum(item.get("status") == "succeeded" for item in trade_signal_results),
            "trade_signal_partial_count": sum(item.get("status") == "partial" for item in trade_signal_results),
            "trade_signal_failed_count": sum(item.get("status") == "failed" for item in trade_signal_results),
            "trade_signal_excluded_count": sum(item.get("status") == "excluded" for item in trade_signal_results),
            "trade_signal_results": trade_signal_results,
            "out_of_scope_trade_signal_removed_count": removed_signal_count,
        }
    except Exception as exc:
        return {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "status": "failed",
            "error": f"{exc.__class__.__name__}: {exc}"[:500],
        }


def run_theme_score_snapshot_batch(
    *,
    domain_ids: list[str] | None = None,
    themes_per_domain: int = 20,
    max_workers: int = 2,
    stock_limit: int = 5,
    persist_stock_scores: bool = False,
    persist_trade_signals: bool | None = None,
    persist_theme_score: bool = True,
    universe_snapshot_id: str | None = None,
    fact_date: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    requested_domains = domain_ids or [str(row.get("domain_id")) for row in list_domains() if row.get("domain_id")]
    candidates: list[tuple[str, str]] = []
    theme_limit = max(1, min(int(themes_per_domain), 100))
    normalized_stock_limit = max(1, min(int(stock_limit), 100))
    for domain_id in requested_domains:
        try:
            result = list_domain_themes(domain_id, stock_limit=5)
            themes = (result.get("data") or {}).get("themes") or []
            for theme in themes[:theme_limit]:
                theme_id = str(theme.get("theme_id") or "").strip()
                if theme_id:
                    candidates.append((domain_id, theme_id))
        except Exception:
            continue

    results: list[dict[str, Any]] = []
    workers = max(1, min(int(max_workers), 5))
    from app.scoring.context import analysis_cutoff_for_date
    from zoneinfo import ZoneInfo
    target = fact_date or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    snapshot_kwargs = {
        "stock_limit": normalized_stock_limit,
        "persist_stock_scores": bool(persist_stock_scores),
        "persist_trade_signals": persist_trade_signals,
        "persist_theme_score": persist_theme_score,
        "universe_snapshot_id": universe_snapshot_id,
        "fact_date": fact_date,
        "analysis_cutoff": analysis_cutoff_for_date(target, analysis_cutoff),
    }
    if workers == 1:
        results = [_snapshot_one(domain_id, theme_id, **snapshot_kwargs) for domain_id, theme_id in candidates]
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(
                    _snapshot_one,
                    domain_id,
                    theme_id,
                    **snapshot_kwargs,
                )
                for domain_id, theme_id in candidates
            ]
            for future in as_completed(futures):
                results.append(future.result())
    results.sort(key=lambda item: (str(item.get("domain_id") or ""), str(item.get("theme_id") or "")))
    action_label_counts: dict[str, int] = {}
    for item in results:
        for signal in item.get("trade_signal_results") or []:
            if signal.get("status") not in {"succeeded", "partial"}:
                continue
            label = str(signal.get("action_label") or "observe")
            action_label_counts[label] = action_label_counts.get(label, 0) + 1
    return {
        "status": (
            "succeeded"
            if not any(
                item.get("status") == "failed"
                or int(item.get("stock_partial_count") or 0) > 0
                or int(item.get("stock_failed_count") or 0) > 0
                or int(item.get("alpha_stock_partial_count") or 0) > 0
                or int(item.get("alpha_stock_failed_count") or 0) > 0
                or int(item.get("trade_signal_partial_count") or 0) > 0
                or int(item.get("trade_signal_failed_count") or 0) > 0
                for item in results
            )
            else "partial"
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "domain_count": len(requested_domains),
        "candidate_count": len(candidates),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "stock_snapshot_count": sum(int(item.get("stock_succeeded_count") or 0) for item in results),
        "stock_snapshot_partial_count": sum(int(item.get("stock_partial_count") or 0) for item in results),
        "alpha_stock_snapshot_count": sum(int(item.get("alpha_stock_succeeded_count") or 0) for item in results),
        "alpha_stock_snapshot_partial_count": sum(int(item.get("alpha_stock_partial_count") or 0) for item in results),
        "alpha_stock_snapshot_failed_count": sum(int(item.get("alpha_stock_failed_count") or 0) for item in results),
        "alpha_stock_snapshot_excluded_count": sum(int(item.get("alpha_stock_excluded_count") or 0) for item in results),
        "alpha_stock_snapshot_proxy_count": sum(int(item.get("alpha_stock_proxy_count") or 0) for item in results),
        "trade_signal_snapshot_count": sum(int(item.get("trade_signal_succeeded_count") or 0) for item in results),
        "trade_signal_snapshot_partial_count": sum(int(item.get("trade_signal_partial_count") or 0) for item in results),
        "trade_signal_snapshot_failed_count": sum(int(item.get("trade_signal_failed_count") or 0) for item in results),
        "trade_signal_snapshot_excluded_count": sum(int(item.get("trade_signal_excluded_count") or 0) for item in results),
        "action_label_counts": dict(sorted(action_label_counts.items())),
        "results": results,
    }


def run_trade_signal_snapshot_batch(
    *,
    domain_ids: list[str] | None = None,
    themes_per_domain: int = 20,
    max_workers: int = 2,
    stock_limit: int = 5,
    universe_snapshot_id: str | None = None,
    fact_date: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    """Recompute and persist daily action signals after upstream snapshots settle."""
    kwargs: dict[str, Any] = {
        "domain_ids": domain_ids,
        "themes_per_domain": themes_per_domain,
        "max_workers": max_workers,
        "stock_limit": stock_limit,
        "persist_stock_scores": False,
        "persist_trade_signals": True,
        "persist_theme_score": False,
        "universe_snapshot_id": universe_snapshot_id,
        "analysis_cutoff": analysis_cutoff,
    }
    if fact_date is not None:
        kwargs["fact_date"] = fact_date
    result = run_theme_score_snapshot_batch(
        **kwargs,
    )
    # This executor owns action signals.  Alpha quality is still returned in
    # each theme result, but it must not downgrade an otherwise complete
    # signal batch.
    signal_partial = int(result.get("trade_signal_snapshot_partial_count") or 0)
    signal_failed = int(result.get("trade_signal_snapshot_failed_count") or 0)
    executor_failed = any(item.get("status") == "failed" for item in result.get("results") or [])
    result["status"] = "partial" if signal_partial or signal_failed or executor_failed else "succeeded"
    return result
