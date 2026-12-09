from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.data_history.stock_connect_calendar import get_stock_connect_applicable_dates
from app.data_history.trade_calendar import (
    get_official_history_scope,
    get_open_trade_dates,
    get_trade_calendar_quality,
)
from app.db.connection import get_conn, init_db


_COVERAGE_TABLES: dict[str, dict[str, Any]] = {
    "stock_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "stock_code",
        "entity_param": "stock_code",
        "filter_columns": {"source_id", "stock_code"},
        "ingest_column": "fetched_at",
    },
    "sector_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "sector_code",
        "entity_param": "sector_code",
        "filter_columns": {"source_id", "sector_code"},
        "ingest_column": "fetched_at",
    },
    "market_breadth_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": None,
        "entity_param": None,
        "filter_columns": {"source_id"},
        "ingest_column": "fetched_at",
    },
    "market_moneyflow_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": None,
        "entity_param": None,
        "filter_columns": {"source_id"},
        "ingest_column": "fetched_at",
        "calendar_kind": "stock_connect",
    },
    "stock_moneyflow_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "stock_code",
        "entity_param": "stock_code",
        "filter_columns": {"source_id", "stock_code"},
        "ingest_column": "fetched_at",
    },
    "stock_valuation_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "stock_code",
        "entity_param": "stock_code",
        "filter_columns": {"source_id", "stock_code"},
        "ingest_column": "fetched_at",
    },
    "macro_series_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "series_id",
        "entity_param": "series_id",
        "filter_columns": {"source_id", "series_id"},
        "ingest_column": "fetched_at",
    },
    "overseas_commodity_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "series_id",
        "entity_param": "series_id",
        "filter_columns": {"source_id", "series_id"},
        "ingest_column": "fetched_at",
    },
    "stock_limit_event_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": "stock_code",
        "entity_param": "stock_code",
        "filter_columns": {"source_id", "stock_code"},
        "ingest_column": "fetched_at",
    },
    "market_snapshot_daily_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": None,
        "entity_param": None,
        "filter_columns": {"snapshot_type"},
        "ingest_column": "created_at",
    },
    "market_environment_snapshot_v2": {
        "date_column": "trade_date",
        "dimension": "trade_date",
        "entity_column": None,
        "entity_param": None,
        "filter_columns": {"score_version"},
        "ingest_column": "updated_at",
    },
    "theme_score_snapshot_v2": {
        "date_column": "snapshot_date",
        "dimension": "snapshot_date",
        "entity_column": "theme_id",
        "entity_param": "theme_id",
        "filter_columns": {"domain_id", "theme_id", "score_version"},
        "ingest_column": "updated_at",
    },
    "theme_stage_snapshot_v2": {
        "date_column": "snapshot_date",
        "dimension": "snapshot_date",
        "entity_column": "theme_id",
        "entity_param": "theme_id",
        "filter_columns": {"domain_id", "theme_id", "stage_version"},
        "ingest_column": "updated_at",
    },
    "chain_opportunity_snapshot_v2": {
        "date_column": "snapshot_date",
        "dimension": "snapshot_date",
        "entity_column": "node_id",
        "entity_param": "node_id",
        "filter_columns": {"domain_id", "node_id", "score_version"},
        "ingest_column": "updated_at",
    },
}


