"""QDC-native domain snapshot refresh and historical backfill engine (SOP 18 Package G0).

Guarantees:
1. Strictly read-only against ``qdc_market.sqlite`` (``?mode=ro`` + ``PRAGMA query_only=ON``).
2. Zero LLM calls (``llm_calls == 0``) and zero external market network requests.
3. Decoupled from retired ``market_universe_snapshot_v2`` via deterministic non-null scope
   ``universe_snapshot_id="qdc_native_all_a"`` and ``scope_status="qdc_native"`` so SQLite
   ``UNIQUE(..., universe_snapshot_id)`` constraints remain idempotent with zero duplicate rows.
4. Follows ADR-01 (timezone-aware Asia/Shanghai ``as_of``) and ADR-02 (partial-missing
   degradation without zero-filling).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any

from app.db.connection import get_conn, init_db
from app.domains.catalog import list_domains, load_domain_config
from app.object_graph.service import domain_context
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_store
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    resolve_domain_universe_scope,
    stamp_score_configuration,
)
from app.themes.opportunities import (
    CHAIN_OPPORTUNITY_SCORE_VERSION,
    _snapshot_id as _opp_snapshot_id,
    list_chain_opportunities,
)
from app.themes.service import (
    THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
    compute_bottleneck_score,
    compute_theme_mainline_score,
)
from app.themes.snapshots import (
    _snapshot_id as _score_snapshot_id,
    list_theme_score_snapshots,
)
from app.themes.stages import (
    THEME_STAGE_VERSION,
    _stage_id as _stage_snapshot_id,
    compute_theme_stage,
)

MAX_LOOKBACK_DAYS = 90


def _clip(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, float(value))), 4)


def _normalize_trade_date(trade_date: str | None) -> str | None:
    if trade_date is None:
        return None
    cleaned = str(trade_date).strip()[:10]
    if not cleaned:
        return None
    return date.fromisoformat(cleaned).isoformat()


def _resolve_target_trade_days(
    conn: Any,
    *,
    trade_date: str | None,
    lookback_days: int,
) -> tuple[list[str], list[str]]:
    """Return ``(target_days_asc, preload_days_asc)`` from ``stock_daily``."""
    safe_lookback = max(1, min(int(lookback_days), MAX_LOOKBACK_DAYS))
    preload_limit = safe_lookback + 35
    if trade_date:
        rows = conn.execute(
            """
            SELECT DISTINCT trade_day
            FROM stock_daily
            WHERE trade_day <= ?
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (trade_date, preload_limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT DISTINCT trade_day
            FROM stock_daily
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (preload_limit,),
        ).fetchall()
    preload_days = sorted(str(row[0]) for row in rows if row and row[0])
    target_days = preload_days[-safe_lookback:] if preload_days else []
    return target_days, preload_days


