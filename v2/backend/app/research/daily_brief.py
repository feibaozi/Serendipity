from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

from app.catalysts.repository import list_catalyst_events
from app.db.connection import get_conn, init_db
from app.news_policy.projections import brief_impacts
from app.research.service import build_research_observation_points, build_research_review_summary
from app.research.theme_review_context import build_theme_review_context
from app.signals.trade_execution import TRADE_SIGNAL_SCORE_VERSION
from app.themes.service import build_fact_score_summary, get_theme_detail
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION
from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION
from app.scoring.context import analysis_cutoff_for_date, text_observation_for_date, StockEvaluationContext
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.market_universe.scope import resolve_universe_scope, resolve_universe_scope_for_trade_date
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    resolve_domain_universe_scope,
)


DAILY_RESEARCH_BRIEF_VERSION = "daily_research_brief_v2"
_ACTION_PRIORITY = {
    "candidate": 0,
    "research": 1,
    "track": 2,
    "observe": 3,
    "avoid": 4,
}
_SCORE_CHANGE_THRESHOLD = 3.0
_EXPLANATION_VERSION = "daily_research_brief_explanation_rule_v1"
_ACTION_LABELS = {
    "candidate": "候选",
    "research": "深研",
    "track": "跟踪",
    "observe": "观察",
    "avoid": "回避",
}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _loads(value: Any, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _date10(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    raise ValueError("trade_date must use YYYY-MM-DD or YYYYMMDD")


def _app_table_exists(conn, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def _latest_brief_date(conn, domain_id: str | None) -> str:
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        try:
            from app.platform_data.query_facade import get_latest_market_trade_day

            qdc_latest = get_latest_market_trade_day()
            if qdc_latest:
                return qdc_latest
        except (OSError, ValueError):
            pass
    sources = [
        ("trade_signal_snapshot_v2", "snapshot_date", "domain_id"),
        ("theme_score_snapshot_v2", "snapshot_date", "domain_id"),
        ("market_environment_snapshot_v2", "trade_date", None),
        ("market_breadth_daily_v2", "trade_date", None),
    ]
    for table, date_column, domain_column in sources:
        if not _app_table_exists(conn, table):
            continue
        sql = f"SELECT MAX({date_column}) AS latest_date FROM {table}"
        params: tuple[Any, ...] = ()
        if domain_id and domain_column:
            sql += f" WHERE {domain_column}=?"
            params = (domain_id,)
        row = conn.execute(sql, params).fetchone()
        if row and row["latest_date"]:
            return str(row["latest_date"])
    return datetime.now().astimezone().date().isoformat()


def _previous_trade_date(conn, trade_date: str, domain_id: str | None) -> str | None:
    if _app_table_exists(conn, "trade_calendar_v2"):
        row = conn.execute(
            """
            SELECT MAX(trade_date) AS previous_date
            FROM trade_calendar_v2
            WHERE trade_date<? AND is_open=1
            """,
            (trade_date,),
        ).fetchone()
        if row and row["previous_date"]:
            return str(row["previous_date"])

    sources = [
        ("trade_signal_snapshot_v2", "snapshot_date", "domain_id"),
        ("theme_score_snapshot_v2", "snapshot_date", "domain_id"),
        ("theme_stage_snapshot_v2", "snapshot_date", "domain_id"),
        ("chain_opportunity_snapshot_v2", "snapshot_date", "domain_id"),
        ("market_environment_snapshot_v2", "trade_date", None),
        ("market_breadth_daily_v2", "trade_date", None),
    ]
    candidates: list[str] = []
    for table, date_column, domain_column in sources:
        if not _app_table_exists(conn, table):
            continue
        sql = f"SELECT MAX({date_column}) AS previous_date FROM {table} WHERE {date_column}<?"
        params: list[Any] = [trade_date]
        if domain_id and domain_column:
            sql += f" AND {domain_column}=?"
            params.append(domain_id)
        row = conn.execute(sql, tuple(params)).fetchone()
        if row and row["previous_date"]:
            candidates.append(str(row["previous_date"]))
    return max(candidates) if candidates else None


def _latest_market_environment(conn, trade_date: str, *, as_of: str | None = None) -> dict[str, Any] | None:
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        from app.scoring.market_environment import compute_market_environment_from_qdc

        cutoff_dt = datetime.fromisoformat(analysis_cutoff_for_date(trade_date, as_of)).astimezone(ZoneInfo("Asia/Shanghai"))
        if cutoff_dt.hour < 15:
            return None
        env = compute_market_environment_from_qdc(trade_date)
        if env is None:
            return None
        return {
            "snapshot_id": f"qdc-me-{trade_date}",
            "trade_date": env["trade_date"],
            "total_score": env["total_score"],
            "regime_label": env["regime_label"],
            "quality_status": env["quality_status"],
            "confidence": env["confidence"],
            "factor_breakdown": env.get("factors") or [],
            "source_quality": env.get("source_quality") or {},
        }
    cutoff = analysis_cutoff_for_date(trade_date, as_of)
    row = conn.execute(
        """
        SELECT *
        FROM market_environment_snapshot_v2
        WHERE trade_date=? AND score_version=? AND julianday(as_of)<=julianday(?)
        ORDER BY trade_date DESC, updated_at DESC
        LIMIT 1
        """,
        (trade_date, MARKET_ENVIRONMENT_SCORE_VERSION, cutoff),
    ).fetchone()
    if row is None:
        return None
    return {
        "snapshot_id": row["snapshot_id"],
        "trade_date": row["trade_date"],
        "total_score": row["total_score"],
        "regime_label": row["regime_label"],
        "quality_status": row["quality_status"],
        "confidence": row["confidence"],
        "factor_breakdown": _loads(row["factor_breakdown_json"], []),
        "source_quality": _loads(row["source_quality_json"], {}),
    }


def _latest_market_breadth(conn, trade_date: str, *, as_of: str | None = None) -> dict[str, Any] | None:
    from app.db.connection import get_market_db_path

    cutoff = datetime.fromisoformat(analysis_cutoff_for_date(trade_date, as_of)).astimezone(ZoneInfo("Asia/Shanghai"))
    if cutoff.hour < 15:
        return None
    if get_market_db_path(configured_only=True) is not None:
        from app.data_history.market_breadth import derive_market_breadth_from_qdc

        return derive_market_breadth_from_qdc(trade_date)
    row = conn.execute(
        """
        SELECT *
        FROM market_breadth_daily_v2
        WHERE trade_date=?
        ORDER BY trade_date DESC,
                 CASE quality_status
                     WHEN 'passed' THEN 0
                     WHEN 'verified' THEN 1
                     WHEN 'accepted' THEN 2
                     WHEN 'partial' THEN 3
                     ELSE 4
                 END,
                 fetched_at DESC
        LIMIT 1
        """,
        (trade_date,),
    ).fetchone()
    if row is None:
        return None
    return {
        "trade_date": row["trade_date"],
        "amount": row["amount"],
        "amount_unit": row["amount_unit"],
        "up_count": row["up_count"],
        "down_count": row["down_count"],
        "limit_up_count": row["limit_up_count"],
        "limit_down_count": row["limit_down_count"],
        "broken_board_count": row["broken_board_count"],
        "total_stock_count": row["total_stock_count"],
        "source_id": row["source_id"],
        "quality_status": row["quality_status"],
        "derivation": _loads(row["derivation_json"], {}),
    }


def _overseas_context(conn, trade_date: str, domain_id: str | None) -> dict[str, Any]:
    policy = {
        "source_calendar": "source_observed",
        "formal_score_impact": False,
        "action_signal_impact": False,
        "llm_calls": 0,
    }
    if not domain_id:
        return {
            "status": "not_requested",
            "item_count": 0,
            "items": [],
            "policy": policy,
        }
    rows = conn.execute(
        """
        SELECT *
        FROM (
            SELECT *,
                   ROW_NUMBER() OVER (
                       PARTITION BY series_id, target_type, target_id, mapping_rule_id
                       ORDER BY trade_date DESC, linked_at DESC
                   ) AS row_rank
            FROM overseas_fact_context_link_v2
            WHERE target_type='domain' AND target_id=? AND trade_date<=?
        ) ranked
        WHERE row_rank=1
        ORDER BY trade_date DESC, series_id, mapping_rule_id
        """,
        (domain_id, trade_date),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        evidence = _loads(row["evidence_json"], {})
        if not isinstance(evidence, dict):
            evidence = {}
        metrics = evidence.get("metric_fields")
        if not isinstance(metrics, dict):
            metrics = {}
        items.append(
            {
                "link_id": row["link_id"],
                "series_id": row["series_id"],
                "series_name": row["series_name"],
                "source_id": row["source_id"],
                "observation_date": row["trade_date"],
                "relation_type": row["relation_type"],
                "mapping_rule_id": row["mapping_rule_id"],
                "confidence": row["confidence"],
                "quality_status": row["quality_status"],
                "rationale": evidence.get("rationale") or "",
                "metrics": metrics,
            }
        )
    return {
        "status": "available" if items else "no_mapping",
        "item_count": len(items),
        "latest_observation_date": items[0]["observation_date"] if items else None,
        "items": items,
        "policy": policy,
    }


def _current_snapshot_rows(rows, trade_date, *, as_of=None, universe_snapshot_ids=None):
    from app.object_graph.service import domain_context

    cutoff = datetime.fromisoformat(analysis_cutoff_for_date(trade_date, as_of))
    if universe_snapshot_ids is None:
        scope = resolve_universe_scope_for_trade_date(trade_date)
        scopes = [scope]
        if not scope.get("is_strict"):
            scopes.append(resolve_domain_universe_scope(None))
    else:
        scopes = [resolve_domain_universe_scope(scope_id) for scope_id in universe_snapshot_ids]
    allowed = {
        scope["universe_snapshot_id"]
        for scope in scopes
        if (
            scope.get("status") == QDC_NATIVE_SCOPE_STATUS
            or (scope.get("is_strict") and (scope.get("snapshot") or {}).get("as_of_date") == trade_date)
        )
    }
    if not allowed:
        return []
    configurations = {}
    result = []
    for raw in rows:
        row = dict(raw)
        if row.get("universe_snapshot_id") not in allowed:
            continue
        try:
            observed = datetime.fromisoformat(str(row.get("as_of") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        if observed.tzinfo is None or observed > cutoff:
            continue
        domain = row["domain_id"]
        if domain not in configurations:
            try:
                nodes, fingerprint = domain_context(domain)
                configurations[domain] = ({node["node_id"] for node in nodes}, fingerprint)
            except (FileNotFoundError, ValueError):
                configurations[domain] = (set(), None)
        node_ids, fingerprint = configurations[domain]
        score = _loads(row.get("score_json"), {})
        context = score.get("evaluation_context") or {}
        quality = _loads(row.get("source_quality_json"), {})
        row_hash = context.get("config_hash") if "chain_node_id" in row else quality.get("config_hash")
        if not fingerprint or row_hash != fingerprint:
            continue
        if any(row.get(key) not in node_ids for key in ("node_id", "theme_id", "chain_node_id") if key in row):
            continue
        if "chain_node_id" in row and (
            context.get("domain_id") != domain or context.get("chain_node_id") != row["chain_node_id"]
            or context.get("universe_snapshot_id") != row["universe_snapshot_id"]
            or context.get("trade_date") != trade_date
        ):
            continue
        if "chain_node_id" in row:
            try:
                identity = StockEvaluationContext(**context)
            except (TypeError, ValueError):
                continue
            if (identity.score_kind != "research_fit" or identity.score_version != STOCK_ALPHA_SCORE_VERSION
                    or identity.stock_code != str(row.get("stock_code") or "").split(".")[0]
                    or datetime.fromisoformat(identity.analysis_cutoff) > observed):
                continue
        result.append(row)
    return result


def _latest_rows_by_key(
    conn,
    *,
    table: str,
    date_column: str,
    key_columns: tuple[str, ...],
    trade_date: str,
    domain_id: str | None,
    score_version: str | None = None,
    exact_date: bool = False,
    as_of: str | None = None,
    universe_snapshot_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    where = [f"{date_column}{'=' if exact_date else '<='}?"]
    params: list[Any] = [trade_date]
    if domain_id:
        where.append("domain_id=?")
        params.append(domain_id)
    if score_version:
        where.append("score_version=?")
        params.append(score_version)
    if table == "theme_stage_snapshot_v2":
        where.append("stage_version=?")
        params.append(THEME_STAGE_VERSION)
    rows = conn.execute(
        f"""
        SELECT * FROM {table} WHERE {' AND '.join(where)}
        ORDER BY {date_column} DESC, julianday(as_of) DESC, updated_at DESC
        """,
        tuple(params),
    ).fetchall()
    valid = _current_snapshot_rows(rows, trade_date, as_of=as_of, universe_snapshot_ids=universe_snapshot_ids)
    selected = {}
    for row in valid:
        selected.setdefault(tuple(row[key] for key in key_columns), row)
    return list(selected.values())


def _score_text_payload(row: dict[str, Any]) -> tuple[Any, dict[str, Any] | None]:
    score = _loads(row.get("score_json"), {})
    if not isinstance(score, dict):
        return None, None
    adjustment = score.get("text_adjustment")
    return score.get("base_total_score"), adjustment if isinstance(adjustment, dict) else None


def _theme_rows(conn, trade_date: str, domain_id: str | None, *, as_of=None, universe_snapshot_ids=None) -> list[dict[str, Any]]:
    score_rows = _latest_rows_by_key(
        conn,
        table="theme_score_snapshot_v2",
        date_column="snapshot_date",
        key_columns=("domain_id", "theme_id"),
        trade_date=trade_date,
        domain_id=domain_id,
        score_version="theme_mainline_dynamic_v3",
        exact_date=True,
        as_of=as_of,
        universe_snapshot_ids=universe_snapshot_ids,
    )
    stage_rows = _latest_rows_by_key(
        conn,
        table="theme_stage_snapshot_v2",
        date_column="snapshot_date",
        key_columns=("domain_id", "theme_id"),
        trade_date=trade_date,
        domain_id=domain_id,
        score_version="theme_mainline_dynamic_v3",
        exact_date=True,
        as_of=as_of,
        universe_snapshot_ids=universe_snapshot_ids,
    )
    stages = {(row["domain_id"], row["theme_id"], row["universe_snapshot_id"]): row for row in stage_rows}
    result = []
    for row in score_rows:
        stage = stages.get((row["domain_id"], row["theme_id"], row["universe_snapshot_id"]))
        base_total_score, text_adjustment = _score_text_payload(row)
        result.append(
            {
                "domain_id": row["domain_id"],
                "theme_id": row["theme_id"],
                "theme_name": row["theme_name"] or row["theme_id"],
                "snapshot_id": row["snapshot_id"],
                "snapshot_date": row["snapshot_date"],
                "universe_snapshot_id": row["universe_snapshot_id"],
                "total_score": row["total_score"],
                "base_total_score": base_total_score,
                "text_adjustment": text_adjustment,
                "rating": row["rating"],
                "scope_status": row["scope_status"],
                "quality": _loads(row["source_quality_json"], {}),
                "stage_label": stage["stage_label"] if stage else None,
                "stage_score": stage["stage_score"] if stage else None,
                "stage_date": stage["snapshot_date"] if stage else None,
                "stage_snapshot_id": stage["stage_snapshot_id"] if stage else None,
                "stage_changed": bool(stage["stage_changed"]) if stage else False,
            }
        )
    result.sort(key=lambda item: float(item["total_score"] or 0), reverse=True)
    return result


def _opportunity_rows(
    conn,
    trade_date: str,
    domain_id: str | None,
    universe_snapshot_ids: set[str] | None = None,
    *, as_of: str | None = None,
) -> list[dict[str, Any]]:
    rows = _latest_rows_by_key(
        conn,
        table="chain_opportunity_snapshot_v2",
        date_column="snapshot_date",
        key_columns=("domain_id", "node_id"),
        trade_date=trade_date,
        domain_id=domain_id,
        exact_date=True,
        score_version=CHAIN_OPPORTUNITY_SCORE_VERSION,
        as_of=as_of,
        universe_snapshot_ids=universe_snapshot_ids,
    )
    if universe_snapshot_ids is not None:
        rows = [
            row for row in rows
            if str(row.get("universe_snapshot_id") or "") in universe_snapshot_ids
        ]
    result = [
        {
            "domain_id": row["domain_id"],
            "node_id": row["node_id"],
            "node_name": row["node_name"],
            "snapshot_id": row["snapshot_id"],
            "layer": row["layer"],
            "layer_name": row["layer_name"],
            "snapshot_date": row["snapshot_date"],
            "total_score": row["total_score"],
            "base_total_score": _score_text_payload(row)[0],
            "text_adjustment": _score_text_payload(row)[1],
            "rating": row["rating"],
            "quality_status": row["quality_status"],
            "scope_status": row["scope_status"],
            "a_share_tickers": _loads(row["score_json"], {}).get("a_share_tickers") or [],
            "a_share_names": _loads(row["score_json"], {}).get("a_share_names") or [],
        }
        for row in rows
    ]
    result.sort(key=lambda item: float(item["total_score"] or 0), reverse=True)
    return result




def _signal_rows(
    conn,
    trade_date: str,
    domain_id: str | None,
    theme_ids: set[str] | None = None,
    universe_snapshot_ids: set[str] | None = None,
    *, as_of: str | None = None,
) -> list[dict[str, Any]]:
    where = ["snapshot_date=?", "score_version=?"]
    params: list[Any] = [trade_date, TRADE_SIGNAL_SCORE_VERSION]
    if domain_id:
        where.append("domain_id=?")
        params.append(domain_id)
    if theme_ids is not None:
        clean_theme_ids = sorted({str(theme_id).strip() for theme_id in theme_ids if str(theme_id).strip()})
        if not clean_theme_ids:
            return []
        placeholders = ", ".join("?" for _ in clean_theme_ids)
        where.append(f"theme_id IN ({placeholders})")
        params.extend(clean_theme_ids)
    if universe_snapshot_ids is not None:
        clean_universe_ids = sorted({
            str(snapshot_id).strip()
            for snapshot_id in universe_snapshot_ids
            if str(snapshot_id).strip()
        })
        if not clean_universe_ids:
            return []
        placeholders = ", ".join("?" for _ in clean_universe_ids)
        where.append(f"universe_snapshot_id IN ({placeholders})")
        params.extend(clean_universe_ids)
    rows = conn.execute(
        f"""
        SELECT *
        FROM trade_signal_snapshot_v2
        WHERE {' AND '.join(where)}
        ORDER BY updated_at DESC, total_score DESC
        """,
        tuple(params),
    ).fetchall()
    seen: set[tuple[str, str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for row in _current_snapshot_rows(rows, trade_date, as_of=as_of, universe_snapshot_ids=universe_snapshot_ids):
        key = (
            str(row["stock_code"] or ""),
            str(row["domain_id"] or ""),
            str(row["theme_id"] or ""),
            str(row["chain_node_id"] or ""),
        )
        if key in seen:
            continue
        score = _loads(row["score_json"], {})
        linkage = score.get("linkage") if isinstance(score, dict) else {}
        if not isinstance(linkage, dict) or linkage.get("status") != "aligned":
            continue
        if linkage.get("theme_score_version") != THEME_MAINLINE_DYNAMIC_SCORE_VERSION:
            continue
        if linkage.get("theme_stage_version") != THEME_STAGE_VERSION:
            continue
        seen.add(key)
        source_quality = _loads(row["source_quality_json"], {})
        if not isinstance(source_quality, dict):
            source_quality = {}
        result.append(
            {
                "snapshot_id": row["snapshot_id"],
                "stock_code": row["stock_code"],
                "stock_name": row["stock_name"],
                "domain_id": row["domain_id"],
                "theme_id": row["theme_id"],
                "chain_node_id": row["chain_node_id"],
                "snapshot_date": row["snapshot_date"],
                "total_score": row["total_score"],
                "action_label": row["action_label"],
                "action_reason": score.get("action_reason"),
                "quality_status": source_quality.get("quality_status")
                or (score.get("quality") or {}).get("quality_status"),
                "source_quality": source_quality,
                "scope_status": row["scope_status"],
                "theme_score_version": linkage.get("theme_score_version"),
                "theme_stage_version": linkage.get("theme_stage_version"),
                "text_adjustments": score.get("text_adjustments")
                if isinstance(score.get("text_adjustments"), dict)
                else {},
            }
        )
    result.sort(
        key=lambda item: (
            _ACTION_PRIORITY.get(str(item["action_label"]), 99),
            -float(item["total_score"] or 0),
        )
    )
    return result


def _research_event_rows(conn, trade_date: str, domain_id: str | None, limit: int, *, as_of=None) -> list[dict[str, Any]]:
    where = ["SUBSTR(event_time, 1, 10)<=?", "julianday(event_time)<=julianday(?)"]
    params: list[Any] = [trade_date, analysis_cutoff_for_date(trade_date, as_of)]
    if domain_id:
        where.append("domain_id=?")
        params.append(domain_id)
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT research_event_id, event_time, event_type, domain_id, theme_id,
               chain_node_id, status, scope_status, metadata_json
        FROM research_event_v2
        WHERE {' AND '.join(where)}
        ORDER BY event_time DESC, created_at DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    event_ids = [row["research_event_id"] for row in rows]
    returns_by_event: dict[str, list[dict[str, Any]]] = {event_id: [] for event_id in event_ids}
    if event_ids:
        placeholders = ",".join("?" for _ in event_ids)
        return_rows = conn.execute(
            f"""
            SELECT research_event_id, horizon_days, status
            FROM research_basket_return_v2
            WHERE research_event_id IN ({placeholders})
            ORDER BY research_event_id, horizon_days
            """,
            tuple(event_ids),
        ).fetchall()
        for return_row in return_rows:
            returns_by_event[return_row["research_event_id"]].append(dict(return_row))
    result: list[dict[str, Any]] = []
    for row in rows:
        metadata = _loads(row["metadata_json"], {})
        review_summary = build_research_review_summary(str(row["research_event_id"]))
        observation_result = build_research_observation_points(
            str(row["research_event_id"]),
            limit=5,
            as_of_date=trade_date,
        )
        observation_data = observation_result.get("data") if observation_result.get("ok") else None
        result.append(
            {
                "research_event_id": row["research_event_id"],
                "event_time": row["event_time"],
                "event_type": row["event_type"],
                "domain_id": row["domain_id"],
                "theme_id": row["theme_id"],
                "chain_node_id": row["chain_node_id"],
                "status": row["status"],
                "scope_status": row["scope_status"],
                "metadata": metadata,
                "observation_status": (observation_data or {}).get("status", "unavailable"),
                "observation_points": (observation_data or {}).get("points", []),
                "observation_policy": (observation_data or {}).get("policy", {}),
                "review_summary": review_summary.get("data") if review_summary.get("ok") else {
                    "version": "research_review_summary_v1",
                    "status": "unavailable",
                    "status_label": "暂不可用",
                    "error": review_summary.get("error"),
                },
            }
        )
    return result


def _follow_up_observations(research_events: list[dict[str, Any]], trade_date: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for event in research_events:
        metadata = event.get("metadata") or {}
        theme_name = metadata.get("theme_name") or event.get("theme_id") or "研究事件"
        for point in event.get("observation_points") or []:
            observed = point.get("observed") or {}
            rows.append(
                {
                    "research_event_id": event.get("research_event_id"),
                    "event_date": str(event.get("event_time") or "")[:10],
                    "domain_id": event.get("domain_id"),
                    "theme_id": event.get("theme_id"),
                    "theme_name": theme_name,
                    "horizon_days": point.get("horizon_days"),
                    "status": point.get("status"),
                    "quality_status": point.get("quality_status"),
                    "label": point.get("label"),
                    "reason": point.get("reason"),
                    "observed": observed,
                }
            )
    available_count = sum(1 for row in rows if row.get("quality_status") == "passed")
    if not research_events:
        status = "unavailable"
    elif available_count == len(rows) and rows:
        status = "passed"
    elif available_count:
        status = "partial"
    else:
        status = "insufficient"
    rows.sort(key=lambda row: (str(row.get("event_date") or ""), int(row.get("horizon_days") or 0)), reverse=True)
    rows.sort(key=lambda row: 0 if row.get("status") in {"positive", "negative"} else 1)
    return {
        "version": "research_observation_points_rule_v1",
        "status": status,
        "as_of_date": trade_date,
        "event_count": len(research_events),
        "point_count": len(rows),
        "available_point_count": available_count,
        "rows": rows,
        "policy": {
            "read_only": True,
            "future_data_used": False,
            "settlement_cutoff": trade_date,
            "disclaimer": "后续观察只用于研究排序和核验，不是买卖指令。",
        },
    }


def _theme_research_feedback(context: dict[str, Any] | None) -> dict[str, Any]:
    """Compress the existing theme review context for a brief theme card."""
    if not isinstance(context, dict):
        return {
            "version": "daily_brief_theme_research_feedback_v1",
            "status": "unavailable",
            "label": "历史验证不可用",
            "reason": "当前题材没有可读取的历史验证上下文。",
            "event_count": 0,
            "before_trade_date": None,
            "source_date_range": {"min_event_date": None, "max_event_date": None},
            "horizons": {},
            "policy": {
                "read_only": True,
                "future_data_used": False,
                "source_version": "theme_review_context_v2",
            },
        }

    horizons: dict[str, dict[str, Any]] = {}
    for horizon, value in (context.get("horizons") or {}).items():
        if not isinstance(value, dict):
            continue
        robustness = value.get("conclusion_robustness")
        horizons[str(horizon)] = {
            "status": value.get("status", "insufficient"),
            "event_count": int(value.get("event_count") or 0),
            "settled_event_count": int(value.get("settled_event_count") or 0),
            "coverage_pct": value.get("coverage_pct"),
            "average_excess_return_pct": value.get("average_excess_return_pct"),
            "benchmark_win_rate_pct": value.get("benchmark_win_rate_pct"),
            "robustness_status": robustness.get("status") if isinstance(robustness, dict) else None,
            "robustness_label": robustness.get("label") if isinstance(robustness, dict) else None,
        }
    return {
        "version": "daily_brief_theme_research_feedback_v1",
        "status": context.get("status", "unavailable"),
        "label": context.get("label", "历史验证不可用"),
        "reason": context.get("reason", "暂无历史验证说明。"),
        "event_count": int(context.get("event_count") or 0),
        "before_trade_date": context.get("before_trade_date"),
        "source_date_range": context.get("source_date_range") or {
            "min_event_date": None,
            "max_event_date": None,
        },
        "horizons": horizons,
        "policy": {
            "read_only": True,
            "future_data_used": False,
            "source_version": context.get("version", "theme_review_context_v2"),
            "disclaimer": "历史验证只作同题材参考，不改变今日评分、阶段或动作信号。",
        },
    }


def _catalyst_rows(
    *,
    trade_date: str,
    previous_date: str | None,
    domain_id: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    events = list_catalyst_events(
        domain_id=domain_id,
        start_date=previous_date or trade_date,
        end_date=trade_date,
        as_of=trade_date,
        limit=limit,
    )
    if previous_date:
        return [event for event in events if str(event.get("event_date") or "")[:10] > previous_date]
    return events


def _theme_compare_item(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    current_score = float(current.get("total_score") or 0)
    previous_score = float(previous.get("total_score") or 0) if previous else None
    return {
        "domain_id": current.get("domain_id"),
        "theme_id": current.get("theme_id"),
        "theme_name": current.get("theme_name"),
        "snapshot_id": current.get("snapshot_id"),
        "snapshot_date": current.get("snapshot_date"),
        "total_score": current_score,
        "previous_score": previous_score,
        "score_delta": round(current_score - previous_score, 2) if previous_score is not None else None,
        "stage_label": current.get("stage_label"),
        "previous_stage_label": previous.get("stage_label") if previous else None,
    }


def _opportunity_compare_item(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    current_score = float(current.get("total_score") or 0)
    previous_score = float(previous.get("total_score") or 0) if previous else None
    return {
        "domain_id": current.get("domain_id"),
        "node_id": current.get("node_id"),
        "node_name": current.get("node_name"),
        "layer_name": current.get("layer_name"),
        "snapshot_date": current.get("snapshot_date"),
        "total_score": current_score,
        "previous_score": previous_score,
        "score_delta": round(current_score - previous_score, 2) if previous_score is not None else None,
    }


def _signal_key(signal: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(signal.get("stock_code") or ""),
        str(signal.get("domain_id") or ""),
        str(signal.get("theme_id") or ""),
        str(signal.get("chain_node_id") or ""),
    )


def _signal_compare_item(
    current: dict[str, Any],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    current_score = float(current.get("total_score") or 0)
    previous_score = float(previous.get("total_score") or 0) if previous else None
    return {
        "snapshot_id": current.get("snapshot_id"),
        "stock_code": current.get("stock_code"),
        "stock_name": current.get("stock_name"),
        "domain_id": current.get("domain_id"),
        "theme_id": current.get("theme_id"),
        "chain_node_id": current.get("chain_node_id"),
        "snapshot_date": current.get("snapshot_date"),
        "total_score": current_score,
        "previous_score": previous_score,
        "score_delta": round(current_score - previous_score, 2) if previous_score is not None else None,
        "action_label": current.get("action_label"),
        "previous_action_label": previous.get("action_label") if previous else None,
        "action_reason": current.get("action_reason"),
    }


def _review_hint_rows(
    conn,
    *,
    trade_date: str,
    domain_id: str | None,
    theme_ids: list[str],
    action_labels: list[str],
) -> list[dict[str, Any]]:
    where = ["snapshot_date<?", "horizon_days IN (5, 10, 20)"]
    params: list[Any] = [trade_date]
    if domain_id:
        where.append("domain_id=?")
        params.append(domain_id)
    if theme_ids:
        where.append("theme_id IN ({})".format(",".join("?" for _ in theme_ids)))
        params.extend(theme_ids)
    if action_labels:
        where.append("action_label IN ({})".format(",".join("?" for _ in action_labels)))
        params.extend(action_labels)
    rows = conn.execute(
        f"""
        SELECT *
        FROM trade_signal_review_v2
        WHERE {' AND '.join(where)}
        ORDER BY snapshot_date DESC, horizon_days ASC, stock_code
        LIMIT 20000
        """,
        tuple(params),
    ).fetchall()
    return [dict(row) for row in rows]


def _benchmark_review_detail(value: Any) -> dict[str, Any]:
    detail = _loads(value, {})
    if not isinstance(detail, dict):
        return {}
    nested = detail.get("benchmark")
    if isinstance(nested, dict):
        return {**nested, **detail}
    return detail


def _review_metric(rows: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    horizon_rows = [row for row in rows if int(row.get("horizon_days") or 0) == horizon]
    settled = [row for row in horizon_rows if str(row.get("status") or "") == "settled"]
    returns = [float(row["forward_return_pct"]) for row in settled if row.get("forward_return_pct") is not None]
    drawdowns = [float(row["max_drawdown_pct"]) for row in settled if row.get("max_drawdown_pct") is not None]
    benchmark_details = [
        _benchmark_review_detail(row.get("detail_json"))
        for row in settled
    ]
    comparable = [
        detail
        for detail in benchmark_details
        if detail.get("benchmark_status") == "passed" and detail.get("excess_return_pct") is not None
    ]
    excess_values = [float(detail["excess_return_pct"]) for detail in comparable]
    outperformed = sum(1 for detail in comparable if detail.get("outcome") == "outperformed")
    return {
        "horizon_days": horizon,
        "review_count": len(horizon_rows),
        "settled_count": len(settled),
        "coverage_pct": round(len(settled) / len(horizon_rows) * 100, 4) if horizon_rows else None,
        "average_forward_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
        "average_excess_return_pct": round(sum(excess_values) / len(excess_values), 4) if excess_values else None,
        "average_max_drawdown_pct": round(sum(drawdowns) / len(drawdowns), 4) if drawdowns else None,
        "benchmark_compared_count": len(comparable),
        "benchmark_win_rate_pct": round(outperformed / len(comparable) * 100, 4) if comparable else None,
    }


def _build_review_hint(
    conn,
    *,
    trade_date: str,
    domain_id: str | None,
    signals: list[dict[str, Any]],
) -> dict[str, Any]:
    theme_ids = sorted({
        str(signal.get("theme_id") or "").strip()
        for signal in signals
        if str(signal.get("theme_id") or "").strip()
    })
    action_labels = sorted({
        str(signal.get("action_label") or "").strip()
        for signal in signals
        if str(signal.get("action_label") or "").strip()
    })
    rows = _review_hint_rows(
        conn,
        trade_date=trade_date,
        domain_id=domain_id,
        theme_ids=theme_ids,
        action_labels=action_labels,
    )
    dates = sorted({str(row.get("snapshot_date") or "") for row in rows if row.get("snapshot_date")})
    metrics = [_review_metric(rows, horizon) for horizon in (5, 10, 20)]
    review_count = sum(int(item["review_count"] or 0) for item in metrics)
    settled_count = sum(int(item["settled_count"] or 0) for item in metrics)
    primary_signal = signals[0] if signals else {}
    return {
        "status": "observed" if settled_count else ("insufficient" if signals else "no_current_signal"),
        "scope": {
            "domain_id": domain_id,
            "theme_ids": theme_ids,
            "action_labels": action_labels,
            "before_trade_date": trade_date,
        },
        "primary_context": {
            "domain_id": primary_signal.get("domain_id") or domain_id,
            "theme_id": primary_signal.get("theme_id"),
            "action_label": primary_signal.get("action_label"),
        },
        "review_row_count": review_count,
        "settled_count": settled_count,
        "source_date_range": {
            "min_snapshot_date": dates[0] if dates else None,
            "max_snapshot_date": dates[-1] if dates else None,
        },
        "horizon_metrics": metrics,
    }


def _build_comparison(
    conn,
    *,
    trade_date: str,
    previous_date: str | None,
    domain_id: str | None,
    themes: list[dict[str, Any]],
    opportunities: list[dict[str, Any]],
    signals: list[dict[str, Any]],
    limit: int,
) -> dict[str, Any]:
    if previous_date is None:
        catalysts = _catalyst_rows(
            trade_date=trade_date,
            previous_date=None,
            domain_id=domain_id,
            limit=limit,
        )
        return {
            "status": "unavailable",
            "previous_trade_date": None,
            "unavailable_reason": "previous_trade_date_missing",
            "theme_changes": {"new": [], "removed": [], "score_up": [], "score_down": [], "stage_changed": []},
            "opportunity_changes": {"new": [], "removed": [], "score_up": [], "score_down": []},
            "signal_changes": {"new": [], "exited": [], "upgraded": [], "downgraded": []},
            "catalysts": catalysts,
        }

    previous_themes = _theme_rows(conn, previous_date, domain_id)
    previous_opportunities = _opportunity_rows(conn, previous_date, domain_id)
    previous_signals = _signal_rows(conn, previous_date, domain_id)
    current_theme_map = {(item["domain_id"], item["theme_id"]): item for item in themes}
    previous_theme_map = {(item["domain_id"], item["theme_id"]): item for item in previous_themes}
    current_opportunity_map = {(item["domain_id"], item["node_id"]): item for item in opportunities}
    previous_opportunity_map = {(item["domain_id"], item["node_id"]): item for item in previous_opportunities}
    current_signal_map = {_signal_key(item): item for item in signals}
    previous_signal_map = {_signal_key(item): item for item in previous_signals}

    theme_changes = {"new": [], "removed": [], "score_up": [], "score_down": [], "stage_changed": []}
    for key, current in current_theme_map.items():
        previous = previous_theme_map.get(key)
        if previous is None:
            theme_changes["new"].append(_theme_compare_item(current, None))
            continue
        item = _theme_compare_item(current, previous)
        delta = float(item["score_delta"] or 0)
        if delta >= _SCORE_CHANGE_THRESHOLD:
            theme_changes["score_up"].append(item)
        elif delta <= -_SCORE_CHANGE_THRESHOLD:
            theme_changes["score_down"].append(item)
        if current.get("stage_label") != previous.get("stage_label"):
            theme_changes["stage_changed"].append(item)
    for key, previous in previous_theme_map.items():
        if key not in current_theme_map:
            theme_changes["removed"].append(_theme_compare_item(previous, None))

    opportunity_changes = {"new": [], "removed": [], "score_up": [], "score_down": []}
    for key, current in current_opportunity_map.items():
        previous = previous_opportunity_map.get(key)
        if previous is None:
            opportunity_changes["new"].append(_opportunity_compare_item(current, None))
            continue
        item = _opportunity_compare_item(current, previous)
        delta = float(item["score_delta"] or 0)
        if delta >= _SCORE_CHANGE_THRESHOLD:
            opportunity_changes["score_up"].append(item)
        elif delta <= -_SCORE_CHANGE_THRESHOLD:
            opportunity_changes["score_down"].append(item)
    for key, previous in previous_opportunity_map.items():
        if key not in current_opportunity_map:
            opportunity_changes["removed"].append(_opportunity_compare_item(previous, None))

    signal_changes = {"new": [], "exited": [], "upgraded": [], "downgraded": []}
    for key, current in current_signal_map.items():
        previous = previous_signal_map.get(key)
        if previous is None:
            signal_changes["new"].append(_signal_compare_item(current, None))
            continue
        item = _signal_compare_item(current, previous)
        current_priority = _ACTION_PRIORITY.get(str(current.get("action_label")), 99)
        previous_priority = _ACTION_PRIORITY.get(str(previous.get("action_label")), 99)
        if current_priority < previous_priority:
            signal_changes["upgraded"].append(item)
        elif current_priority > previous_priority:
            signal_changes["downgraded"].append(item)
    for key, previous in previous_signal_map.items():
        if key not in current_signal_map:
            signal_changes["exited"].append(_signal_compare_item(previous, None))

    def trim(mapping: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
        for key, rows in mapping.items():
            rows.sort(key=lambda item: abs(float(item.get("score_delta") or item.get("total_score") or 0)), reverse=True)
            mapping[key] = rows[:limit]
        return mapping

    previous_has_domain_data = bool(previous_themes or previous_opportunities or previous_signals)
    catalysts = _catalyst_rows(
        trade_date=trade_date,
        previous_date=previous_date,
        domain_id=domain_id,
        limit=limit,
    )
    return {
        "status": "comparable" if previous_has_domain_data or not domain_id else "unavailable",
        "previous_trade_date": previous_date,
        "unavailable_reason": None if previous_has_domain_data or not domain_id else "previous_domain_snapshot_missing",
        "theme_changes": trim(theme_changes),
        "opportunity_changes": trim(opportunity_changes),
        "signal_changes": trim(signal_changes),
        "catalysts": catalysts,
    }


def _safe_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed


def _score_text(value: Any) -> str:
    parsed = _safe_float(value)
    return "-" if parsed is None else f"{parsed:.1f}"


def _evidence_ref(
    source_table: str,
    source_id: Any,
    source_date: Any,
    fields: dict[str, Any],
) -> dict[str, Any]:
    return {
        "source_table": source_table,
        "source_id": str(source_id) if source_id else None,
        "source_date": str(source_date) if source_date else None,
        "fields": fields,
    }


def _build_theme_fact_score_summary(
    *,
    domain_id: str | None,
    theme: dict[str, Any],
    trade_date: str,
    analysis_cutoff: str | None = None,
) -> dict[str, Any] | None:
    theme_id = str(theme.get("theme_id") or "").strip()
    if not domain_id or not theme_id:
        return None
    try:
        result = get_theme_detail(
            domain_id=domain_id,
            theme_id=theme_id,
            stock_limit=5,
            include_fact_scores=True,
            fact_date=trade_date,
            include_review_context=False,
            analysis_cutoff=analysis_cutoff,
        )
    except Exception:
        return None
    if not result.get("ok"):
        return None
    detail = result.get("data") or {}
    detail_theme = detail.get("theme") or {}
    summary = detail_theme.get("fact_score_summary")
    return summary if isinstance(summary, dict) else None


def _build_opportunity_fact_score_summary(
    *,
    domain_id: str | None,
    opportunity: dict[str, Any],
    trade_date: str,
    analysis_cutoff: str | None = None,
) -> dict[str, Any] | None:
    if not domain_id or not opportunity.get("node_id"):
        return None
    tickers = list(opportunity.get("a_share_tickers") or [])
    names = list(opportunity.get("a_share_names") or [])
    stocks = [
        {
            "stock_code": code,
            "stock_name": names[index] if index < len(names) else None,
        }
        for index, code in enumerate(tickers[:5])
    ]
    try:
        return build_fact_score_summary(
            stocks,
            mapped_count=len(tickers),
            fact_date=trade_date,
            analysis_cutoff=analysis_cutoff,
            reason="仅展示当前产业链机会节点样本的事实评分分布，不参与产业链机会评分。",
        )
    except Exception:
        return None


def _build_explanation(
    *,
    trade_date: str,
    domain_id: str | None,
    status: str,
    environment: dict[str, Any] | None,
    breadth: dict[str, Any] | None,
    themes: list[dict[str, Any]],
    opportunities: list[dict[str, Any]],
    signals: list[dict[str, Any]],
    overseas_context: dict[str, Any],
    comparison: dict[str, Any],
    review_hint: dict[str, Any],
    risk_flags: list[dict[str, str]],
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    blocking_flags = [flag for flag in risk_flags if flag.get("severity") == "blocking"]
    top_theme = themes[0] if themes else None
    top_opportunity = opportunities[0] if opportunities else None
    top_signal = signals[0] if signals else None
    environment_score = _safe_float(environment.get("total_score")) if environment else None
    top_theme_score = _safe_float(top_theme.get("total_score")) if top_theme else None
    signal_count = len(signals)

    if blocking_flags:
        verdict = {
            "code": "blocked",
            "label": "先补齐输入",
            "severity": "blocking",
        }
        summary = f"{trade_date} 的关键输入存在阻断，当前简报只能用于排查数据质量，暂不形成投研判断。"
    elif top_theme_score is not None and top_theme_score >= 70 and (
        environment_score is None or environment_score >= 55
    ):
        verdict = {
            "code": "watch",
            "label": "重点观察",
            "severity": "positive",
        }
        summary = f"{trade_date} 头部题材评分 {_score_text(top_theme_score)}，市场环境未构成明显拖累，适合聚焦主线核心标的跟踪。"
    elif (top_theme_score is not None and top_theme_score >= 55) or signal_count:
        verdict = {
            "code": "selective",
            "label": "选择性跟踪",
            "severity": "neutral",
        }
        summary = f"{trade_date} 存在结构性题材机会（头部评分 {_score_text(top_theme_score)}），但尚未形成高确定性共振，适合逐条筛选。"
    else:
        verdict = {
            "code": "quiet",
            "label": "观察等待",
            "severity": "neutral",
        }
        summary = f"{trade_date} 暂无强共振主线题材，当前以观察市场宽度、宏观 ERP 与板块轮动为主。"

    drivers: list[dict[str, Any]] = []
    if environment:
        direction = "positive" if (environment_score or 0) >= 65 else "neutral" if (environment_score or 0) >= 50 else "negative"
        drivers.append(
            {
                "driver_id": "market_environment",
                "label": "市场环境",
                "direction": direction,
                "value": environment_score,
                "source_table": "market_environment_snapshot_v2",
                "source_date": environment.get("trade_date"),
                "evidence_refs": [_evidence_ref(
                    "market_environment_snapshot_v2",
                    environment.get("snapshot_id"),
                    environment.get("trade_date"),
                    {
                        "total_score": environment.get("total_score"),
                        "regime_label": environment.get("regime_label"),
                        "quality_status": environment.get("quality_status"),
                    },
                )],
                "rationale": f"{environment.get('regime_label') or '市场环境'}，总分 {_score_text(environment_score)}。",
            }
        )
    if breadth:
        up_count = _safe_float(breadth.get("up_count")) or 0
        down_count = _safe_float(breadth.get("down_count")) or 0
        breadth_ratio = up_count / (up_count + down_count) * 100 if up_count + down_count else None
        direction = "positive" if (breadth_ratio or 0) >= 58 else "neutral" if (breadth_ratio or 0) >= 45 else "negative"
        drivers.append(
            {
                "driver_id": "market_breadth",
                "label": "市场宽度",
                "direction": direction,
                "value": round(breadth_ratio, 2) if breadth_ratio is not None else None,
                "source_table": "market_breadth_daily_v2",
                "source_date": breadth.get("trade_date"),
                "evidence_refs": [_evidence_ref(
                    "market_breadth_daily_v2",
                    breadth.get("source_id"),
                    breadth.get("trade_date"),
                    {
                        "up_count": breadth.get("up_count"),
                        "down_count": breadth.get("down_count"),
                        "limit_up_count": breadth.get("limit_up_count"),
                        "limit_down_count": breadth.get("limit_down_count"),
                        "amount": breadth.get("amount"),
                    },
                )],
                "rationale": f"上涨 {int(up_count)} 家、下跌 {int(down_count)} 家，涨停 {breadth.get('limit_up_count') or 0} 家。",
            }
        )
    overseas_items = overseas_context.get("items") if isinstance(overseas_context, dict) else []
    if isinstance(overseas_items, list) and overseas_items:
        first_item = overseas_items[0]
        metrics = first_item.get("metrics") if isinstance(first_item, dict) else {}
        metrics = metrics if isinstance(metrics, dict) else {}
        change_1d = _safe_float(metrics.get("change_1d_pct"))
        trend_label = str(metrics.get("trend_label") or "未标注")
        value_label = (
            f"1日 {change_1d:+.2f}% · {trend_label}"
            if change_1d is not None
            else trend_label
        )
        drivers.append(
            {
                "driver_id": "overseas_context",
                "label": "海外上下文",
                "direction": "neutral",
                "value_label": value_label,
                "source_table": "overseas_fact_context_link_v2",
                "source_date": first_item.get("observation_date"),
                "target": {"type": "domain", "id": domain_id, "domain_id": domain_id},
                "evidence_refs": [
                    _evidence_ref(
                        "overseas_fact_context_link_v2",
                        item.get("link_id"),
                        item.get("observation_date"),
                        {
                            "series_id": item.get("series_id"),
                            "series_name": item.get("series_name"),
                            "relation_type": item.get("relation_type"),
                            "quality_status": item.get("quality_status"),
                            **(item.get("metrics") if isinstance(item.get("metrics"), dict) else {}),
                        },
                    )
                    for item in overseas_items
                    if isinstance(item, dict)
                ],
                "rationale": (
                    f"{first_item.get('series_name') or first_item.get('series_id')} 的最新来源观测"
                    f"为 {first_item.get('observation_date')}；仅作为领域上下文，不改变正式评分或动作信号。"
                ),
            }
        )
    if top_theme:
        theme_fact_summary = _build_theme_fact_score_summary(
            domain_id=domain_id,
            theme=top_theme,
            trade_date=trade_date,
            analysis_cutoff=analysis_cutoff,
        )
        theme_evidence_refs = [
            _evidence_ref(
                "theme_score_snapshot_v2",
                top_theme.get("snapshot_id"),
                top_theme.get("snapshot_date"),
                {
                    "total_score": top_theme.get("total_score"),
                    "rating": top_theme.get("rating"),
                    "scope_status": top_theme.get("scope_status"),
                },
            ),
            *([_evidence_ref(
                "theme_stage_snapshot_v2",
                top_theme.get("stage_snapshot_id"),
                top_theme.get("stage_date"),
                {
                    "stage_label": top_theme.get("stage_label"),
                    "stage_score": top_theme.get("stage_score"),
                },
            )] if top_theme.get("stage_snapshot_id") else []),
        ]
        if theme_fact_summary:
            theme_evidence_refs.append(
                _evidence_ref(
                    "stock_fact_rule_v2",
                    f"{domain_id}:{top_theme.get('theme_id')}:{trade_date}",
                    theme_fact_summary.get("trade_date") or trade_date,
                    {
                        "status": theme_fact_summary.get("status"),
                        "mapped_count": theme_fact_summary.get("mapped_count"),
                        "sample_count": theme_fact_summary.get("sample_count"),
                        "scored_count": theme_fact_summary.get("scored_count"),
                        "complete_coverage_count": theme_fact_summary.get("complete_coverage_count"),
                        "median_score": theme_fact_summary.get("median_score"),
                        "average_score": theme_fact_summary.get("average_score"),
                    },
                )
            )
        drivers.append(
            {
                "driver_id": "top_theme",
                "label": "头部题材",
                "direction": "positive" if (top_theme_score or 0) >= 70 else "neutral",
                "value": top_theme_score,
                "source_table": "theme_score_snapshot_v2",
                "source_date": top_theme.get("snapshot_date"),
                "target": {"type": "theme", "id": top_theme.get("theme_id"), "domain_id": top_theme.get("domain_id")},
                "evidence_refs": theme_evidence_refs,
                "fact_score_summary": theme_fact_summary,
                "rationale": f"{top_theme.get('theme_name')} 评分 {_score_text(top_theme_score)}，阶段 {top_theme.get('stage_label') or '未定'}。",
            }
        )
    if top_opportunity:
        opportunity_score = _safe_float(top_opportunity.get("total_score"))
        opportunity_fact_summary = _build_opportunity_fact_score_summary(
            domain_id=domain_id,
            opportunity=top_opportunity,
            trade_date=trade_date,
            analysis_cutoff=analysis_cutoff,
        )
        opportunity_evidence_refs = [_evidence_ref(
            "chain_opportunity_snapshot_v2",
            top_opportunity.get("snapshot_id"),
            top_opportunity.get("snapshot_date"),
            {
                "total_score": top_opportunity.get("total_score"),
                "rating": top_opportunity.get("rating"),
                "quality_status": top_opportunity.get("quality_status"),
            },
        )]
        if opportunity_fact_summary:
            opportunity_evidence_refs.append(
                _evidence_ref(
                    "stock_fact_rule_v2",
                    f"{domain_id}:{top_opportunity.get('node_id')}:{trade_date}",
                    opportunity_fact_summary.get("trade_date") or trade_date,
                    {
                        "status": opportunity_fact_summary.get("status"),
                        "mapped_count": opportunity_fact_summary.get("mapped_count"),
                        "sample_count": opportunity_fact_summary.get("sample_count"),
                        "scored_count": opportunity_fact_summary.get("scored_count"),
                        "complete_coverage_count": opportunity_fact_summary.get("complete_coverage_count"),
                        "median_score": opportunity_fact_summary.get("median_score"),
                        "average_score": opportunity_fact_summary.get("average_score"),
                    },
                )
            )
        drivers.append(
            {
                "driver_id": "top_chain_opportunity",
                "label": "产业链机会",
                "direction": "positive" if (opportunity_score or 0) >= 70 else "neutral",
                "value": opportunity_score,
                "source_table": "chain_opportunity_snapshot_v2",
                "source_date": top_opportunity.get("snapshot_date"),
                "target": {
                    "type": "chain_node",
                    "id": top_opportunity.get("node_id"),
                    "domain_id": top_opportunity.get("domain_id"),
                },
                "evidence_refs": opportunity_evidence_refs,
                "fact_score_summary": opportunity_fact_summary,
                "rationale": f"{top_opportunity.get('node_name')} 评分 {_score_text(opportunity_score)}。",
            }
        )
    if top_signal:
        signal_score = _safe_float(top_signal.get("total_score"))
        action_label = str(top_signal.get("action_label") or "")
        drivers.append(
            {
                "driver_id": "priority_signal",
                "label": "优先动作",
                "direction": "positive" if action_label in {"candidate", "research", "track"} else "neutral",
                "value": signal_score,
                "source_table": "trade_signal_snapshot_v2",
                "source_date": top_signal.get("snapshot_date"),
                "target": {"type": "stock", "id": top_signal.get("stock_code"), "domain_id": top_signal.get("domain_id")},
                "evidence_refs": [_evidence_ref(
                    "trade_signal_snapshot_v2",
                    top_signal.get("snapshot_id"),
                    top_signal.get("snapshot_date"),
                    {
                        "stock_code": top_signal.get("stock_code"),
                        "total_score": top_signal.get("total_score"),
                        "action_label": top_signal.get("action_label"),
                        "quality_status": top_signal.get("quality_status"),
                    },
                )],
                "rationale": f"{top_signal.get('stock_name') or top_signal.get('stock_code')} 标记为 {_ACTION_LABELS.get(action_label, action_label)}，评分 {_score_text(signal_score)}。",
            }
        )

    score_up = comparison.get("theme_changes", {}).get("score_up", [])
    stage_changed = comparison.get("theme_changes", {}).get("stage_changed", [])
    catalysts = comparison.get("catalysts", [])
    if score_up or stage_changed:
        first_change = (score_up or stage_changed)[0]
        drivers.append(
            {
                "driver_id": "theme_change",
                "label": "题材变化",
                "direction": "positive" if score_up else "neutral",
                "value": first_change.get("score_delta"),
                "source_table": "theme_score_snapshot_v2",
                "source_date": first_change.get("snapshot_date"),
                "target": {"type": "theme", "id": first_change.get("theme_id"), "domain_id": first_change.get("domain_id")},
                "evidence_refs": [_evidence_ref(
                    "theme_score_snapshot_v2",
                    first_change.get("snapshot_id"),
                    first_change.get("snapshot_date"),
                    {
                        "total_score": first_change.get("total_score"),
                        "previous_score": first_change.get("previous_score"),
                        "score_delta": first_change.get("score_delta"),
                    },
                )],
                "rationale": f"{first_change.get('theme_name')} 较上一可比日变化 {_score_text(first_change.get('score_delta'))}。",
            }
        )
    if catalysts:
        catalyst = catalysts[0]
        drivers.append(
            {
                "driver_id": "catalyst",
                "label": "催化事件",
                "direction": "positive" if catalyst.get("direction") == "positive" else "neutral",
                "value": _safe_float(catalyst.get("impact_score")),
                "source_table": "catalyst_event_v2",
                "source_date": catalyst.get("event_date"),
                "target": {"type": "catalyst", "id": catalyst.get("event_id"), "domain_id": catalyst.get("domain_id")},
                "evidence_refs": [_evidence_ref(
                    "catalyst_event_v2",
                    catalyst.get("source_id") or catalyst.get("event_id"),
                    catalyst.get("event_date"),
                    {
                        "impact_score": catalyst.get("impact_score"),
                        "direction": catalyst.get("direction"),
                        "title": catalyst.get("title"),
                    },
                )],
                "rationale": f"{catalyst.get('title')}，影响分 {_score_text(catalyst.get('impact_score'))}。",
            }
        )
    review_metrics = review_hint.get("horizon_metrics") or []
    settled_count = int(review_hint.get("settled_count") or 0)
    if review_hint.get("status") == "observed" and settled_count:
        best_metric = max(review_metrics, key=lambda item: int(item.get("settled_count") or 0), default={})
        drivers.append(
            {
                "driver_id": "review_history",
                "label": "历史表现",
                "direction": "positive"
                if (_safe_float(best_metric.get("average_excess_return_pct")) or 0) > 0
                else "neutral",
                "value": _safe_float(best_metric.get("average_excess_return_pct")),
                "source_table": "trade_signal_review_v2",
                "source_date": (review_hint.get("source_date_range") or {}).get("max_snapshot_date"),
                "evidence_refs": [_evidence_ref(
                    "trade_signal_review_v2",
                    None,
                    (review_hint.get("source_date_range") or {}).get("max_snapshot_date"),
                    {
                        "horizon_days": best_metric.get("horizon_days"),
                        "settled_count": best_metric.get("settled_count"),
                        "average_excess_return_pct": best_metric.get("average_excess_return_pct"),
                    },
                )],
                "rationale": f"T+{best_metric.get('horizon_days')} 已结算 {best_metric.get('settled_count')} 条，平均超额 {_score_text(best_metric.get('average_excess_return_pct'))}%。",
            }
        )
    elif signals:
        drivers.append(
            {
                "driver_id": "review_history",
                "label": "历史表现",
                "direction": "risk",
                "value": None,
                "source_table": "trade_signal_review_v2",
                "source_date": (review_hint.get("source_date_range") or {}).get("max_snapshot_date"),
                "evidence_refs": [_evidence_ref(
                    "trade_signal_review_v2",
                    None,
                    (review_hint.get("source_date_range") or {}).get("max_snapshot_date"),
                    {"status": "insufficient", "settled_count": settled_count},
                )],
                "rationale": "当前同类动作历史结算样本不足，不能用收益复盘强化判断。",
            }
        )

    actions: list[dict[str, Any]] = []
    if top_theme:
        actions.append(
            {
                "action_id": "open_top_theme",
                "label": "查看头部题材",
                "target_type": "theme",
                "target_id": top_theme.get("theme_id"),
                "rationale": f"题材评分 {_score_text(top_theme.get('total_score'))}，优先确认新闻、阶段和产业链解释。",
            }
        )
    if top_signal:
        actions.append(
            {
                "action_id": "open_priority_signal",
                "label": "查看优先个股",
                "target_type": "stock",
                "target_id": top_signal.get("stock_code"),
                "rationale": f"动作标签 {_ACTION_LABELS.get(str(top_signal.get('action_label')), str(top_signal.get('action_label')))}，需要核查评分依据和风险。",
            }
        )
    review_metrics = review_hint.get("horizon_metrics") or []
    review_metric = next(
        (item for item in review_metrics if int(item.get("review_count") or 0) > 0),
        None,
    )
    if review_metric:
        actions.append(
            {
                "action_id": "open_signal_review",
                "label": "查看同类复盘",
                "target_type": "signal_review",
                "target_id": str(review_metric.get("horizon_days") or ""),
                "rationale": f"已有 T+{review_metric.get('horizon_days')} 历史复盘样本，可检查收益、超额和回撤。",
            }
        )
    if blocking_flags:
        actions.insert(
            0,
            {
                "action_id": "fix_blocking_inputs",
                "label": "补齐阻断数据",
                "target_type": "data_quality",
                "target_id": domain_id or "market",
                "rationale": "阻断项会影响当日投研判断，需先回到数据质量面板或每日更新任务排查。",
            },
        )

    return {
        "explanation_version": _EXPLANATION_VERSION,
        "trade_date": trade_date,
        "status": status,
        "verdict": verdict,
        "summary": summary,
        "drivers": drivers[:8],
        "actions": actions[:4],
        "risk_notes": [
            {
                "code": flag.get("code"),
                "label": flag.get("label"),
                "severity": flag.get("severity"),
            }
            for flag in risk_flags
        ],
        "source_tables": [
            "market_environment_snapshot_v2",
            "market_breadth_daily_v2",
            "theme_score_snapshot_v2",
            "theme_stage_snapshot_v2",
            "stock_fact_rule_v2",
            "chain_opportunity_snapshot_v2",
            "trade_signal_snapshot_v2",
            "trade_signal_review_v2",
            "catalyst_event_v2",
            "overseas_fact_context_link_v2",
        ],
    }


def _risk_flags(
    *,
    trade_date: str,
    domain_id: str | None,
    environment: dict[str, Any] | None,
    breadth: dict[str, Any] | None,
    themes: list[dict[str, Any]],
    opportunities: list[dict[str, Any]],
    signals: list[dict[str, Any]],
) -> list[dict[str, str]]:
    flags: list[dict[str, str]] = []

    def add(code: str, label: str, severity: str = "warning") -> None:
        flags.append({"code": code, "label": label, "severity": severity})

    if environment is None:
        add("market_environment_missing", "缺少市场环境快照", "blocking")
    elif environment["trade_date"] != trade_date:
        add("market_environment_stale", f"市场环境沿用 {environment['trade_date']} 快照")
    elif environment["quality_status"] not in {"passed", "verified", "accepted"}:
        add("market_environment_partial", "市场环境输入不完整")
    if breadth is None:
        add("market_breadth_missing", "缺少市场宽度数据", "blocking")
    elif breadth["trade_date"] != trade_date:
        add("market_breadth_stale", f"市场宽度沿用 {breadth['trade_date']} 数据")
    elif breadth["quality_status"] not in {"passed", "verified", "accepted"}:
        add("market_breadth_partial", "市场宽度数据部分可用")
    if domain_id:
        if not themes:
            add("theme_score_missing", "所选领域缺少题材评分", "blocking")
        elif any(item["snapshot_date"] != trade_date for item in themes):
            add("theme_score_stale", "部分题材评分不是简报日快照")
        if not opportunities:
            add("chain_opportunity_missing", "所选领域缺少产业链机会评分")
        if signals and any(item["quality_status"] == "partial" for item in signals):
            add("trade_signal_partial", "部分动作信号使用代理或缺失因子")
    return flags


def build_daily_research_brief(
    *,
    trade_date: str | None = None,
    domain_id: str | None = None,
    limit: int = 8,
    as_of: str | None = None,
    text_as_of: str | None = None,
    universe_snapshot_id: str | None = None,
    published_board_reader=None,
) -> dict[str, Any]:
    init_db()
    clean_domain_id = str(domain_id or "").strip() or None
    clean_limit = max(1, min(int(limit), 30))
    conn = get_conn()
    try:
        effective_date = _date10(trade_date) or _latest_brief_date(conn, clean_domain_id)
        cutoff = analysis_cutoff_for_date(effective_date, as_of)
        text_cutoff = text_observation_for_date(
            effective_date, text_as_of if text_as_of is not None else cutoff if as_of is not None else None)
        requested_scopes = {universe_snapshot_id} if universe_snapshot_id else None
        environment = _latest_market_environment(conn, effective_date, as_of=cutoff)
        breadth = _latest_market_breadth(conn, effective_date, as_of=cutoff)
        themes = _theme_rows(conn, effective_date, clean_domain_id, as_of=cutoff, universe_snapshot_ids=requested_scopes)
        universe_snapshot_ids = {
            str(theme.get("universe_snapshot_id") or "")
            for theme in themes
            if str(theme.get("universe_snapshot_id") or "").strip()
        }
        opportunities = _opportunity_rows(
            conn,
            effective_date,
            clean_domain_id,
            universe_snapshot_ids=universe_snapshot_ids,
            as_of=cutoff,
        )
        overseas_context = _overseas_context(conn, effective_date, clean_domain_id)
        signals = _signal_rows(
            conn,
            effective_date,
            clean_domain_id,
            theme_ids={str(theme.get("theme_id") or "") for theme in themes},
            universe_snapshot_ids=universe_snapshot_ids,
            as_of=cutoff,
        )
        research_events = _research_event_rows(conn, effective_date, clean_domain_id, clean_limit, as_of=cutoff)
        follow_up_observations = _follow_up_observations(research_events, effective_date)
        review_hint = _build_review_hint(
            conn,
            trade_date=effective_date,
            domain_id=clean_domain_id,
            signals=signals,
        )
        previous_date = _previous_trade_date(conn, effective_date, clean_domain_id)
        comparison = _build_comparison(
            conn,
            trade_date=effective_date,
            previous_date=previous_date,
            domain_id=clean_domain_id,
            themes=themes,
            opportunities=opportunities,
            signals=signals,
            limit=clean_limit,
        )
        text_impact = brief_impacts(conn, as_of=datetime.fromisoformat(text_cutoff), domain_id=clean_domain_id)
    finally:
        conn.close()

    theme_review_contexts: dict[str, dict[str, Any]] = {}
    for theme in themes[:clean_limit]:
        theme_id = str(theme.get("theme_id") or "").strip()
        if not theme_id:
            continue
        context_result = build_theme_review_context(
            domain_id=clean_domain_id or str(theme.get("domain_id") or "").strip(),
            theme_id=theme_id,
            before_trade_date=effective_date,
        )
        if context_result.get("ok") and context_result.get("data"):
            theme_review_contexts[theme_id] = context_result["data"]

    for theme in themes[:clean_limit]:
        theme["research_feedback"] = _theme_research_feedback(
            theme_review_contexts.get(str(theme.get("theme_id") or ""))
        )

    action_counts: dict[str, int] = {}
    for signal in signals:
        action = str(signal["action_label"] or "unknown")
        action_counts[action] = action_counts.get(action, 0) + 1

    flags = _risk_flags(
        trade_date=effective_date,
        domain_id=clean_domain_id,
        environment=environment,
        breadth=breadth,
        themes=themes,
        opportunities=opportunities,
        signals=signals,
    )
    blocking_count = sum(flag["severity"] == "blocking" for flag in flags)
    status = "blocked" if blocking_count else "partial" if flags else "passed"
    explanation = _build_explanation(
        trade_date=effective_date,
        domain_id=clean_domain_id,
        status=status,
        environment=environment,
        breadth=breadth,
        themes=themes,
        opportunities=opportunities,
        signals=signals,
        overseas_context=overseas_context,
        comparison=comparison,
        review_hint=review_hint,
        risk_flags=flags,
        analysis_cutoff=cutoff,
    )
    market_quality_values = {
        str(item["quality_status"])
        for item in (environment, breadth)
        if item is not None
    }
    market_status = (
        "missing"
        if environment is None and breadth is None
        else "passed"
        if environment is not None
        and breadth is not None
        and market_quality_values <= {"passed", "verified", "accepted"}
        else "partial"
    )

    sector_observations = None
    sector_observations_status: str | None = None
    sector_observations_unavailable_reason: str | None = None
    if published_board_reader:
        try:
            sector_observations = published_board_reader(trade_date=effective_date)
            sector_observations_status = "observed" if sector_observations else "empty"
        except ValueError as exc:
            sector_observations = None
            sector_observations_status = "unavailable"
            sector_observations_unavailable_reason = str(exc)

    qdc_watermarks = None
    recent_breadth_series: list[dict[str, Any]] | None = None
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        try:
            from app.platform_data.query_facade import get_watermarks

            wm = get_watermarks()
            qdc_watermarks = {
                domain: {
                    "platform_updated_at": info.get("platform_updated_at"),
                    "source_min_day": info.get("source_min_day"),
                    "source_max_day": info.get("source_max_day"),
                    "publication_id": info.get("publication_id"),
                }
                for domain in ("stock_daily", "limit_status", "board_industry", "index_daily")
                if (info := (wm.get("domains") or {}).get(domain))
            }
        except (OSError, ValueError):
            qdc_watermarks = None
        if breadth is not None:
            try:
                from app.data_history.market_breadth import derive_market_breadth_history_from_qdc

                hist = derive_market_breadth_history_from_qdc(effective_date, lookback_sessions=14)
                if hist:
                    recent_breadth_series = [
                        {
                            "trade_date": row.get("trade_date"),
                            "amount": row.get("amount"),
                            "amount_unit": row.get("amount_unit"),
                            "up_count": row.get("up_count"),
                            "down_count": row.get("down_count"),
                        }
                        for row in reversed(hist)
                    ]
            except (OSError, ValueError):
                recent_breadth_series = None

    return {
        "ok": True,
        "data": {
            "brief_version": DAILY_RESEARCH_BRIEF_VERSION,
            "version_contract": {
                "theme_score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                "theme_stage_version": THEME_STAGE_VERSION,
                "trade_signal_version": TRADE_SIGNAL_SCORE_VERSION,
                "linkage_status": "v2_aligned",
            },
            "trade_date": effective_date,
            "analysis_cutoff": cutoff,
            "text_observation_cutoff": text_cutoff,
            "generated_at": _now(),
            "status": status,
            "domain_id": clean_domain_id,
            "market": {
                "quality_status": market_status,
                "environment": environment,
                "breadth": breadth,
                "recent_breadth_series": recent_breadth_series,
                "sector_observations": sector_observations,
                "sector_observations_status": sector_observations_status,
                "sector_observations_unavailable_reason": sector_observations_unavailable_reason,
                "qdc_watermarks": qdc_watermarks,
            },
            "domain": {
                "domain_id": clean_domain_id,
                "theme_count": len(themes),
                "opportunity_count": len(opportunities),
                "signal_count": len(signals),
                "research_event_count": len(research_events),
                "action_counts": action_counts,
                "text_impact": text_impact,
                "top_themes": themes[:clean_limit],
                "top_opportunities": opportunities[:clean_limit],
            },
            "overseas_context": overseas_context,
            "priority_signals": signals[:clean_limit],
            "comparison": comparison,
            "review_hint": review_hint,
            "theme_review_contexts": theme_review_contexts,
            "explanation": explanation,
            "research_events": research_events,
            "follow_up_observations": follow_up_observations,
            "risk_flags": flags,
            "writes_performed": False,
            "source_tables": [
                "market_environment_snapshot_v2",
                "market_breadth_daily_v2",
                "theme_score_snapshot_v2",
                "theme_stage_snapshot_v2",
                "stock_fact_rule_v2",
                "chain_opportunity_snapshot_v2",
                "trade_signal_snapshot_v2",
                "news_navigation_pair_v2",
                "news_navigation_job_v2",
                "domain_node_binding_v2",
                "market_driver_reading_v2",
                "trade_signal_review_v2",
                "research_event_v2",
                "research_basket_return_v2",
                "catalyst_event_v2",
                "overseas_fact_context_link_v2",
            ],
        },
        "error": None,
    }


__all__ = ["DAILY_RESEARCH_BRIEF_VERSION", "build_daily_research_brief"]
