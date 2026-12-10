"""Read-only input audit for the V2 dual-axis historical theme score."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_history.stock_daily import ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES
from app.data_history.financial_coverage import _required_fields_for_stock
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, get_domain_history_metadata, load_domain_chain
from app.evidence.facts import get_fact_coverage_summary
from app.signals.historical_replay_readiness import _load_universe_scope
from app.shared.graph.standards import (
    MAPPING_SCOPE_A_SHARE,
    MAPPING_SCOPE_VALUES,
    has_reference_evidence,
    resolve_mapping_scope,
)


HISTORICAL_THEME_V2_READINESS_VERSION = "historical_theme_score_v2_readiness_v1"
LOOKBACK_SESSIONS = 20
PRIMARY_STOCK_DAILY_SOURCE = "v2/stock_daily_v2"
INDUSTRIAL_REQUIRED_FIELDS = (
    "supply_gap_pct",
    "expansion_cycle_months",
    "domestic_substitution_rate",
)
DEFAULTED_INDUSTRIAL_FIELDS = {
    "supplier_concentration": "neutral_default",
    "sanctions_risk": "neutral_default",
}
FINANCIAL_REQUIRED_FIELDS = (
    "roe",
    "grossprofit_margin",
    "revenue_yoy",
    "netprofit_yoy",
    "debt_to_assets",
)


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _layer(
    *,
    key: str,
    label: str,
    status: str,
    required: bool,
    expected: int,
    covered: int,
    missing: list[str] | None = None,
    **detail: Any,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": status,
        "required_for_strict": required,
        "expected_count": expected,
        "covered_count": covered,
        "missing_count": max(0, expected - covered),
        "coverage_pct": round(covered / expected * 100, 2) if expected else None,
        "missing_items": list(missing or [])[:200],
        **detail,
    }


def _status(expected: int, covered: int) -> str:
    if expected <= 0:
        return "blocked"
    if covered >= expected:
        return "passed"
    if covered > 0:
        return "partial"
    return "blocked"


def _target_history_dates(trade_date: str, lookback_sessions: int) -> list[str]:
    target = date.fromisoformat(trade_date)
    calendar_start = (target - timedelta(days=max(90, lookback_sessions * 4))).isoformat()
    dates = [str(value)[:10] for value in get_open_trade_dates(calendar_start, trade_date, market="CN_A_SHARE")]
    return dates[-lookback_sessions:]


def _query_stock_daily_pairs(stock_codes: list[str], history_dates: list[str]) -> set[tuple[str, str]]:
    if not stock_codes or not history_dates:
        return set()
    code_placeholders = ",".join("?" for _ in stock_codes)
    date_placeholders = ",".join("?" for _ in history_dates)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT DISTINCT trade_date, stock_code
            FROM stock_daily_v2
            WHERE source_id IN ({','.join('?' for _ in ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES)})
              AND quality_status IN ('passed', 'verified', 'ready')
              AND stock_code IN ({code_placeholders})
              AND trade_date IN ({date_placeholders})
            """,
            [*ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES, *stock_codes, *history_dates],
        ).fetchall()
    finally:
        conn.close()
    return {(str(row["trade_date"])[:10], str(row["stock_code"])) for row in rows}


