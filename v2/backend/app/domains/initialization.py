from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from math import ceil
from typing import Any

from app.catalysts.repository import get_catalyst_event_quality
from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.data_history.financial_coverage import FINANCIAL_CORE_FIELDS
from app.db.connection import get_conn, get_project_root
from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config
from app.object_graph.service import get_domain_binding_status


INITIALIZATION_STEP_ORDER = (
    "config",
    "graph",
    "matching_network",
    "theme_hot",
    "stock_daily",
    "financial_data",
    "stock_five_dim",
    "bottleneck_runtime",
    "catalyst_events",
)

REQUIRED_INITIALIZATION_STEP_ORDER = tuple(
    key for key in INITIALIZATION_STEP_ORDER if key != "graph"
)

STEP_LABELS = {
    "config": "领域配置",
    "graph": "产业链图谱",
    "matching_network": "新闻匹配网络",
    "theme_hot": "题材热度历史",
    "stock_daily": "个股日行情",
    "financial_data": "个股财务数据",
    "stock_five_dim": "个股评分与 Alpha",
    "bottleneck_runtime": "产业链瓶颈评分",
    "catalyst_events": "结构化催化事件",
}


def _coverage_detail(label: str, covered: int, expected: int, *, rows: int | None = None) -> str:
    coverage = 100.0 if expected == 0 else covered / expected * 100
    suffix = f"，{rows} 行" if rows is not None else ""
    return f"{label}覆盖 {covered}/{expected}（{coverage:.1f}%）{suffix}"


def _count_distinct_stock_codes(table: str, stock_codes: list[str]) -> int:
    if not stock_codes:
        return 0
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone():
            return 0
        row = conn.execute(
            f"SELECT COUNT(DISTINCT stock_code) AS count FROM {table} WHERE stock_code IN ({placeholders})",
            stock_codes,
        ).fetchone()
    finally:
        conn.close()
    return int(row["count"] if row else 0)


def _count_domain_rows(table: str, domain_id: str) -> int:
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone():
            return 0
        row = conn.execute(
            f"SELECT COUNT(*) AS count FROM {table} WHERE domain_id=?",
            (domain_id,),
        ).fetchone()
    finally:
        conn.close()
    return int(row["count"] if row else 0)


def _domain_daily_quality(stock_codes: list[str]) -> dict[str, Any]:
    """Measure stock-day coverage instead of only counting covered symbols.

    The reference date set is the dates observed by at least 80% of the
    domain's symbols. This keeps a single unavailable symbol from defining the
    calendar while still exposing symbol-level holes inside the shared range.
    """

    if not stock_codes:
        return {
            "expected_dates": 0,
            "expected_pairs": 0,
            "observed_pairs": 0,
            "missing_pairs": 0,
            "coverage_pct": 100.0,
            "missing_dates": [],
            "missing_stock_codes": [],
        }
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        rows = (
            conn.execute(
                "SELECT stock_code, trade_date FROM stock_daily_v2 "
                f"WHERE stock_code IN ({placeholders}) AND close IS NOT NULL",
                stock_codes,
            ).fetchall()
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_daily_v2'"
            ).fetchone()
            else []
        )
    finally:
        conn.close()

    pair_set = {(str(row["stock_code"]), str(row["trade_date"])) for row in rows}
    date_counts: dict[str, int] = defaultdict(int)
    for _stock_code, trade_date in pair_set:
        date_counts[trade_date] += 1
    minimum_reference_count = max(1, ceil(len(stock_codes) * 0.8))
    reference_dates = sorted(
        trade_date
        for trade_date, count in date_counts.items()
        if count >= minimum_reference_count
    )
    if not reference_dates:
        return {
            "expected_dates": 0,
            "expected_pairs": 0,
            "observed_pairs": 0,
            "missing_pairs": 0,
            "coverage_pct": 0.0,
            "missing_dates": [],
            "missing_stock_codes": list(stock_codes),
        }

    reference_set = set(reference_dates)
    observed_pairs = sum(1 for code, trade_date in pair_set if trade_date in reference_set)
    missing_pairs = [
        (code, trade_date)
        for code in stock_codes
        for trade_date in reference_dates
        if (code, trade_date) not in pair_set
    ]
    expected_pairs = len(stock_codes) * len(reference_dates)
    return {
        "expected_dates": len(reference_dates),
        "expected_pairs": expected_pairs,
        "observed_pairs": observed_pairs,
        "missing_pairs": len(missing_pairs),
        "coverage_pct": round(observed_pairs / expected_pairs * 100, 2) if expected_pairs else 100.0,
        "missing_dates": sorted({trade_date for _code, trade_date in missing_pairs}),
        "missing_stock_codes": sorted({code for code, _trade_date in missing_pairs}),
        "missing_pair_sample": [
            {"stock_code": code, "trade_date": trade_date}
            for code, trade_date in missing_pairs[:10]
        ],
    }


