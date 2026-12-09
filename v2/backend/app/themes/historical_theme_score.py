"""Read-only, date-bounded recomputation of the historical theme mainline score."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from app.scoring.snapshots import current_research_rows
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config
from app.market_universe.scope import resolve_universe_scope
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.themes.historical_score_readiness import inspect_historical_theme_score_readiness
from app.themes.service import (
    THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
    compute_bottleneck_score,
    compute_theme_mainline_score,
)


HISTORICAL_THEME_SCORE_RECOMPUTE_VERSION = "historical_theme_score_recompute_v1"


def _date_text(value: Any, field_name: str = "date") -> str:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _load_json(value: Any, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return round(ordered[middle], 4)
    return round((ordered[middle - 1] + ordered[middle]) / 2, 4)


def _strict_scope(scope: dict[str, Any]) -> bool:
    snapshot = scope.get("snapshot") or {}
    return (
        str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
        and str(snapshot.get("quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
        and str(snapshot.get("state_quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    )


def _theme_nodes(domain_id: str) -> list[dict[str, Any]]:
    nodes = []
    seen: set[str] = set()
    for node in flatten_chain_nodes(load_domain_chain(domain_id)):
        theme_id = str(node.get("node_id") or "").strip()
        if not theme_id or theme_id in seen:
            continue
        if int(node.get("layer") or 0) < 2 or not node.get("a_share_tickers"):
            continue
        seen.add(theme_id)
        nodes.append(node)
    return nodes


def _theme_terms(node: dict[str, Any]) -> list[str]:
    raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
    values: list[Any] = [node.get("name")]
    for key in ("alias", "aliases", "keywords", "tags"):
        value = raw_node.get(key)
        values.extend(value if isinstance(value, list) else [value])
    terms: list[str] = []
    for value in values:
        term = str(value or "").strip()
        if len(term) >= 2 and term not in terms:
            terms.append(term)
    return terms


def _load_stock_rows(
    conn: Any,
    stock_codes: list[str],
    target_date: str,
    universe_snapshot_id: str,
    domain_id: str,
) -> dict[str, dict[str, Any]]:
    if not stock_codes:
        return {}
    placeholders = ",".join("?" for _ in stock_codes)
    rows = conn.execute(
        f"""
        SELECT * FROM stock_score_snapshot_v2
        WHERE stock_code IN ({placeholders})
          AND score_version=?
          AND snapshot_date=?
          AND universe_snapshot_id=?
          AND scope_status IN ('resolved', 'verified', 'ready')
        ORDER BY updated_at DESC, snapshot_id ASC
        """,
        [*stock_codes, STOCK_ALPHA_SCORE_VERSION, target_date, universe_snapshot_id],
    ).fetchall()
    selected: dict[str, dict[str, Any]] = {}
    for row in current_research_rows([dict(row) for row in rows], domain_id, f"{target_date}T23:59:59+08:00"):
        item = dict(row)
        item["score"] = _load_json(item.pop("score_json", "{}"), {})
        item["source_quality"] = _load_json(item.pop("source_quality_json", "{}"), {})
        selected.setdefault((str(item.get("stock_code") or ""), item["chain_node_id"]), item)
    return selected


def _load_original_rows(
    conn: Any,
    domain_id: str,
    target_date: str,
    universe_snapshot_id: str,
) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT * FROM theme_score_snapshot_v2
        WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
        ORDER BY updated_at DESC, snapshot_id ASC
        """,
        (domain_id, target_date, universe_snapshot_id),
    ).fetchall()
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        item["score"] = _load_json(item.pop("score_json", "{}"), {})
        item["source_quality"] = _load_json(item.pop("source_quality_json", "{}"), {})
        selected.setdefault(str(item.get("theme_id") or ""), item)
    return selected


def _load_historical_news(
    conn: Any,
    target_date: str,
) -> tuple[list[dict[str, Any]], int]:
    rows = conn.execute(
        """
        SELECT * FROM news_policy_raw_v2
        WHERE event_date IS NOT NULL
          AND event_date<=?
          AND (published_at IS NULL OR substr(published_at, 1, 10)<=?)
        ORDER BY event_date DESC, published_at DESC, news_id ASC
        LIMIT 1000
        """,
        (target_date, target_date),
    ).fetchall()
    visible = [dict(row) for row in rows]
    future_count = conn.execute(
        """
        SELECT COUNT(*) FROM news_policy_raw_v2
        WHERE (event_date>? OR (published_at IS NOT NULL AND substr(published_at, 1, 10)>?))
        """,
        (target_date, target_date),
    ).fetchone()[0]
    return visible, int(future_count or 0)


