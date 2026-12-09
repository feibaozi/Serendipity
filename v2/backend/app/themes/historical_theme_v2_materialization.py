from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from app.data_sources.router import normalize_stock_code
from app.db.connection import get_conn
from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config
from app.evidence.facts import get_fact_evidence
from app.scoring.explainable import compute_stock_fact_score
from app.stock_research.profile import build_stock_profile
from app.themes.historical_theme_v2_readiness import (
    inspect_historical_theme_v2_readiness,
)
from app.themes.service import (
    build_theme_dynamic_context,
    compute_bottleneck_score,
    compute_theme_mainline_score,
)
from app.themes.snapshots import persist_theme_score_snapshot


HISTORICAL_THEME_V2_MATERIALIZATION_VERSION = "historical_theme_score_v2_materialization_v1"


def _query_executable_codes(stock_codes: list[str], universe_snapshot_id: str) -> set[str]:
    normalized = list(dict.fromkeys(normalize_stock_code(code) for code in stock_codes if normalize_stock_code(code)))
    if not normalized:
        return set()

    result: set[str] = set()
    conn = get_conn()
    try:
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
                [universe_snapshot_id, *chunk],
            ).fetchall()
            result.update(normalize_stock_code(row["stock_code"]) for row in rows)
    finally:
        conn.close()
    return {code for code in result if code}


def _query_non_tradable_codes(stock_codes: list[str], universe_snapshot_id: str) -> set[str]:
    normalized = list(dict.fromkeys(normalize_stock_code(code) for code in stock_codes if normalize_stock_code(code)))
    if not normalized:
        return set()
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in normalized)
        rows = conn.execute(
            f"""
            SELECT stock_code
            FROM market_universe_member_v2
            WHERE snapshot_id=?
              AND is_included=1
              AND is_tradable=0
              AND stock_code IN ({placeholders})
            """,
            [universe_snapshot_id, *normalized],
        ).fetchall()
    finally:
        conn.close()
    return {normalize_stock_code(row["stock_code"]) for row in rows if normalize_stock_code(row["stock_code"])}


def _empty_historical_news_feed(**_: Any) -> dict[str, Any]:
    return {
        "ok": False,
        "data": {"articles": [], "source_summary": []},
        "error": "historical_news_not_materialized",
    }


def _historical_stock_score(stock_code: str, trade_date: str) -> dict[str, Any]:
    code = normalize_stock_code(stock_code)
    try:
        profile_result = build_stock_profile(symbol=code, lookback_days=180, as_of_date=trade_date)
        if not profile_result.get("ok"):
            return {
                "stock_code": code,
                "ok": False,
                "error": profile_result.get("error") or "historical_profile_unavailable",
            }
        profile = profile_result.get("data") or {}
        facts = get_fact_evidence(trade_date=trade_date, stock_code=code)
        score = compute_stock_fact_score(profile, facts)
        identity = profile.get("identity") or {}
        return {
            "stock_code": code,
            "stock_name": identity.get("stock_name"),
            "ok": True,
            "score": score,
            "profile": {"source_summary": profile.get("source_summary") or []},
        }
    except Exception as exc:
        return {
            "stock_code": code,
            "ok": False,
            "error": f"{exc.__class__.__name__}: {exc}"[:240],
        }