def _load_qdc_domain_series(
    conn: Any,
    *,
    code6_list: list[str],
    preload_days: list[str],
) -> tuple[dict[str, str], dict[str, dict[str, dict[str, float | None]]], dict[str, dict[str, dict[str, float | None]]]]:
    """Bulk read-only load of instrument_id map, stock_daily, and stock_mainflow_daily."""
    clean_codes = sorted({str(c).strip() for c in code6_list if str(c).strip()})
    if not clean_codes or not preload_days:
        return {}, {}, {}

    placeholders_code = ",".join("?" for _ in clean_codes)
    id_rows = conn.execute(
        f"""
        SELECT code6, instrument_id, publication_id
        FROM instrument_identity
        WHERE code6 IN ({placeholders_code}) AND is_a_share = 1
        ORDER BY code6 ASC, publication_id DESC
        """,
        clean_codes,
    ).fetchall()
    code_to_inst: dict[str, str] = {}
    for row in id_rows:
        code6 = str(row["code6"])
        if code6 not in code_to_inst:
            code_to_inst[code6] = str(row["instrument_id"])

    inst_ids = sorted(set(code_to_inst.values()))
    if not inst_ids:
        return code_to_inst, {}, {}

    min_day, max_day = preload_days[0], preload_days[-1]
    placeholders_inst = ",".join("?" for _ in inst_ids)

    daily_rows = conn.execute(
        f"""
        SELECT instrument_id, trade_day, close, amount_yuan, publication_id
        FROM stock_daily
        WHERE instrument_id IN ({placeholders_inst})
          AND trade_day >= ? AND trade_day <= ?
        ORDER BY instrument_id ASC, trade_day ASC, publication_id DESC
        """,
        [*inst_ids, min_day, max_day],
    ).fetchall()
    daily_by_inst: dict[str, dict[str, dict[str, float | None]]] = {}
    for row in daily_rows:
        inst = str(row["instrument_id"])
        tday = str(row["trade_day"])
        inst_map = daily_by_inst.setdefault(inst, {})
        if tday not in inst_map:
            inst_map[tday] = {
                "close": float(row["close"]) if row["close"] is not None else None,
                "amount_yuan": float(row["amount_yuan"]) if row["amount_yuan"] is not None else None,
            }

    mainflow_rows = conn.execute(
        f"""
        SELECT instrument_id, trade_day, main_net_amount, main_net_ratio, publication_id
        FROM stock_mainflow_daily
        WHERE instrument_id IN ({placeholders_inst})
          AND trade_day >= ? AND trade_day <= ?
        ORDER BY instrument_id ASC, trade_day ASC, publication_id DESC
        """,
        [*inst_ids, min_day, max_day],
    ).fetchall()
    mainflow_by_inst: dict[str, dict[str, dict[str, float | None]]] = {}
    for row in mainflow_rows:
        inst = str(row["instrument_id"])
        tday = str(row["trade_day"])
        inst_map = mainflow_by_inst.setdefault(inst, {})
        if tday not in inst_map:
            inst_map[tday] = {
                "main_net_amount": float(row["main_net_amount"]) if row["main_net_amount"] is not None else None,
                "main_net_ratio": float(row["main_net_ratio"]) if row["main_net_ratio"] is not None else None,
            }

    return code_to_inst, daily_by_inst, mainflow_by_inst


def _return_pct(series: list[tuple[str, float]], lookback_bars: int) -> float | None:
    if len(series) <= lookback_bars:
        return None
    latest = series[-1][1]
    prior = series[-(lookback_bars + 1)][1]
    if prior is None or prior <= 0 or latest is None:
        return None
    return (latest / prior - 1.0) * 100.0