def _query_executable_codes(stock_codes: list[str], universe_snapshot_id: str) -> set[str]:
    if not stock_codes:
        return set()
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT DISTINCT stock_code
            FROM market_universe_member_v2
            WHERE snapshot_id=?
              AND is_included=1
              AND is_tradable=1
              AND stock_code IN ({placeholders})
            """,
            [universe_snapshot_id, *stock_codes],
        ).fetchall()
    finally:
        conn.close()
    return {str(row["stock_code"]) for row in rows}


def _query_financial_codes(stock_codes: list[str], trade_date: str) -> tuple[set[str], list[str]]:
    if not stock_codes:
        return set(), []
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        try:
            basic_rows = conn.execute(
                f"""
                SELECT stock_code, stock_name, industry
                FROM stock_basic_v2
                WHERE stock_code IN ({placeholders})
                """,
                stock_codes,
            ).fetchall()
            rows = conn.execute(
                f"""
                SELECT stock_code, report_period, announce_date, roe, grossprofit_margin,
                       revenue_yoy, netprofit_yoy, debt_to_assets, quality_status
                FROM stock_financial_v2
                WHERE stock_code IN ({placeholders})
                  AND quality_status IN ('passed', 'verified', 'ready')
                ORDER BY stock_code, report_period DESC
                """,
                stock_codes,
            ).fetchall()
        except Exception as exc:
            if "no such table" in str(exc).lower():
                return set(), list(stock_codes)
            raise
    finally:
        conn.close()

    stock_rules = {
        str(row["stock_code"]): set(_required_fields_for_stock(dict(row)))
        for row in basic_rows
    }
    covered: set[str] = set()
    for row in rows:
        code = str(row["stock_code"] or "").strip()
        announcement = str(row["announce_date"] or "").replace("-", "")[:8]
        if not code or len(announcement) != 8 or announcement > trade_date.replace("-", ""):
            continue
        required_fields = stock_rules.get(code, set(FINANCIAL_REQUIRED_FIELDS))
        if all(row[field] is not None for field in required_fields):
            covered.add(code)
    return covered, sorted(set(stock_codes) - covered)




def _fact_gap_summary(fact_coverage: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    missing_items: list[str] = []
    missing_by_layer: dict[str, list[str]] = {}
    partial_by_layer: dict[str, list[str]] = {}
    for layer in fact_coverage.get("layers") or []:
        if layer.get("status") == "passed":
            continue
        key = str(layer.get("key") or "unknown")
        missing_codes = [str(code) for code in (layer.get("missing_stock_codes") or []) if str(code).strip()]
        partial_codes = [str(code) for code in (layer.get("partial_stock_codes") or []) if str(code).strip()]
        missing_by_layer[key] = missing_codes[:200]
        partial_by_layer[key] = partial_codes[:200]
        missing_items.append(
            f"{key}: 缺失 {','.join(missing_codes[:12]) or '-'}；字段不完整 {','.join(partial_codes[:12]) or '-'}"
        )
    return missing_items, {
        "incomplete_layers": list(fact_coverage.get("incomplete_layers") or []),
        "missing_stock_codes_by_layer": missing_by_layer,
        "partial_stock_codes_by_layer": partial_by_layer,
        "truncated": bool(fact_coverage.get("truncated")),
    }


def _daily_gap_summary(missing_pairs: list[tuple[str, str]]) -> dict[str, Any]:
    missing_dates = sorted({trade_date for trade_date, _ in missing_pairs})
    missing_stock_codes = sorted({stock_code for _, stock_code in missing_pairs})
    return {
        "missing_pair_count": len(missing_pairs),
        "missing_date_count": len(missing_dates),
        "missing_dates": missing_dates[:120],
        "missing_stock_codes": missing_stock_codes[:5000],
    }


def inspect_historical_theme_v2_readiness(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = LOOKBACK_SESSIONS,
) -> dict[str, Any]:
    """Audit one target date before any V2 historical score write."""
    target = _parse_date(trade_date, "trade_date")
    domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not domain:
        raise ValueError("domain_id is required")
    if not scope_id:
        raise ValueError("universe_snapshot_id is required")
    if lookback_sessions < 1 or lookback_sessions > 120:
        raise ValueError("lookback_sessions must be between 1 and 120")

    init_db()
    history = get_domain_history_metadata(domain)
    history_reasons = list(history.get("blocking_reasons") or [])
    effective_from = history.get("effective_from")
    if effective_from and target < str(effective_from):
        history_reasons.append("domain_config_not_effective_on_target")
    config_layer = _layer(
        key="domain_chain_history",
        label="产业链配置历史边界",
        status="passed" if not history_reasons else "blocked",
        required=True,
        expected=1,
        covered=1 if not history_reasons else 0,
        missing=[] if not history_reasons else [target],
        blocking_reasons=list(dict.fromkeys(history_reasons)),
        effective_from=effective_from,
        config_version=history.get("config_version"),
        chain_version=history.get("chain_version"),
        source_policy="使用领域配置声明的有效日期和版本；未声明历史边界不得回填。",
    )

    universe = _load_universe_scope(scope_id)
    universe_layer = _layer(
        key="market_universe",
        label="市场宇宙作用域",
        status="passed" if universe.get("strict_ready") else "blocked",
        required=True,
        expected=1,
        covered=1 if universe.get("strict_ready") else 0,
        missing=[] if universe.get("strict_ready") else [str(universe.get("reason") or "universe_not_strict")],
        reason=universe.get("reason"),
        snapshot=universe.get("snapshot"),
    )

    chain = load_domain_chain(domain)
    nodes = flatten_chain_nodes(chain)
    detail_nodes = [node for node in nodes if int(node.get("layer") or 0) >= 2]
    invalid_scope_nodes = [
        str(node.get("node_id") or "<unknown>")
        for node in detail_nodes
        if resolve_mapping_scope(node) not in MAPPING_SCOPE_VALUES
    ]
    reference_only_nodes = [
        node
        for node in detail_nodes
        if resolve_mapping_scope(node) in MAPPING_SCOPE_VALUES
        and resolve_mapping_scope(node) != MAPPING_SCOPE_A_SHARE
    ]
    missing_reference_evidence = [
        str(node.get("node_id") or "<unknown>")
        for node in reference_only_nodes
        if not has_reference_evidence(
            node.get("raw_node") if isinstance(node.get("raw_node"), dict) else node,
            resolve_mapping_scope(node),
        )
    ]
    reference_nodes_with_a_share_fields = [
        str(node.get("node_id") or "<unknown>")
        for node in reference_only_nodes
        if (
            (node.get("a_share_tickers") or [])
            or ((node.get("raw_node") or {}).get("stocks") or {}).get("a_share")
        )
    ]
    mapping_required_nodes = [
        node for node in detail_nodes if resolve_mapping_scope(node) == MAPPING_SCOPE_A_SHARE
    ]
    mapped_nodes = [node for node in mapping_required_nodes if node.get("a_share_tickers")]
    stock_codes = sorted({str(code).strip() for node in mapped_nodes for code in node.get("a_share_tickers") or [] if str(code).strip()})
    scope_counts = {scope: 0 for scope in MAPPING_SCOPE_VALUES}
    for node in detail_nodes:
        scope = resolve_mapping_scope(node)
        if scope in scope_counts:
            scope_counts[scope] += 1
    mapping_status = _status(len(mapping_required_nodes), len(mapped_nodes))
    if invalid_scope_nodes or missing_reference_evidence or reference_nodes_with_a_share_fields:
        mapping_status = "blocked"
    mapping_layer = _layer(
        key="chain_a_share_mapping",
        label="产业链 A 股映射",
        status=mapping_status,
        required=True,
        expected=len(mapping_required_nodes),
        covered=len(mapped_nodes),
        missing=[
            *[
                str(node.get("node_id") or "")
                for node in mapping_required_nodes
                if not node.get("a_share_tickers")
            ],
            *invalid_scope_nodes,
            *missing_reference_evidence,
            *reference_nodes_with_a_share_fields,
        ],
        theme_count=len(mapping_required_nodes),
        mapped_theme_count=len(mapped_nodes),
        stock_count=len(stock_codes),
        mapping_scope_counts=scope_counts,
        mapping_required_detail_node_count=len(mapping_required_nodes),
        reference_only_detail_node_count=len(reference_only_nodes),
        reference_only_nodes=[str(node.get("node_id") or "") for node in reference_only_nodes],
        invalid_scope_nodes=invalid_scope_nodes,
        missing_reference_evidence=missing_reference_evidence,
        reference_nodes_with_a_share_fields=reference_nodes_with_a_share_fields,
        chain_version=history.get("chain_version"),
    )

    missing_industrial: list[str] = []
    defaulted_industrial: list[str] = []
    for node in detail_nodes:
        supply_data = node.get("supply_data") or {}
        mapping_scope = resolve_mapping_scope(node)
        evidence_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else node
        reference_node = (
            mapping_scope != MAPPING_SCOPE_A_SHARE
            and has_reference_evidence(evidence_node, mapping_scope)
        )
        missing = [] if reference_node else [
            field for field in INDUSTRIAL_REQUIRED_FIELDS if supply_data.get(field) in (None, "")
        ]
        if missing:
            missing_industrial.append(f"{node.get('node_id')}: {','.join(missing)}")
        for field, default_value in DEFAULTED_INDUSTRIAL_FIELDS.items():
            if supply_data.get(field) in (None, ""):
                defaulted_industrial.append(f"{node.get('node_id')}: {field}={default_value}")
    industrial_layer = _layer(
        key="industrial_logic_inputs",
        label="产业链逻辑分输入",
        status=_status(len(detail_nodes), len(detail_nodes) - len(missing_industrial)),
        required=True,
        expected=len(detail_nodes),
        covered=len(detail_nodes) - len(missing_industrial),
        missing=missing_industrial,
        required_fields=list(INDUSTRIAL_REQUIRED_FIELDS) + ["key_suppliers", "mapping_scope"],
        defaulted_items=defaulted_industrial,
        default_rules=DEFAULTED_INDUSTRIAL_FIELDS,
    )

    executable_codes = _query_executable_codes(stock_codes, scope_id)
    excluded_codes = sorted(set(stock_codes) - executable_codes)
    fact_coverage = get_fact_coverage_summary(
        trade_date=target,
        stock_codes=sorted(executable_codes),
        max_codes=max(500, len(executable_codes)),
    )
    fact_missing_items, fact_gap_summary = _fact_gap_summary(fact_coverage)
    fact_layer = _layer(
        key="stock_fact_rule_v2_inputs",
        label="个股事实评分输入",
        status=_status(len(executable_codes), int(fact_coverage.get("complete_stock_count") or 0)),
        required=True,
        expected=len(executable_codes),
        covered=int(fact_coverage.get("complete_stock_count") or 0),
        missing=fact_missing_items,
        trade_date=target,
        stock_count=len(executable_codes),
        mapped_stock_count=len(stock_codes),
        excluded_stock_codes=excluded_codes,
        coverage=fact_coverage,
        gap_summary=fact_gap_summary,
        score_version="stock_fact_rule_v2",
    )

    financial_codes, missing_financial = _query_financial_codes(sorted(executable_codes), target)
    financial_layer = _layer(
        key="stock_financial_history",
        label="历史财务披露输入",
        status=_status(len(executable_codes), len(financial_codes)),
        required=True,
        expected=len(executable_codes),
        covered=len(financial_codes),
        missing=missing_financial,
        trade_date=target,
        required_fields=list(FINANCIAL_REQUIRED_FIELDS),
        gap_summary={"missing_stock_codes": missing_financial[:5000]},
        source_policy="只接受公告日期不晚于目标日且字段完整的财务事实。",
    )

    history_dates = _target_history_dates(target, lookback_sessions)
    expected_pairs = {(history_date, code) for history_date in history_dates for code in executable_codes}
    observed_pairs = _query_stock_daily_pairs(sorted(executable_codes), history_dates)
    missing_pairs = sorted(expected_pairs - observed_pairs)
    daily_layer = _layer(
        key="stock_daily_lookback",
        label="个股日线回看窗口",
        status=_status(len(expected_pairs), len(expected_pairs & observed_pairs)),
        required=True,
        expected=len(expected_pairs),
        covered=len(expected_pairs & observed_pairs),
        missing=[f"{trade_date}:{code}" for trade_date, code in missing_pairs],
        source_id=PRIMARY_STOCK_DAILY_SOURCE,
        lookback_dates=history_dates,
        stock_count=len(executable_codes),
        excluded_stock_codes=excluded_codes,
        gap_summary=_daily_gap_summary(missing_pairs),
    )

    layers = [config_layer, universe_layer, mapping_layer, industrial_layer, fact_layer, financial_layer, daily_layer]
    blocking_reasons = []
    for item in layers:
        if item["required_for_strict"] and item["status"] != "passed":
            blocking_reasons.append(item["key"] + "_incomplete")
            blocking_reasons.extend(item.get("blocking_reasons") or [])
    blocking_reasons = list(dict.fromkeys(blocking_reasons))
    status = "strict_ready" if not blocking_reasons else "blocked" if all(item["status"] == "blocked" for item in layers if item["required_for_strict"]) else "partial"
    return {
        "readiness_version": HISTORICAL_THEME_V2_READINESS_VERSION,
        "score_versions": {
            "industrial_logic": "theme_industrial_logic_v1",
            "market_confirmation": "theme_market_confirmation_v2",
            "mainline": "theme_mainline_dynamic_v3",
            "stock_fact": "stock_fact_rule_v2",
        },
        "trade_date": target,
        "domain_id": domain,
        "universe_snapshot_id": scope_id,
        "status": status,
        "strict_ready": not blocking_reasons,
        "blocking_reasons": blocking_reasons,
        "layers": layers,
        "writes_performed": False,
        "future_data_used": False,
        "rules": {
            "lookback_sessions": lookback_sessions,
            "source_policy": "只读目标日及目标日前已落库事实，不调用当前题材详情、当前新闻或当前行情。",
            "catalyst_is_non_blocking": True,
            "industrial_logic_is_required": True,
            "financial_as_of_policy": "announce_date <= trade_date",
            "excluded_member_policy": "不在目标宇宙中可执行的映射股票不进入事实覆盖分母，但保留在排除列表。",
            "mapping_scope_policy": {
                "a_share": "计入 A 股映射覆盖率，并要求成对的公司名与六位代码。",
                "overseas_reference": "不计入 A 股映射覆盖率，但必须有 international_mapping 或 stocks.overseas 等证据。",
                "non_a_share_reference": "不计入 A 股映射覆盖率，但必须有 stocks.non_a_share 或 key_suppliers 等证据。",
            },
        },
    }


__all__ = [
    "HISTORICAL_THEME_V2_READINESS_VERSION",
    "inspect_historical_theme_v2_readiness",
]