_SOURCE_FACT_METADATA: dict[str, dict[str, Any]] = {
    "trade_calendar_v2": {
        "label": "官方交易日历",
        "source_policy": "official_trade_calendar",
        "required_for_daily": True,
        "dimension": "trade_date",
    },
    "stock_basic_v2": {
        "label": "股票基础资料",
        "source_policy": "approved_stock_master",
        "required_for_daily": True,
        "dimension": "entity",
    },
    "market_universe_member_v2": {
        "label": "市场宇宙成员状态",
        "source_policy": "universe_snapshot",
        "required_for_daily": True,
        "dimension": "snapshot_date",
    },
    "stock_daily_v2": {
        "label": "个股日行情",
        "source_policy": "approved_stock_daily",
        "required_for_daily": True,
        "dimension": "trade_date",
    },
    "stock_financial_v2": {
        "label": "个股财务事实",
        "source_policy": "approved_financial",
        "required_for_daily": True,
        "dimension": "report_period",
    },
    "stock_moneyflow_daily_v2": {
        "label": "个股资金流事实",
        "source_policy": "approved_stock_moneyflow",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
    "stock_valuation_daily_v2": {
        "label": "个股估值事实",
        "source_policy": "approved_valuation",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
    "choice_sector_membership_v2": {
        "label": "Choice 历史板块成员",
        "source_policy": "choice_sector",
        "required_for_daily": True,
        "dimension": "interval",
    },
    "sector_daily_v2": {
        "label": "Choice 板块日行情",
        "source_policy": "choice_sector",
        "required_for_daily": True,
        "dimension": "trade_date",
    },
    "market_breadth_daily_v2": {
        "label": "市场宽度事实",
        "source_policy": "approved_market_breadth",
        "required_for_daily": True,
        "dimension": "trade_date",
    },
    "market_moneyflow_daily_v2": {
        "label": "市场资金流事实",
        "source_policy": "approved_market_moneyflow",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
    "stock_limit_event_v2": {
        "label": "个股涨跌停事件",
        "source_policy": "approved_limit_events",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
    "news_policy_raw_v2": {
        "label": "新闻政策原文",
        "source_policy": "approved_news_history",
        "required_for_daily": False,
        "dimension": "event_date",
    },
    "macro_series_daily_v2": {
        "label": "宏观序列事实",
        "source_policy": "approved_macro_series",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
    "overseas_commodity_daily_v2": {
        "label": "海外商品事实",
        "source_policy": "approved_overseas_series",
        "required_for_daily": False,
        "dimension": "trade_date",
    },
}


def supported_coverage_tables() -> list[str]:
    return list(_COVERAGE_TABLES)


def _normalize_date(value: str) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    elif len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid coverage date: {value!r}") from exc


def _scope_key(
    table_key: str,
    *,
    source_id: str | None,
    stock_code: str | None,
    sector_code: str | None,
    domain_id: str | None,
    theme_id: str | None,
    node_id: str | None,
    snapshot_type: str | None,
    score_version: str | None,
) -> str:
    parts = [table_key]
    for key, value in (
        ("source", source_id),
        ("stock", stock_code),
        ("sector", sector_code),
        ("domain", domain_id),
        ("theme", theme_id),
        ("node", node_id),
        ("snapshot", snapshot_type),
        ("version", score_version),
    ):
        if value:
            parts.append(f"{key}={value}")
    return "|".join(parts)


def get_table_coverage(
    table_key: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    stock_code: str | None = None,
    sector_code: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    node_id: str | None = None,
    snapshot_type: str | None = None,
    score_version: str | None = None,
) -> dict[str, Any]:
    definition = _COVERAGE_TABLES.get(table_key)
    if definition is None:
        raise ValueError(f"Unsupported coverage table: {table_key}")
    if table_key == "sector_daily_v2":
        if source_id not in (None, "choice/sector"):
            raise ValueError("sector_daily_v2 coverage only supports source_id=choice/sector")
        from app.data_history.sector_daily_canonical import get_choice_sector_daily_coverage

        return get_choice_sector_daily_coverage(
            start_date=start_date,
            end_date=end_date,
            market=market,
            sector_code=sector_code,
        )
    requested_filters = {
        "source_id": source_id,
        "stock_code": stock_code,
        "sector_code": sector_code,
        "domain_id": domain_id,
        "theme_id": theme_id,
        "node_id": node_id,
        "snapshot_type": snapshot_type,
        "score_version": score_version,
    }
    for name, value in requested_filters.items():
        if value and name not in definition["filter_columns"]:
            raise ValueError(f"Filter {name} is not supported for {table_key}")

    date_column = definition["date_column"]
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in requested_filters.items():
        if value:
            clauses.append(f"{column}=?")
            params.append(value)

    init_db()
    conn = get_conn()
    try:
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        observed_bounds = conn.execute(
            f"SELECT MIN({date_column}) AS min_date, MAX({date_column}) AS max_date "
            f"FROM {table_key}{where}",
            params,
        ).fetchone()
        observed_min = observed_bounds["min_date"] if observed_bounds else None
        observed_max = observed_bounds["max_date"] if observed_bounds else None
        start = _normalize_date(start_date) if start_date else observed_min
        end = _normalize_date(end_date) if end_date else observed_max
        if start and end and start > end:
            raise ValueError("start_date must be earlier than or equal to end_date")
        actual_dates: list[str] = []
        latest_ingested_at = None
        if start and end:
            range_clauses = list(clauses) + [f"{date_column}>=?", f"{date_column}<=?"]
            range_params = [*params, start, end]
            actual_rows = conn.execute(
                f"SELECT DISTINCT {date_column} AS business_date "
                f"FROM {table_key} WHERE {' AND '.join(range_clauses)} "
                "ORDER BY business_date",
                range_params,
            ).fetchall()
            actual_dates = [str(row["business_date"]) for row in actual_rows if row["business_date"]]
            latest_row = conn.execute(
                f"SELECT MAX({date_column}) AS latest_business_date, "
                f"MAX({definition['ingest_column']}) AS latest_ingested_at "
                f"FROM {table_key} WHERE {' AND '.join(range_clauses)}",
                range_params,
            ).fetchone()
            latest_business_date = latest_row["latest_business_date"] if latest_row else None
            latest_ingested_at = latest_row["latest_ingested_at"] if latest_row else None
        else:
            latest_business_date = observed_max
    finally:
        conn.close()

    calendar_quality = get_trade_calendar_quality(market=market)
    not_applicable_dates: list[str] = []
    if start and end:
        if definition.get("calendar_kind") == "stock_connect":
            expected_dates, not_applicable_dates = get_stock_connect_applicable_dates(start, end)
        else:
            expected_dates = get_open_trade_dates(start, end, market=market)
    else:
        expected_dates = []
    calendar_available = bool(expected_dates) or bool(calendar_quality.get("open_date_count"))
    actual_set = set(actual_dates)
    expected_set = set(expected_dates)
    missing_dates = sorted(expected_set - actual_set)
    covered_dates = sorted(actual_set & expected_set)
    has_calendar_scope = bool(expected_dates or not_applicable_dates)
    if not has_calendar_scope:
        coverage_status = "calendar_out_of_range" if calendar_available else "calendar_missing"
        coverage_pct = None
    else:
        coverage_pct = round(len(covered_dates) / len(expected_dates) * 100, 2) if expected_dates else 100.0
        coverage_status = "passed" if not missing_dates else ("failed" if not covered_dates else "warning")

    return {
        "table_key": table_key,
        "coverage_dimension": definition["dimension"],
        "scope_key": _scope_key(
            table_key,
            source_id=source_id,
            stock_code=stock_code,
            sector_code=sector_code,
            domain_id=domain_id,
            theme_id=theme_id,
            node_id=node_id,
            snapshot_type=snapshot_type,
            score_version=score_version,
        ),
        "market": market,
        "source_id": source_id,
        "stock_code": stock_code,
        "sector_code": sector_code,
        "domain_id": domain_id,
        "theme_id": theme_id,
        "node_id": node_id,
        "snapshot_type": snapshot_type,
        "score_version": score_version,
        "start_date": start,
        "end_date": end,
        "min_business_date": observed_min,
        "max_business_date": observed_max,
        "latest_business_date": latest_business_date,
        "latest_ingested_at": latest_ingested_at,
        "expected_date_count": len(expected_dates) if has_calendar_scope else None,
        "expected_start_date": expected_dates[0] if expected_dates else None,
        "expected_end_date": expected_dates[-1] if expected_dates else None,
        "covered_date_count": len(covered_dates) if has_calendar_scope else len(actual_dates),
        "missing_date_count": len(missing_dates) if has_calendar_scope else None,
        "missing_dates": missing_dates[:500],
        "missing_dates_truncated": len(missing_dates) > 500,
        "calendar_expected_date_count": (
            len(expected_dates) + len(not_applicable_dates)
            if expected_dates or not_applicable_dates
            else None
        ),
        "applicable_date_count": len(expected_dates) if expected_dates else None,
        "not_applicable_date_count": len(not_applicable_dates) if expected_dates or not_applicable_dates else None,
        "not_applicable_dates": not_applicable_dates[:500],
        "not_applicable_dates_truncated": len(not_applicable_dates) > 500,
        "date_scope_note": (
            "按沪深港通适用日计算；A 股开市但港股/沪深港通关闭的日期单独标记为不适用。"
            if definition.get("calendar_kind") == "stock_connect"
            else None
        ),
        "observed_date_count": len(actual_dates),
        "coverage_pct": coverage_pct,
        "coverage_status": coverage_status,
        "calendar_available": calendar_available,
        "calendar_status": calendar_quality.get("calendar_status"),
        "calendar_source_count": calendar_quality.get("source_count") or 0,
    }


def _normalize_source_fact_status(value: Any) -> str:
    status = str(value or "").strip().lower()
    if status in {"passed", "ready", "verified", "reviewed", "succeeded", "observed"}:
        return "passed"
    if status in {"not_applicable", "no_due_period", "not_required"}:
        return "not_applicable"
    if status in {"pending", "pending_snapshots", "pending_source", "pending_data"}:
        return "pending"
    if status in {"partial", "warning", "degraded", "incomplete"}:
        return "partial"
    if status in {
        "blocked",
        "failed",
        "empty",
        "missing",
        "calendar_missing",
        "calendar_out_of_range",
        "stock_universe_missing",
        "source_failed",
        "error",
    }:
        return "blocked"
    return "partial" if status else "blocked"


def _source_fact_row(
    table_key: str,
    quality: dict[str, Any],
    *,
    status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    coverage_pct: float | None = None,
    expected_observation_count: int | None = None,
    covered_observation_count: int | None = None,
    missing_observation_count: int | None = None,
    observed_count: int | None = None,
    source_count: int | None = None,
    row_count: int | None = None,
    quality_note: str | None = None,
) -> dict[str, Any]:
    metadata = _SOURCE_FACT_METADATA[table_key]
    raw_status = status or quality.get("coverage_status") or quality.get("status")
    return {
        "table_key": table_key,
        "label": metadata["label"],
        "data_layer": "source_fact",
        "required_for_daily": bool(metadata["required_for_daily"]),
        "source_policy": metadata["source_policy"],
        "coverage_dimension": metadata["dimension"],
        "coverage_status": _normalize_source_fact_status(raw_status),
        "coverage_pct": coverage_pct if coverage_pct is not None else quality.get("coverage_pct"),
        "start_date": start_date or quality.get("start_date") or quality.get("min_business_date"),
        "end_date": end_date or quality.get("end_date") or quality.get("max_business_date"),
        "latest_business_date": quality.get("latest_business_date") or quality.get("latest_as_of_date"),
        "latest_ingested_at": quality.get("latest_ingested_at") or quality.get("latest_fetched_at") or quality.get("latest_built_at"),
        "expected_date_count": quality.get("expected_date_count"),
        "covered_date_count": quality.get("covered_date_count"),
        "missing_date_count": quality.get("missing_date_count"),
        "missing_dates": list(quality.get("missing_dates") or []),
        "missing_dates_truncated": bool(quality.get("missing_dates_truncated")),
        "expected_observation_count": expected_observation_count,
        "covered_observation_count": covered_observation_count,
        "missing_observation_count": missing_observation_count,
        "observed_count": observed_count,
        "row_count": row_count if row_count is not None else quality.get("row_count"),
        "source_count": source_count if source_count is not None else quality.get("source_count"),
        "quality_note": quality_note or quality.get("quality_note"),
    }


def _get_source_fact_scope(
    *,
    start_date: str | None,
    end_date: str | None,
    market: str,
) -> tuple[str | None, str | None, dict[str, Any]]:
    official_scope = get_official_history_scope(market=market)
    effective_start = start_date or official_scope.get("start_date")
    effective_end = end_date or official_scope.get("end_date")
    if effective_start:
        effective_start = _normalize_date(str(effective_start))
    if effective_end:
        effective_end = _normalize_date(str(effective_end))
    if effective_start and effective_end and effective_start > effective_end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    return effective_start, effective_end, official_scope


def get_source_fact_matrix(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    """Return a read-only coverage matrix for the source-fact layer."""

    effective_start, effective_end, official_scope = _get_source_fact_scope(
        start_date=start_date,
        end_date=end_date,
        market=market,
    )
    rows: list[dict[str, Any]] = []
    specialized_keys = {
        "trade_calendar_v2",
        "stock_basic_v2",
        "stock_financial_v2",
        "market_universe_member_v2",
        "choice_sector_membership_v2",
        "news_policy_raw_v2",
        "overseas_commodity_daily_v2",
    }

    for table_key in _SOURCE_FACT_METADATA:
        if table_key in _COVERAGE_TABLES and table_key not in specialized_keys:
            quality = get_table_coverage(
                table_key,
                start_date=effective_start,
                end_date=effective_end,
                market=market,
            )
            rows.append(_source_fact_row(table_key, quality))

    calendar = get_trade_calendar_quality(market=market)
    rows.append(
        _source_fact_row(
            "trade_calendar_v2",
            calendar,
            status=calendar.get("calendar_status"),
            start_date=calendar.get("min_trade_date"),
            end_date=calendar.get("max_trade_date"),
            coverage_pct=100.0 if calendar.get("open_date_count") else None,
            expected_observation_count=calendar.get("open_date_count") or 0,
            covered_observation_count=calendar.get("open_date_count") or 0,
            observed_count=calendar.get("date_count") or 0,
            row_count=calendar.get("row_count") or 0,
            source_count=calendar.get("source_count") or 0,
            quality_note="官方交易日历已建立" if calendar.get("open_date_count") else "暂无可用开市日记录",
        )
    )

    from app.data_history.news import get_news_quality
    from app.data_history.overseas_facts import get_overseas_fact_coverage
    from app.data_history.stock_basic import get_stock_basic_quality
    from app.data_history.financial_coverage import get_financial_coverage
    from app.data_history.stock_financial import get_stock_financial_quality
    from app.market_universe.choice_industry_membership import get_choice_industry_membership_quality
    from app.market_universe.service import list_universe_snapshots

    basic = get_stock_basic_quality()
    basic_status = "blocked" if not basic.get("row_count") else "passed" if not basic.get("missing_name_count") else "partial"
    rows.append(
        _source_fact_row(
            "stock_basic_v2",
            basic,
            status=basic_status,
            start_date=basic.get("min_list_date"),
            end_date=basic.get("max_list_date"),
            observed_count=basic.get("stock_count") or 0,
            row_count=basic.get("row_count") or 0,
            source_count=basic.get("source_count") or 0,
            quality_note="股票基础资料完整" if basic_status == "passed" else f"缺少股票名称 {basic.get('missing_name_count') or 0} 条",
        )
    )

    financial = get_stock_financial_quality()
    financial_coverage = get_financial_coverage(
        as_of=effective_end or official_scope.get("end_date"),
        detail_limit=0,
        ensure_period_calendar=False,
    )
    financial_status = financial_coverage.get("coverage_status") or "blocked"
    financial_missing = int(financial_coverage.get("reported_incomplete_count") or 0) + int(
        financial_coverage.get("missing_overdue_count") or 0
    )
    rows.append(
        _source_fact_row(
            "stock_financial_v2",
            {**financial, **financial_coverage},
            status=financial_status,
            start_date=financial.get("min_report_period"),
            end_date=financial.get("max_report_period"),
            coverage_pct=financial_coverage.get("coverage_pct"),
            expected_observation_count=financial_coverage.get("expected_cell_count") or 0,
            covered_observation_count=financial_coverage.get("usable_cell_count") or 0,
            missing_observation_count=financial_missing,
            observed_count=financial_coverage.get("eligible_stock_count") or financial.get("stock_count") or 0,
            source_count=len(financial.get("sources") or []),
            quality_note=(
                "到期报告期和必需字段完整"
                if financial_status == "passed"
                else (
                    f"可用 {financial_coverage.get('usable_cell_count') or 0:,} / "
                    f"{financial_coverage.get('expected_cell_count') or 0:,}；"
                    f"已披露但字段不完整 {financial_coverage.get('reported_incomplete_count') or 0:,}；"
                    f"完全无观测 {financial_coverage.get('missing_overdue_count') or 0:,}"
                )
            ),
        )
    )

    universe_snapshots = list_universe_snapshots(
        rule_id="BACKTEST_A",
        market="A_SHARE",
        start_date=effective_start,
        end_date=effective_end,
        limit=5000,
    )
    expected_universe_dates = get_open_trade_dates(effective_start, effective_end, market=market) if effective_start and effective_end else []
    universe_dates = sorted({str(row.get("as_of_date")) for row in universe_snapshots if row.get("as_of_date")})
    universe_missing_dates = sorted(set(expected_universe_dates) - set(universe_dates))
    universe_status = "blocked" if not calendar.get("open_date_count") or not universe_snapshots else "partial" if universe_missing_dates else "passed"
    universe = {
        "coverage_status": universe_status,
        "start_date": effective_start,
        "end_date": effective_end,
        "expected_date_count": len(expected_universe_dates),
        "covered_date_count": len(set(universe_dates) & set(expected_universe_dates)),
        "missing_date_count": len(universe_missing_dates),
        "missing_dates": universe_missing_dates[:500],
        "missing_dates_truncated": len(universe_missing_dates) > 500,
        "snapshot_count": len(universe_snapshots),
        "latest_as_of_date": universe_dates[-1] if universe_dates else None,
        "latest_built_at": max((str(row.get("built_at") or "") for row in universe_snapshots), default=None),
    }
    expected_universe = universe.get("expected_date_count") or 0
    rows.append(
        _source_fact_row(
            "market_universe_member_v2",
            universe,
            status=universe.get("coverage_status"),
            start_date=universe.get("start_date"),
            end_date=universe.get("end_date"),
            coverage_pct=round(universe.get("covered_date_count", 0) / expected_universe * 100, 2) if expected_universe else None,
            expected_observation_count=expected_universe or None,
            covered_observation_count=universe.get("covered_date_count"),
            missing_observation_count=universe.get("missing_date_count"),
            observed_count=universe.get("snapshot_count") or 0,
            quality_note=(
                f"BACKTEST_A 快照 {universe.get('snapshot_count') or 0} 条"
                if universe.get("snapshot_count")
                else "暂无严格市场宇宙快照"
            ),
        )
    )

    membership = get_choice_industry_membership_quality()
    rows.append(
        _source_fact_row(
            "choice_sector_membership_v2",
            membership,
            status=membership.get("coverage_status"),
            start_date=membership.get("min_in_date"),
            end_date=membership.get("max_out_date"),
            observed_count=membership.get("sector_count") or 0,
            row_count=membership.get("row_count") or 0,
            source_count=membership.get("source_count") or 0,
            quality_note=membership.get("quality_note"),
        )
    )

    news = get_news_quality()
    news_status = "blocked" if not news.get("row_count") else "partial" if (
        news.get("missing_title_count") or news.get("missing_text_count") or news.get("missing_url_count")
    ) else "passed"
    rows.append(
        _source_fact_row(
            "news_policy_raw_v2",
            news,
            status=news_status,
            start_date=news.get("min_event_date"),
            end_date=news.get("max_event_date"),
            observed_count=news.get("date_count") or 0,
            row_count=news.get("row_count") or 0,
            source_count=news.get("source_count") or 0,
            quality_note="新闻原文存在缺少标题、正文或链接的记录" if news_status == "partial" else None,
        )
    )

    overseas = get_overseas_fact_coverage(effective_start, effective_end) if effective_start and effective_end else {}
    overseas_series = list((overseas.get("by_series") or {}).values())
    overseas_pct = min((item.get("coverage_pct") or 0.0) for item in overseas_series) if overseas_series else None
    rows.append(
        _source_fact_row(
            "overseas_commodity_daily_v2",
            overseas,
            status=overseas.get("status") or "blocked",
            start_date=overseas.get("start_date"),
            end_date=overseas.get("end_date"),
            coverage_pct=overseas_pct,
            expected_observation_count=len(overseas_series) * (overseas.get("expected_date_count") or 0) if overseas_series else 0,
            covered_observation_count=sum(int(item.get("covered_date_count") or 0) for item in overseas_series),
            missing_observation_count=sum(len(item.get("missing_dates") or []) for item in overseas_series),
            observed_count=len(overseas_series),
            quality_note="暂无海外商品序列覆盖记录" if not overseas_series else None,
        )
    )

    required_rows = [row for row in rows if row["required_for_daily"]]
    required_incomplete = [row for row in required_rows if row["coverage_status"] not in {"passed", "not_applicable"}]
    optional_incomplete = [row for row in rows if not row["required_for_daily"] and row["coverage_status"] not in {"passed", "not_applicable"}]
    summary_status = "blocked" if any(row["coverage_status"] == "blocked" for row in required_incomplete) else "partial" if required_incomplete or optional_incomplete else "passed"
    return {
        "start_date": effective_start,
        "end_date": effective_end,
        "market": market,
        "official_scope": official_scope,
        "source_facts": rows,
        "source_fact_summary": {
            "status": summary_status,
            "count": len(rows),
            "required_count": len(required_rows),
            "required_passed_count": sum(row["coverage_status"] in {"passed", "not_applicable"} for row in required_rows),
            "required_incomplete_count": len(required_incomplete),
            "optional_incomplete_count": len(optional_incomplete),
        },
    }


def get_coverage_matrix(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    calendar = get_trade_calendar_quality(market=market)
    effective_end = end_date
    effective_start = start_date
    if not effective_start and not effective_end and calendar.get("max_trade_date"):
        effective_end = str(calendar["max_trade_date"])
        effective_start = (
            date.fromisoformat(effective_end) - timedelta(days=30)
        ).isoformat()
    rows = [
        get_table_coverage(
            table_key,
            start_date=effective_start,
            end_date=effective_end,
            market=market,
        )
        for table_key in supported_coverage_tables()
    ]
    source_matrix = get_source_fact_matrix(
        start_date=effective_start,
        end_date=effective_end,
        market=market,
    )
    return {
        "market": market,
        "start_date": effective_start,
        "end_date": effective_end,
        "tables": rows,
        "calendar": calendar,
        "official_scope": get_official_history_scope(market=market),
        "source_facts": source_matrix["source_facts"],
        "source_fact_summary": source_matrix["source_fact_summary"],
    }