def _build_qdc_dynamic_context(
    node: dict[str, Any],
    *,
    trade_day: str,
    as_of: str,
    code_to_inst: dict[str, str],
    daily_by_inst: dict[str, dict[str, dict[str, float | None]]],
    mainflow_by_inst: dict[str, dict[str, dict[str, float | None]]],
) -> dict[str, Any]:
    tickers = [str(item).strip() for item in node.get("a_share_tickers") or [] if str(item).strip()]
    raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
    mapping_scope = str(node.get("mapping_scope") or raw_node.get("mapping_scope") or "").strip().lower()
    reference_only = mapping_scope in {"overseas_reference", "non_a_share_reference"}

    if not tickers and reference_only:
        return {
            "context_version": "theme_dynamic_context_v2",
            "as_of": as_of,
            "fact_date": trade_day,
            "stock_market_eligibility": {
                "status": "not_applicable",
                "reason": "reference_only_node",
            },
            "stock_score_quality": {"available": False},
            "stock_momentum_breadth": {"available": False},
            "stock_capital_flow": {"available": False},
            "fact_quality": {"available": False},
        }

    daily_scores: list[float] = []
    returns_20d: list[float] = []
    returns_fallback: list[float] = []
    mainflow_scores: list[float] = []
    daily_hit_count = 0
    mainflow_hit_count = 0

    for code6 in tickers:
        inst_id = code_to_inst.get(code6)
        if not inst_id:
            continue
        inst_daily = daily_by_inst.get(inst_id) or {}
        if trade_day in inst_daily and inst_daily[trade_day].get("close") is not None:
            daily_hit_count += 1
            ordered_closes = [
                (d, float(v["close"]))
                for d, v in sorted(inst_daily.items())
                if d <= trade_day and v.get("close") is not None
            ]
            ret_1d = _return_pct(ordered_closes, 1)
            ret_5d = _return_pct(ordered_closes, 5)
            ret_20d = _return_pct(ordered_closes, 20)
            if ret_20d is not None:
                returns_20d.append(ret_20d)
            elif ret_5d is not None:
                returns_fallback.append(ret_5d)
            elif ret_1d is not None:
                returns_fallback.append(ret_1d)

            # Composite stock price-strength score (0..100, neutral 50)
            score_val = 50.0
            if ret_1d is not None:
                score_val += max(-15.0, min(15.0, ret_1d * 2.5))
            if ret_5d is not None:
                score_val += max(-15.0, min(15.0, ret_5d * 1.2))
            if ret_20d is not None:
                score_val += max(-20.0, min(20.0, ret_20d * 0.8))
            daily_scores.append(_clip(score_val, 10.0, 95.0))

        inst_mf = mainflow_by_inst.get(inst_id) or {}
        mf_today = inst_mf.get(trade_day)
        if mf_today is not None:
            ratio = mf_today.get("main_net_ratio")
            amt = mf_today.get("main_net_amount")
            if ratio is not None or amt is not None:
                mainflow_hit_count += 1
                if ratio is not None:
                    mf_score = _clip(50.0 + float(ratio) * 4.0, 10.0, 95.0)
                else:
                    # Fallback scale on net amount in yuan (±1e8 yuan -> ±35 pts)
                    mf_score = _clip(50.0 + (float(amt) / 1e8) * 35.0, 10.0, 95.0)
                mainflow_scores.append(mf_score)

    daily_source = [{"source_id": "qdc_market.stock_daily", "ok": True, "latest_date": trade_day, "is_fallback": False}]
    mainflow_source = [{"source_id": "qdc_market.stock_mainflow_daily", "ok": True, "latest_date": trade_day, "is_fallback": False}]

    stock_score_quality = (
        {
            "available": True,
            "median_score": round(float(median(daily_scores)), 4),
            "sample_count": len(daily_scores),
            "source_summary": daily_source,
        }
        if daily_scores
        else {"available": False, "sample_count": 0, "source_summary": []}
    )

    momentum_series = returns_20d if returns_20d else returns_fallback
    stock_momentum_breadth = (
        {
            "available": True,
            "positive_pct": round(sum(1 for r in momentum_series if r > 0) / len(momentum_series) * 100.0, 4),
            "sample_count": len(momentum_series),
            "window_mode": "20d" if returns_20d else "short_window",
            "source_summary": daily_source,
        }
        if momentum_series
        else {"available": False, "sample_count": 0, "source_summary": []}
    )

    stock_capital_flow = (
        {
            "available": True,
            "average_score": round(sum(mainflow_scores) / len(mainflow_scores), 4),
            "sample_count": len(mainflow_scores),
            "source_summary": mainflow_source,
        }
        if mainflow_scores
        else {"available": False, "sample_count": 0, "source_summary": []}
    )

    mapped_total = len(tickers)
    if mapped_total > 0 and daily_hit_count > 0:
        daily_cov = daily_hit_count / mapped_total
        mf_cov = mainflow_hit_count / mapped_total
        coverage_pct = round(((daily_cov * 0.65) + (mf_cov * 0.35)) * 100.0, 2)
        fact_quality = {
            "available": True,
            "coverage_pct": coverage_pct,
            "daily_hit_count": daily_hit_count,
            "mainflow_hit_count": mainflow_hit_count,
            "mapped_count": mapped_total,
            "source_summary": daily_source + (mainflow_source if mainflow_hit_count > 0 else []),
        }
    else:
        fact_quality = {"available": False, "mapped_count": mapped_total, "source_summary": []}

    return {
        "context_version": "theme_dynamic_context_v2",
        "as_of": as_of,
        "fact_date": trade_day,
        "stock_score_quality": stock_score_quality,
        "stock_momentum_breadth": stock_momentum_breadth,
        "stock_capital_flow": stock_capital_flow,
        "fact_quality": fact_quality,
    }