def _domain_financial_quality(stock_codes: list[str]) -> dict[str, Any]:
    """Measure required financial fields for due reporting periods."""

    if not stock_codes:
        return {
            "expected_cells": 0,
            "usable_cells": 0,
            "incomplete_cells": 0,
            "field_coverage_pct": 100.0,
            "missing_field_counts": {},
        }
    today = date.today().isoformat()
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='financial_period_calendar_v2'"
        ).fetchone() or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_financial_v2'"
        ).fetchone():
            return {
                "expected_cells": 0,
                "usable_cells": 0,
                "incomplete_cells": 0,
                "field_coverage_pct": 100.0,
                "missing_field_counts": {},
            }
        periods = [
            str(row["report_period"])
            for row in conn.execute(
                "SELECT report_period FROM financial_period_calendar_v2 "
                "WHERE is_required=1 AND expected_due_date<=? ORDER BY report_period",
                (today,),
            ).fetchall()
        ]
        if not periods:
            return {
                "expected_cells": 0,
                "usable_cells": 0,
                "incomplete_cells": 0,
                "field_coverage_pct": 100.0,
                "missing_field_counts": {},
            }
        period_placeholders = ",".join("?" for _ in periods)
        rows = conn.execute(
            "SELECT stock_code, report_period, "
            + ", ".join(F"{field}" for field in FINANCIAL_CORE_FIELDS)
            + " FROM stock_financial_v2 "
            f"WHERE stock_code IN ({placeholders}) AND report_period IN ({period_placeholders})",
            [*stock_codes, *periods],
        ).fetchall()
    finally:
        conn.close()

    by_cell: dict[tuple[str, str], dict[str, bool]] = {}
    for row in rows:
        key = (str(row["stock_code"]), str(row["report_period"]))
        flags = by_cell.setdefault(key, {field: False for field in FINANCIAL_CORE_FIELDS})
        for field in FINANCIAL_CORE_FIELDS:
            flags[field] = flags[field] or row[field] is not None
    confirmed_exception_cells = {
        (
            str(item.get("stock_code") or "").strip(),
            str(item.get("report_period") or "").strip(),
            str(item.get("field") or "").strip(),
        )
        for item in list_confirmed_financial_exemption_cells()
        if item.get("stock_code") and item.get("report_period") and item.get("field")
    }
    expected_cells = 0
    usable_cells = 0
    missing_field_counts: dict[str, int] = defaultdict(int)
    exception_field_count = 0
    exception_cell_keys: set[tuple[str, str]] = set()
    for code in stock_codes:
        for report_period in periods:
            flags = by_cell.get((code, report_period), {field: False for field in FINANCIAL_CORE_FIELDS})
            exception_fields = {
                field
                for field in FINANCIAL_CORE_FIELDS
                if (code, report_period, field) in confirmed_exception_cells
            }
            exception_field_count += len(exception_fields)
            if exception_fields:
                exception_cell_keys.add((code, report_period))
            effective_fields = tuple(field for field in FINANCIAL_CORE_FIELDS if field not in exception_fields)
            if not effective_fields:
                continue
            expected_cells += 1
            if all(flags[field] for field in effective_fields):
                usable_cells += 1
            for field in effective_fields:
                if not flags[field]:
                    missing_field_counts[field] += 1
    incomplete_cells = expected_cells - usable_cells
    total_fields = expected_cells * len(FINANCIAL_CORE_FIELDS)
    missing_fields = sum(missing_field_counts.values())
    return {
        "expected_cells": expected_cells,
        "usable_cells": usable_cells,
        "incomplete_cells": incomplete_cells,
        "field_coverage_pct": round((total_fields - missing_fields) / total_fields * 100, 2) if total_fields else 100.0,
        "missing_field_counts": dict(sorted(missing_field_counts.items())),
        "exception_cell_count": len(exception_cell_keys),
        "exception_field_count": exception_field_count,
    }