def _historical_dynamic_context(
    node: dict[str, Any],
    stock_rows: dict[str, dict[str, Any]],
    news_rows: list[dict[str, Any]],
    target_date: str,
    future_news_count: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    tickers = [str(item or "").strip() for item in node.get("a_share_tickers") or []]
    mapped = [stock_rows[(code, node["node_id"])] for code in tickers if (code, node["node_id"]) in stock_rows]
    score_values: list[float] = []
    momentum_values: list[float] = []
    partial_count = 0
    for row in mapped:
        score = row.get("score") if isinstance(row.get("score"), dict) else {}
        total = _number(score.get("total_score"))
        if total is not None:
            score_values.append(total)
        if str(score.get("quality_status") or row.get("source_quality", {}).get("quality_status") or "") == "partial":
            partial_count += 1
        for factor in score.get("factors") or []:
            if not isinstance(factor, dict) or factor.get("factor_id") != "technical_structure":
                continue
            raw_value = factor.get("raw_value") or {}
            if isinstance(raw_value, dict):
                momentum = _number(raw_value.get("return_20d"))
                if momentum is not None:
                    momentum_values.append(momentum)
            break

    terms = _theme_terms(node)
    theme_id = str(node.get("node_id") or "")
    relevant_news = []
    matched_terms: set[str] = set()
    ticker_set = set(tickers)
    for row in news_rows:
        text = f"{row.get('title') or ''} {row.get('summary') or ''}"
        stock_match = str(row.get("stock_code") or "").strip() in ticker_set
        row_terms = [term for term in terms if term in text]
        if stock_match or row_terms:
            relevant_news.append(row)
            matched_terms.update(row_terms)

    news_sources = []
    for source_id in sorted({str(row.get("source_id") or "") for row in relevant_news if row.get("source_id")}):
        news_sources.append(
            {
                "label": "historical_news_policy",
                "ok": True,
                "source_id": source_id,
                "latest_date": max(str(row.get("event_date") or "")[:10] for row in relevant_news if str(row.get("source_id") or "") == source_id),
                "is_fallback": False,
                "quality_flags": ["historical_local", "target_date_bounded"],
            }
        )
    source_summary = [
        {
            "label": "historical_stock_alpha",
            "ok": True,
            "source_id": "stock_score_snapshot_v2",
            "latest_date": target_date,
            "is_fallback": False,
            "quality_flags": ["historical_local", "target_date_bounded"],
        }
    ] if mapped else []
    context = {
        "context_version": "theme_dynamic_context_v2",
        "fact_date": target_date,
        "as_of": f"{target_date}T23:59:59+08:00",
        "news_policy_heat": {
            "available": bool(news_rows),
            "relevant_count": len(relevant_news) if news_rows else None,
            "matched_terms": sorted(matched_terms),
            "source_summary": news_sources,
        },
        "stock_momentum_breadth": {
            "available": bool(momentum_values),
            "positive_count": sum(1 for value in momentum_values if value > 0),
            "sample_count": len(momentum_values) if momentum_values else None,
            "positive_pct": round(sum(1 for value in momentum_values if value > 0) / len(momentum_values) * 100, 4) if momentum_values else None,
            "source_summary": source_summary,
        },
        "stock_score_quality": {
            "available": bool(score_values),
            "sample_count": len(score_values) if score_values else None,
            "median_score": _median(score_values),
            "source_summary": source_summary,
        },
    }
    meta = {
        "mapped_stock_count": len(tickers),
        "stock_snapshot_count": len(mapped),
        "alpha_partial_count": partial_count,
        "historical_news_count": len(relevant_news),
        "future_news_excluded_count": future_news_count,
    }
    return context, meta


def _original_payload(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    score = row.get("score") if isinstance(row.get("score"), dict) else {}
    return {
        "snapshot_id": row.get("snapshot_id"),
        "score_version": row.get("score_version"),
        "total_score": row.get("total_score"),
        "rating": row.get("rating") or score.get("rating"),
        "quality_status": row.get("source_quality", {}).get("quality_status") or score.get("quality_status"),
    }


def _recompute_one(
    node: dict[str, Any],
    stock_rows: dict[str, dict[str, Any]],
    news_rows: list[dict[str, Any]],
    target_date: str,
    future_news_count: int,
    original: dict[str, Any] | None,
    scoring_overrides: dict[str, Any] | None = None,
    config_hash: str | None = None,
) -> dict[str, Any]:
    context, source_meta = _historical_dynamic_context(node, stock_rows, news_rows, target_date, future_news_count)
    bottleneck = compute_bottleneck_score(node.get("supply_data") or {}, scoring_overrides)
    score = compute_theme_mainline_score(
        node,
        bottleneck,
        dynamic_context=context,
        scoring_overrides=scoring_overrides,
    )
    missing = list(score.get("missing_items") or [])
    quality_status = "partial" if missing or source_meta["alpha_partial_count"] else "passed"
    score["quality_status"] = quality_status
    score.setdefault("source_quality", {})["quality_status"] = quality_status
    score["source_quality"]["historical_input"] = True
    score["source_quality"]["future_data_used"] = False
    score["source_quality"]["alpha_partial_count"] = source_meta["alpha_partial_count"]
    score["source_quality"]["config_hash"] = config_hash
    original_total = _number((original or {}).get("total_score"))
    score_delta = round(float(score["total_score"]) - original_total, 4) if original_total is not None else None
    original_rating = str((original or {}).get("rating") or "")
    rating_changed = bool(original and original_rating != score.get("rating"))
    changed = bool(original and (rating_changed or score_delta not in (None, 0)))
    return {
        "theme_id": str(node.get("node_id") or ""),
        "theme_name": node.get("name") or node.get("node_id"),
        "layer": node.get("layer"),
        "status": "partial" if quality_status != "passed" else "changed" if changed else "unchanged",
        "missing_inputs": missing,
        "original": _original_payload(original),
        "recomputed": {
            "as_of": score.get("as_of"),
            "score_version": score.get("score_version"),
            "total_score": score.get("total_score"),
            "rating": score.get("rating"),
            "quality_status": quality_status,
            "weights": score.get("weights") or {},
            "factors": score.get("factors") or [],
            "source_quality": score.get("source_quality") or {},
        },
        "score_delta": score_delta,
        "rating_changed": rating_changed,
        "source_summary": {
            **source_meta,
            "recomputed_factor_ids": [item.get("factor_id") for item in score.get("factors") or []],
            "original_snapshot_id": (original or {}).get("snapshot_id"),
        },
    }


def recompute_historical_theme_score(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
) -> dict[str, Any]:
    target_date = _date_text(trade_date, "trade_date")
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not normalized_domain:
        raise ValueError("historical theme score recompute requires domain_id")
    if not scope_id:
        raise ValueError("historical theme score recompute requires universe_snapshot_id")

    readiness = inspect_historical_theme_score_readiness(
        trade_date=target_date,
        domain_id=normalized_domain,
        universe_snapshot_id=scope_id,
        lookback_sessions=lookback_sessions,
    )
    scope = resolve_universe_scope(scope_id)
    nodes = _theme_nodes(normalized_domain)
    try:
        scoring_overrides = load_domain_config(normalized_domain).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    init_db()
    conn = get_conn()
    try:
        codes = sorted({str(code or "").strip() for node in nodes for code in node.get("a_share_tickers") or [] if str(code or "").strip()})
        stock_rows = _load_stock_rows(conn, codes, target_date, scope_id, normalized_domain)
        original_rows = _load_original_rows(conn, normalized_domain, target_date, scope_id)
        news_rows, future_news_count = _load_historical_news(conn, target_date)
    finally:
        conn.close()

    gate = {
        "strict_ready": bool(readiness.get("strict_ready") and _strict_scope(scope) and nodes),
        "readiness": readiness,
        "universe_scope": scope,
        "theme_count": len(nodes),
        "stock_snapshot_count": len(stock_rows),
        "blocking_reasons": list(readiness.get("blocking_reasons") or []),
    }
    if not _strict_scope(scope):
        gate["blocking_reasons"].append("universe_snapshot_not_strict")
    if not nodes:
        gate["blocking_reasons"].append("theme_mapping_missing")
    gate["blocking_reasons"] = list(dict.fromkeys(gate["blocking_reasons"]))
    base = {
        "recompute_version": HISTORICAL_THEME_SCORE_RECOMPUTE_VERSION,
        "mode": "read_only",
        "trade_date": target_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "writes_performed": False,
        "future_data_used": False,
        "gate": gate,
        "rules": {
            "source_policy": "use target-date domain chain, scoped stock Alpha snapshots and persisted historical news/catalyst inputs only",
            "news_policy": "event_date and published_at after target date are excluded",
            "recomputed_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
            "formal_snapshot_write": "disabled",
        },
    }
    if not gate["strict_ready"]:
        return {**base, "status": "blocked", "result_count": 0, "changed_count": 0, "unchanged_count": 0, "partial_count": 0, "blocked_count": 0, "results": []}

    from app.object_graph.service import domain_context
    _, config_hash = domain_context(normalized_domain)
    results = [
        _recompute_one(
            node,
            stock_rows,
            news_rows,
            target_date,
            future_news_count,
            original_rows.get(str(node.get("node_id") or "")),
            scoring_overrides,
            config_hash,
        )
        for node in nodes
    ]
    return {
        **base,
        "status": "partial" if any(item["status"] == "partial" for item in results) else "succeeded",
        "result_count": len(results),
        "changed_count": sum(item["status"] == "changed" for item in results),
        "unchanged_count": sum(item["status"] == "unchanged" for item in results),
        "partial_count": sum(item["status"] == "partial" for item in results),
        "blocked_count": sum(item["status"] == "blocked" for item in results),
        "results": results,
    }


__all__ = [
    "HISTORICAL_THEME_SCORE_RECOMPUTE_VERSION",
    "recompute_historical_theme_score",
]