def refresh_domain_snapshots(
    domain_id: str,
    *,
    trade_date: str | None = None,
    lookback_days: int = 1,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Refresh theme score, theme stage, and chain opportunity snapshots for one domain.

    Strictly read-only on ``qdc_market.sqlite`` with ``llm_calls == 0``.
    """
    started = perf_counter()
    normalized_domain = str(domain_id or "").strip()
    if not normalized_domain:
        raise ValueError("domain_id is required")
    requested_date = _normalize_trade_date(trade_date)
    safe_lookback = int(lookback_days)
    if safe_lookback < 1 or safe_lookback > MAX_LOOKBACK_DAYS:
        raise ValueError(f"lookback_days must be between 1 and {MAX_LOOKBACK_DAYS}")

    init_db()
    nodes, config_hash = domain_context(normalized_domain)
    try:
        scoring_overrides = load_domain_config(normalized_domain).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}

    all_tickers = [
        str(code).strip()
        for node in nodes
        for code in (node.get("a_share_tickers") or [])
        if str(code).strip()
    ]

    market_conn = connect_ro(_resolve_store(store_path))
    try:
        target_days, preload_days = _resolve_target_trade_days(
            market_conn,
            trade_date=requested_date,
            lookback_days=safe_lookback,
        )
        code_to_inst, daily_by_inst, mainflow_by_inst = _load_qdc_domain_series(
            market_conn,
            code6_list=all_tickers,
            preload_days=preload_days,
        )
    finally:
        market_conn.close()

    if not target_days:
        return {
            "domain_id": normalized_domain,
            "config_hash": config_hash,
            "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
            "scope_status": QDC_NATIVE_SCOPE_STATUS,
            "status": "partial",
            "quality_status": "partial",
            "trade_dates": [],
            "theme_score_count": 0,
            "theme_stage_count": 0,
            "chain_opportunity_count": 0,
            "partial_count": 0,
            "llm_calls": 0,
            "elapsed_seconds": round(perf_counter() - started, 3),
            "note": "qdc_market.sqlite has no stock_daily rows on or before requested trade_date",
        }

    # Seed per-theme score history with existing QDC-native snapshots prior to target_days[0]
    history_by_theme: dict[str, dict[str, dict[str, Any]]] = {}
    prev_stage_by_theme: dict[str, str | None] = {}
    for node in nodes:
        tid = str(node["node_id"])
        existing = list_theme_score_snapshots(
            normalized_domain,
            tid,
            limit=120,
            score_version=THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
            universe_snapshot_id=QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        )
        history_by_theme[tid] = {
            str(snap["snapshot_date"])[:10]: snap
            for snap in (existing.get("snapshots") or [])
            if snap.get("snapshot_date")
        }
        prev_stage_by_theme[tid] = None

    score_written = 0
    stage_written = 0
    opp_written = 0
    partial_count = 0
    stage_warmup_count = 0
    stage_ready_count = 0
    now_iso = datetime.now(timezone.utc).isoformat()

    def _dump(val: Any) -> str:
        return json.dumps(val if val is not None else {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)

    app_conn = get_conn()
    try:
        for trade_day in target_days:
            as_of = f"{trade_day}T15:00:00+08:00"
            for node in nodes:
                tid = str(node["node_id"])
                tname = str(node.get("name") or tid)
                bottleneck = (
                    compute_bottleneck_score(node.get("supply_data") or {}, scoring_overrides)
                    if node.get("supply_data")
                    else None
                )
                dynamic_context = _build_qdc_dynamic_context(
                    node,
                    trade_day=trade_day,
                    as_of=as_of,
                    code_to_inst=code_to_inst,
                    daily_by_inst=daily_by_inst,
                    mainflow_by_inst=mainflow_by_inst,
                )
                score = compute_theme_mainline_score(
                    node,
                    bottleneck,
                    dynamic_context=dynamic_context,
                    scoring_overrides=scoring_overrides,
                )
                stamp_score_configuration(score, config_hash)
                if score.get("quality_status") != "passed":
                    partial_count += 1

                score_version = str(score.get("score_version") or THEME_MAINLINE_DYNAMIC_SCORE_VERSION)
                snap_id = _score_snapshot_id(
                    normalized_domain, tid, score_version, trade_day, QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
                )
                app_conn.execute(
                    """
                    INSERT INTO theme_score_snapshot_v2
                    (snapshot_id, domain_id, theme_id, theme_name, score_type, score_version,
                     score_schema_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
                     total_score, rating, score_json, source_quality_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(snapshot_id) DO UPDATE SET
                        theme_name=excluded.theme_name,
                        score_type=excluded.score_type,
                        score_schema_version=excluded.score_schema_version,
                        universe_snapshot_id=excluded.universe_snapshot_id,
                        scope_status=excluded.scope_status,
                        as_of=excluded.as_of,
                        total_score=excluded.total_score,
                        rating=excluded.rating,
                        score_json=excluded.score_json,
                        source_quality_json=excluded.source_quality_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        snap_id,
                        normalized_domain,
                        tid,
                        tname,
                        str(score.get("score_type") or "theme_mainline"),
                        score_version,
                        str(score.get("score_schema_version") or "score_v2_protocol_v1"),
                        QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
                        QDC_NATIVE_SCOPE_STATUS,
                        trade_day,
                        as_of,
                        float(score.get("total_score") or 0),
                        score.get("rating"),
                        _dump(score),
                        _dump(score.get("source_quality") or {}),
                        now_iso,
                        now_iso,
                    ),
                )
                score_written += 1
                history_by_theme[tid][trade_day] = {
                    "snapshot_id": snap_id,
                    "snapshot_date": trade_day,
                    "as_of": as_of,
                    "total_score": float(score.get("total_score") or 0),
                    "source_quality": score.get("source_quality") or {},
                }

                ordered_history = [
                    history_by_theme[tid][d]
                    for d in sorted(history_by_theme[tid])
                    if d <= trade_day
                ]
                stage = compute_theme_stage(
                    ordered_history,
                    as_of=trade_day,
                    previous_stage_label=prev_stage_by_theme.get(tid),
                )
                stage_id = _stage_snapshot_id(
                    normalized_domain,
                    tid,
                    THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                    trade_day,
                    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
                )
                previous_label = stage.get("previous_stage_label") or prev_stage_by_theme.get(tid)
                stage_label = str(stage.get("stage_label") or "观察")
                changed = int(bool(previous_label and previous_label != stage_label))
                app_conn.execute(
                    """
                    INSERT INTO theme_stage_snapshot_v2
                    (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version, score_version,
                     universe_snapshot_id, scope_status, snapshot_date, as_of, stage_label, stage_score,
                     confidence, previous_stage_label, stage_changed, features_json, weights_json,
                     source_quality_json, evidence_refs_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT DO UPDATE SET
                        stage_snapshot_id=excluded.stage_snapshot_id,
                        theme_name=excluded.theme_name,
                        score_version=excluded.score_version,
                        universe_snapshot_id=excluded.universe_snapshot_id,
                        scope_status=excluded.scope_status,
                        as_of=excluded.as_of,
                        stage_label=excluded.stage_label,
                        stage_score=excluded.stage_score,
                        confidence=excluded.confidence,
                        previous_stage_label=excluded.previous_stage_label,
                        stage_changed=excluded.stage_changed,
                        features_json=excluded.features_json,
                        weights_json=excluded.weights_json,
                        source_quality_json=excluded.source_quality_json,
                        evidence_refs_json=excluded.evidence_refs_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        stage_id,
                        normalized_domain,
                        tid,
                        tname,
                        THEME_STAGE_VERSION,
                        THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                        QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
                        QDC_NATIVE_SCOPE_STATUS,
                        trade_day,
                        stage.get("as_of") or as_of,
                        stage_label,
                        float(stage.get("stage_score") or 0),
                        float(stage.get("confidence") or 0),
                        previous_label,
                        changed,
                        _dump(stage.get("features") or {}),
                        _dump(stage.get("weights") or {}),
                        _dump({**(stage.get("source_quality") or {}), "quality_status": stage.get("quality_status")}),
                        _dump(stage.get("evidence_refs") or []),
                        now_iso,
                        now_iso,
                    ),
                )
                stage_written += 1
                prev_stage_by_theme[tid] = stage_label
                if (stage.get("source_quality") or {}).get("quality_state") == "warmup":
                    stage_warmup_count += 1
                else:
                    stage_ready_count += 1

            opp_payload = list_chain_opportunities(
                normalized_domain,
                limit=500,
                as_of=trade_day,
                analysis_cutoff=as_of,
            )
            for opp in opp_payload.get("opportunities") or []:
                nid = str(opp.get("node_id") or "").strip()
                opp_snap_id = _opp_snapshot_id(
                    normalized_domain, nid, trade_day, QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
                )
                app_conn.execute(
                    """
                    INSERT INTO chain_opportunity_snapshot_v2
                    (snapshot_id, domain_id, node_id, node_name, parent_node_id, layer, layer_name,
                     score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
                     total_score, rating, quality_status, score_json, source_quality_json,
                     evidence_refs_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(snapshot_id) DO UPDATE SET
                        node_name=excluded.node_name,
                        parent_node_id=excluded.parent_node_id,
                        layer=excluded.layer,
                        layer_name=excluded.layer_name,
                        universe_snapshot_id=excluded.universe_snapshot_id,
                        scope_status=excluded.scope_status,
                        as_of=excluded.as_of,
                        total_score=excluded.total_score,
                        rating=excluded.rating,
                        quality_status=excluded.quality_status,
                        score_json=excluded.score_json,
                        source_quality_json=excluded.source_quality_json,
                        evidence_refs_json=excluded.evidence_refs_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        opp_snap_id,
                        normalized_domain,
                        nid,
                        str(opp.get("node_name") or nid),
                        opp.get("parent_node_id"),
                        opp.get("layer"),
                        opp.get("layer_name"),
                        CHAIN_OPPORTUNITY_SCORE_VERSION,
                        QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
                        QDC_NATIVE_SCOPE_STATUS,
                        trade_day,
                        str(opp.get("as_of") or as_of),
                        float(opp.get("total_score") or 0),
                        opp.get("rating"),
                        str(opp.get("quality_status") or "unknown"),
                        _dump(opp),
                        _dump(opp.get("source_quality") or {}),
                        _dump(opp.get("evidence_refs") or []),
                        now_iso,
                        now_iso,
                    ),
                )
                opp_written += 1
        app_conn.commit()
    except Exception:
        app_conn.rollback()
        raise
    finally:
        app_conn.close()

    quality_status = "partial" if partial_count > 0 else "passed"
    return {
        "domain_id": normalized_domain,
        "config_hash": config_hash,
        "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        "scope_status": QDC_NATIVE_SCOPE_STATUS,
        "status": "succeeded",
        "quality_status": quality_status,
        "trade_dates": target_days,
        "latest_trade_date": target_days[-1],
        "lookback_days": safe_lookback,
        "node_count": len(nodes),
        "theme_score_count": score_written,
        "theme_stage_count": stage_written,
        "stage_ready_count": stage_ready_count,
        "stage_warmup_count": stage_warmup_count,
        "chain_opportunity_count": opp_written,
        "partial_count": partial_count,
        "llm_calls": 0,
        "refreshed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "elapsed_seconds": round(perf_counter() - started, 3),
    }