def _matching_network_status(domain_id: str) -> dict[str, Any]:
    from app.object_graph.workflow import domain_graph_readiness

    return domain_graph_readiness(domain_id)


def get_domain_initialization_status(domain_id: str) -> dict[str, Any]:
    normalized_domain_id = str(domain_id or "").strip()
    if not normalized_domain_id:
        raise ValueError("domain_id is required")

    config_error = None
    chain = None
    nodes: list[dict[str, Any]] = []
    try:
        load_domain_config(normalized_domain_id)
        chain = load_domain_chain(normalized_domain_id)
        nodes = flatten_chain_nodes(chain)
    except (FileNotFoundError, ValueError, TypeError) as exc:
        config_error = str(exc)

    a_share_codes = sorted(
        {
            str(code).strip()
            for node in nodes
            for code in (node.get("a_share_tickers") or [])
            if str(code).strip()
        }
    )
    from app.platform_data.query_facade import get_domain_qdc_market_coverage

    qdc_cov = get_domain_qdc_market_coverage(a_share_codes)
    use_qdc_market = qdc_cov is not None

    if use_qdc_market:
        daily_covered = int(qdc_cov["daily_covered"])
        financial_covered = int(qdc_cov["financial_covered"])
        daily_quality = {
            "expected_dates": 1 if daily_covered else 0,
            "expected_pairs": len(a_share_codes),
            "observed_pairs": daily_covered,
            "missing_pairs": len(qdc_cov["daily_missing_codes"]),
            "coverage_pct": float(qdc_cov["daily_coverage_pct"]),
            "missing_dates": [],
            "missing_stock_codes": list(qdc_cov["daily_missing_codes"]),
            "missing_pair_sample": [],
        }
        financial_quality = {
            "expected_cells": len(a_share_codes),
            "usable_cells": financial_covered,
            "incomplete_cells": len(qdc_cov["financial_missing_codes"]),
            "field_coverage_pct": float(qdc_cov["financial_coverage_pct"]),
            "missing_field_counts": {},
            "exception_cell_count": 0,
            "exception_field_count": 0,
        }
        stock_score_covered = min(daily_covered, financial_covered)
    else:
        daily_covered = _count_distinct_stock_codes("stock_daily_v2", a_share_codes)
        financial_covered = _count_distinct_stock_codes("stock_financial_v2", a_share_codes)
        stock_score_covered = 0
        if config_error is None:
            from app.scoring.snapshots import current_research_rows
            conn = get_conn()
            try:
                scores = [dict(row) for row in conn.execute(
                    "SELECT * FROM stock_score_snapshot_v2 WHERE domain_id=?", (normalized_domain_id,))]
            finally:
                conn.close()
            current = current_research_rows(scores, normalized_domain_id, datetime.now(timezone.utc).isoformat())
            stock_score_covered = len({row["stock_code"] for row in current})
        daily_quality = _domain_daily_quality(a_share_codes)
        financial_quality = _domain_financial_quality(a_share_codes)

    graph_dir = get_project_root() / "config" / "graphs" / normalized_domain_id
    legacy_graph_ready = (graph_dir / "global_graph.json").exists() and (graph_dir / "subchains.json").exists()
    theme_rows = _count_domain_rows("theme_score_snapshot_v2", normalized_domain_id)
    chain_rows = _count_domain_rows("chain_opportunity_snapshot_v2", normalized_domain_id)
    catalyst_quality = get_catalyst_event_quality(domain_id=normalized_domain_id)
    catalyst_rows = int(catalyst_quality.get("row_count") or 0)

    config_ready = config_error is None
    object_identity = get_domain_binding_status(normalized_domain_id) if config_ready else None
    matching_network = _matching_network_status(normalized_domain_id) if config_ready else {
        "status": "blocked", "network_id": None,
        "error_code": "domain_configuration_invalid", "llm_calls": 0,
    }
    graph_ready = config_ready and (matching_network["status"] == "ready" or legacy_graph_ready)
    no_stock_needed = len(a_share_codes) == 0
    theme_ready = config_ready and theme_rows > 0
    stock_daily_ready = config_ready and (
        no_stock_needed
        or (
            daily_covered == len(a_share_codes)
            and daily_quality["missing_pairs"] == 0
        )
    )
    financial_ready = config_ready and (
        no_stock_needed
        or (
            financial_covered == len(a_share_codes)
            and financial_quality["incomplete_cells"] == 0
        )
    )
    stock_score_ready = config_ready and (no_stock_needed or stock_score_covered == len(a_share_codes))
    bottleneck_ready = config_ready and chain_rows > 0
    catalyst_ready = config_ready and (
        catalyst_rows > 0
        or (use_qdc_market and matching_network["status"] == "ready")
    )

    daily_gap_text = ""
    if daily_quality["missing_pairs"]:
        gap_items = daily_quality["missing_pair_sample"][:3]
        daily_gap_text = "（缺口 " + "、".join(
            f"{item['stock_code']}·{item['trade_date']}" for item in gap_items
        ) + (" 等）" if daily_quality["missing_pairs"] > len(gap_items) else "）")
    financial_gap_text = ""
    if financial_quality["missing_field_counts"]:
        financial_gap_text = "（缺 " + "、".join(
            f"{field}×{count}"
            for field, count in list(financial_quality["missing_field_counts"].items())[:3]
        ) + "）"
    financial_exception_text = ""
    if financial_quality.get("exception_field_count"):
        financial_exception_text = (
            f"，已排除个股边界 {financial_quality['exception_cell_count']} 个报告期"
            f"/{financial_quality['exception_field_count']} 个字段"
        )

    step_state: dict[str, tuple[bool, str]] = {
        "config": (
            config_ready,
            "配置和产业链已加载" if config_ready else (config_error or "领域配置不可加载"),
        ),
        "graph": (
            graph_ready,
            "已纳入全局标准对象与产业链研究图谱"
            if matching_network["status"] == "ready"
            else "全局图谱与子产业链已生成"
            if legacy_graph_ready
            else "待完成标准对象建图与新闻匹配网络发布",
        ),
        "matching_network": (
            matching_network["status"] == "ready",
            "已发布且通过当前配置、画像与绑定校验"
            if matching_network["status"] == "ready"
            else matching_network["error_code"],
        ),
        "theme_hot": (
            theme_ready,
            f"题材评分历史 {theme_rows} 行"
            if theme_ready
            else "尚未初始化题材热度时间序列",
        ),
        "stock_daily": (
            stock_daily_ready,
            (
                _coverage_detail(
                    "QDC 日行情",
                    daily_covered,
                    len(a_share_codes),
                    rows=int(qdc_cov["daily_rows"]),
                )
                if use_qdc_market
                else _coverage_detail(
                    "日行情",
                    daily_covered,
                    len(a_share_codes),
                )
                + (
                    f"，交易日完整度 {daily_quality['coverage_pct']:.2f}%"
                    f"，缺 {daily_quality['missing_pairs']} 个股票-交易日{daily_gap_text}"
                    if a_share_codes and daily_quality["expected_pairs"]
                    else ""
                )
            )
            if daily_covered == len(a_share_codes)
            else f"产业链个股日行情覆盖不足（{daily_covered}/{len(a_share_codes)}）",
        ),
        "financial_data": (
            financial_ready,
            (
                _coverage_detail(
                    "QDC 财务摘要",
                    financial_covered,
                    len(a_share_codes),
                    rows=int(qdc_cov["financial_rows"]),
                )
                if use_qdc_market
                else _coverage_detail(
                    "财务数据",
                    financial_covered,
                    len(a_share_codes),
                )
                + (
                    f"，字段完整度 {financial_quality['field_coverage_pct']:.2f}%"
                    f"，不完整报告期 {financial_quality['incomplete_cells']} 个{financial_gap_text}"
                    f"{financial_exception_text}"
                    if a_share_codes and financial_quality["expected_cells"]
                    else ""
                )
            )
            if financial_covered == len(a_share_codes)
            else f"产业链个股财务数据覆盖不足（{financial_covered}/{len(a_share_codes)}）",
        ),
        "stock_five_dim": (
            stock_score_ready,
            (
                _coverage_detail("QDC 实时五维评估", stock_score_covered, len(a_share_codes))
                if use_qdc_market
                else _coverage_detail(
                    "个股评分",
                    stock_score_covered,
                    len(a_share_codes),
                    rows=stock_score_covered,
                )
            )
            if stock_score_ready
            else "尚未生成个股评分与 Alpha 快照",
        ),
        "bottleneck_runtime": (
            bottleneck_ready,
            f"产业链机会/瓶颈评分 {chain_rows} 行"
            if bottleneck_ready
            else "尚未生成瓶颈评分时间序列",
        ),
        "catalyst_events": (
            catalyst_ready,
            (
                f"已物化 {catalyst_rows} 条结构化事件"
                if catalyst_rows > 0
                else "已接入标准对象图谱新闻传导（替代旧催化事件表）"
            )
            if catalyst_ready
            else (
                "待新闻匹配网络发布就绪后自动启用"
                if use_qdc_market
                else "原始新闻尚未物化为结构化催化事件"
            ),
        ),
    }

    steps = []
    for key in INITIALIZATION_STEP_ORDER:
        completed, detail = step_state[key]
        if completed:
            status = "completed"
        elif key == "stock_daily" and daily_covered == len(a_share_codes) and not completed:
            status = "partial"
        elif key == "financial_data" and financial_covered == len(a_share_codes) and not completed:
            status = "partial"
        else:
            status = "pending"
        steps.append(
            {
                "key": key,
                "label": STEP_LABELS[key],
                "status": status,
                "completed": completed,
                "required": key in REQUIRED_INITIALIZATION_STEP_ORDER,
                "detail": detail,
            }
        )

    required_steps = [step for step in steps if step["required"]]
    completed_count = sum(1 for step in required_steps if step["completed"])
    total_count = len(required_steps)
    if not config_ready:
        status = "blocked"
    elif completed_count == total_count:
        status = "ready"
    else:
        status = "in_progress"

    return {
        "domain_id": normalized_domain_id,
        "status": status,
        "progress_pct": round(completed_count / total_count * 100, 1),
        "completed_count": completed_count,
        "total_count": total_count,
        "steps": steps,
        "stock_codes": a_share_codes,
        "pending_steps": [step["label"] for step in required_steps if not step["completed"]],
        "object_identity": object_identity,
        "matching_network": matching_network,
        "deferred_steps": [step["label"] for step in steps if step["status"] == "deferred"],
        "blocking_reasons": (["domain_configuration_invalid"] if not config_ready else
                             [matching_network["error_code"]] if matching_network["status"] != "ready" else []),
        "readiness": {
            "status": "passed" if status == "ready" else "pending" if config_ready else "blocked",
            "label": "初始化完成" if status == "ready" else "初始化未完成" if config_ready else "配置不可用",
            "message": "所有必需步骤已完成。" if status == "ready" else "仍有必需步骤未完成。" if config_ready else (config_error or "领域配置不可用"),
        },
        "metrics": {
            "theme_hot_score_rows": theme_rows,
            "stock_daily_coverage_pct": round(daily_covered / len(a_share_codes) * 100, 1) if a_share_codes else 100.0,
            "stock_daily_date_coverage_pct": daily_quality["coverage_pct"],
            "stock_daily_missing_pair_count": daily_quality["missing_pairs"],
            "financial_coverage_pct": round(financial_covered / len(a_share_codes) * 100, 1) if a_share_codes else 100.0,
            "financial_field_coverage_pct": financial_quality["field_coverage_pct"],
            "financial_incomplete_cell_count": financial_quality["incomplete_cells"],
            "financial_exception_cell_count": financial_quality.get("exception_cell_count", 0),
            "financial_exception_field_count": financial_quality.get("exception_field_count", 0),
            "stock_score_coverage_pct": round(stock_score_covered / len(a_share_codes) * 100, 1) if a_share_codes else 100.0,
            "bottleneck_ranking_rows": chain_rows,
            "catalyst_event_rows": catalyst_rows,
        },
    }


__all__ = ["get_domain_initialization_status"]