def _score_stock_set(stock_codes: set[str], trade_date: str) -> dict[str, dict[str, Any]]:
    if not stock_codes:
        return {}
    results: dict[str, dict[str, Any]] = {}
    workers = max(1, min(5, len(stock_codes)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(_historical_stock_score, code, trade_date): code
            for code in sorted(stock_codes)
        }
        for future in as_completed(futures):
            code = futures[future]
            try:
                results[code] = future.result()
            except Exception as exc:
                results[code] = {
                    "stock_code": code,
                    "ok": False,
                    "error": f"{exc.__class__.__name__}: {exc}"[:240],
                }
    return results


def materialize_historical_theme_v2_scores(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
) -> dict[str, Any]:
    """Write one strict historical V2 theme-score slice.

    The readiness audit is the write gate. All source reads are bounded by the
    target date; news is deliberately not substituted from the current feed.
    """
    audit = inspect_historical_theme_v2_readiness(
        trade_date=trade_date,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
        lookback_sessions=lookback_sessions,
    )
    base = {
        "materialization_version": HISTORICAL_THEME_V2_MATERIALIZATION_VERSION,
        "trade_date": audit["trade_date"],
        "domain_id": domain_id,
        "universe_snapshot_id": universe_snapshot_id,
        "score_versions": audit.get("score_versions") or {},
        "audit": audit,
        "writes_performed": False,
        "future_data_used": False,
        "results": [],
    }
    if not audit.get("strict_ready"):
        return {
            **base,
            "status": "blocked",
            "blocking_reasons": list(audit.get("blocking_reasons") or []),
            "result_count": 0,
            "written_count": 0,
            "partial_count": 0,
            "failed_count": 0,
        }
    from app.object_graph.service import domain_context
    from app.scoring.context import analysis_cutoff_for_date
    from app.themes.configuration import stamp_score_configuration

    _, config_hash = domain_context(domain_id)
    cutoff = analysis_cutoff_for_date(audit["trade_date"])

    chain = load_domain_chain(domain_id)
    try:
        scoring_overrides = load_domain_config(domain_id).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    nodes = [
        node
        for node in flatten_chain_nodes(chain)
        if int(node.get("layer") or 0) >= 2 and node.get("a_share_tickers")
    ]
    all_codes = sorted(
        {
            normalize_stock_code(code)
            for node in nodes
            for code in node.get("a_share_tickers") or []
            if normalize_stock_code(code)
        }
    )
    executable_codes = _query_executable_codes(all_codes, universe_snapshot_id)
    non_tradable_codes = _query_non_tradable_codes(all_codes, universe_snapshot_id)
    stock_scores = _score_stock_set(executable_codes, audit["trade_date"])
    results: list[dict[str, Any]] = []

    for node in nodes:
        theme_id = str(node.get("node_id") or "").strip()
        theme_codes = {
            normalize_stock_code(code)
            for code in node.get("a_share_tickers") or []
            if normalize_stock_code(code) in executable_codes
        }
        theme_all_codes = {
            normalize_stock_code(code)
            for code in node.get("a_share_tickers") or []
            if normalize_stock_code(code)
        }
        stock_market_eligibility = None
        if theme_all_codes and theme_all_codes.issubset(non_tradable_codes):
            stock_market_eligibility = {
                "status": "not_applicable",
                "reason": "all_mapped_stocks_not_tradable",
                "mapped_stock_count": len(theme_all_codes),
                "tradable_stock_count": 0,
                "excluded_stock_codes": sorted(theme_all_codes),
            }
        related_scores = [stock_scores[code] for code in sorted(theme_codes) if code in stock_scores]
        usable_scores = [row for row in related_scores if row.get("ok") and isinstance(row.get("score"), dict)]
        try:
            bottleneck = (
                compute_bottleneck_score(node.get("supply_data") or {}, scoring_overrides)
                if scoring_overrides
                else compute_bottleneck_score(node.get("supply_data") or {})
            )
            context = build_theme_dynamic_context(
                domain_id,
                node,
                related_scores,
                news_feed_reader=_empty_historical_news_feed,
                fact_date=audit["trade_date"],
            )
            context["as_of"] = cutoff
            if stock_market_eligibility:
                context["stock_market_eligibility"] = stock_market_eligibility
            score = compute_theme_mainline_score(
                node,
                bottleneck,
                dynamic_context=context,
                scoring_overrides=scoring_overrides,
            )
            stamp_score_configuration(score, config_hash)
            score.setdefault("source_quality", {})["historical_materialization"] = {
                "version": HISTORICAL_THEME_V2_MATERIALIZATION_VERSION,
                "trade_date": audit["trade_date"],
                "universe_snapshot_id": universe_snapshot_id,
                "future_data_used": False,
                "news_policy": "目标日前新闻未物化，本次不使用当前新闻替代",
                "related_stock_count": len(theme_codes),
                "stock_score_count": len(usable_scores),
                "stock_score_failed_count": len(theme_codes) - len(usable_scores),
            }
            snapshot = persist_theme_score_snapshot(
                domain_id=domain_id,
                theme={"theme_id": theme_id, "theme_name": node.get("name") or theme_id},
                score=score,
                universe_snapshot_id=universe_snapshot_id,
            )
            quality_status = str(score.get("quality_status") or "partial")
            results.append(
                {
                    "theme_id": theme_id,
                    "theme_name": node.get("name") or theme_id,
                    "layer": node.get("layer"),
                    "status": "partial" if quality_status != "passed" else "succeeded",
                    "quality_status": quality_status,
                    "snapshot_id": snapshot.get("snapshot_id"),
                    "total_score": snapshot.get("total_score"),
                    "industrial_logic_score": (score.get("components") or {}).get("industrial_logic", {}).get("total_score"),
                    "market_confirmation_score": (score.get("components") or {}).get("market_confirmation", {}).get("total_score"),
                    "related_stock_count": len(theme_codes),
                    "stock_score_count": len(usable_scores),
                    "missing_items": list(score.get("missing_items") or []),
                    "future_data_used": False,
                }
            )
        except Exception as exc:
            results.append(
                {
                    "theme_id": theme_id,
                    "theme_name": node.get("name") or theme_id,
                    "layer": node.get("layer"),
                    "status": "failed",
                    "error": f"{exc.__class__.__name__}: {exc}"[:300],
                    "related_stock_count": len(theme_codes),
                    "stock_score_count": len(usable_scores),
                    "future_data_used": False,
                }
            )

    results.sort(key=lambda item: str(item.get("theme_id") or ""))
    failed_count = sum(item.get("status") == "failed" for item in results)
    partial_count = sum(item.get("status") == "partial" for item in results)
    written_count = sum(bool(item.get("snapshot_id")) for item in results)
    return {
        **base,
        "status": "failed" if failed_count and not written_count else "partial" if failed_count else "succeeded",
        "blocking_reasons": [],
        "result_count": len(results),
        "written_count": written_count,
        "partial_count": partial_count,
        "failed_count": failed_count,
        "stock_code_count": len(executable_codes),
        "stock_score_count": sum(1 for row in stock_scores.values() if row.get("ok")),
        "stock_score_failed_count": sum(1 for row in stock_scores.values() if not row.get("ok")),
        "writes_performed": written_count > 0,
        "results": results,
    }


__all__ = [
    "HISTORICAL_THEME_V2_MATERIALIZATION_VERSION",
    "materialize_historical_theme_v2_scores",
]