def refresh_all_domain_snapshots(
    *,
    trade_date: str | None = None,
    lookback_days: int = 1,
    domain_ids: list[str] | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Refresh QDC-native snapshots for all configured domains (strictly ``llm_calls == 0``)."""
    started = perf_counter()
    requested = [
        str(d).strip()
        for d in (domain_ids if domain_ids is not None else [row.get("domain_id") for row in list_domains()])
        if str(d or "").strip()
    ]
    results: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for did in requested:
        try:
            res = refresh_domain_snapshots(
                did,
                trade_date=trade_date,
                lookback_days=lookback_days,
                store_path=store_path,
            )
            results.append(res)
        except Exception as exc:
            failed.append({"domain_id": did, "error": f"{exc.__class__.__name__}: {exc}"[:300]})

    total_scores = sum(int(item.get("theme_score_count") or 0) for item in results)
    total_stages = sum(int(item.get("theme_stage_count") or 0) for item in results)
    total_opps = sum(int(item.get("chain_opportunity_count") or 0) for item in results)
    has_partial = any(item.get("quality_status") == "partial" for item in results)

    if failed and not results:
        status = "failed"
        quality = "failed"
    elif failed or has_partial:
        status = "partial"
        quality = "partial"
    else:
        status = "succeeded"
        quality = "passed"

    return {
        "status": status,
        "quality_status": quality,
        "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        "scope_status": QDC_NATIVE_SCOPE_STATUS,
        "domain_count": len(requested),
        "succeeded_domain_count": len(results),
        "failed_domain_count": len(failed),
        "theme_score_count": total_scores,
        "theme_stage_count": total_stages,
        "chain_opportunity_count": total_opps,
        "llm_calls": 0,
        "domains": results,
        "failed_domains": failed,
        "refreshed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "elapsed_seconds": round(perf_counter() - started, 3),
    }


__all__ = [
    "MAX_LOOKBACK_DAYS",
    "QDC_NATIVE_SCOPE_STATUS",
    "QDC_NATIVE_UNIVERSE_SNAPSHOT_ID",
    "refresh_all_domain_snapshots",
    "refresh_domain_snapshots",
    "resolve_domain_universe_scope",
]
