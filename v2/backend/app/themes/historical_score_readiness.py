"""Read-only input coverage audit for historical theme score backfill."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_history.stock_daily import ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES
from app.scoring.snapshots import current_research_rows
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, get_domain_history_metadata, load_domain_chain
from app.signals.historical_replay_readiness import _load_universe_scope


HISTORICAL_THEME_SCORE_READINESS_VERSION = "historical_theme_score_readiness_v1"
PRIMARY_STOCK_DAILY_SOURCE = "v2/stock_daily_v2"
LOOKBACK_SESSIONS = 20
BOTTLENECK_FIELDS = (
    "supply_gap_pct",
    "expansion_cycle_months",
    "price_change_6m",
    "domestic_substitution_rate",
    "supplier_concentration",
    "sanctions_risk",
)

# The chain scoring rule already treats an omitted boolean risk flag as False.
# Keep that behavior explicit in the audit instead of blocking every legacy
# leaf that predates the field. This is a declared assumption, not an external
# historical fact.
BOTTLENECK_DEFAULTS = {
    "sanctions_risk": False,
}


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


def _query_stock_daily_pairs(stock_codes: list[str], history_dates: list[str], source_id: str) -> set[tuple[str, str]]:
    if not stock_codes or not history_dates:
        return set()
    accepted_sources = (
        ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES
        if source_id == PRIMARY_STOCK_DAILY_SOURCE
        else (source_id,)
    )
    code_placeholders = ",".join("?" for _ in stock_codes)
    date_placeholders = ",".join("?" for _ in history_dates)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT DISTINCT trade_date, stock_code
            FROM stock_daily_v2
            WHERE source_id IN ({','.join('?' for _ in accepted_sources)})
              AND quality_status IN ('passed', 'verified', 'ready')
              AND stock_code IN ({code_placeholders})
              AND trade_date IN ({date_placeholders})
            """,
            [*accepted_sources, *stock_codes, *history_dates],
        ).fetchall()
    finally:
        conn.close()
    return {(str(row["trade_date"])[:10], str(row["stock_code"])) for row in rows}


def _query_stock_score_codes(stock_codes: list[str], trade_date: str, universe_snapshot_id: str, domain_id: str) -> set[str]:
    if not stock_codes:
        return set()
    placeholders = ",".join("?" for _ in stock_codes)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT *
            FROM stock_score_snapshot_v2
            WHERE snapshot_date=? AND universe_snapshot_id=?
              AND scope_status IN ('resolved', 'verified', 'ready')
              AND stock_code IN ({placeholders})
            """,
            [trade_date, universe_snapshot_id, *stock_codes],
        ).fetchall()
    finally:
        conn.close()
    from app.object_graph.service import domain_context
    nodes, _ = domain_context(domain_id)
    accepted = {(row["stock_code"], row["chain_node_id"]) for row in
                current_research_rows([dict(row) for row in rows], domain_id, f"{trade_date}T23:59:59+08:00")}
    return {code for code in stock_codes if all((code, node["node_id"]) in accepted for node in nodes if int(node.get("layer") or 0) >= 2 and not node.get("children")
            if code in {str(value).split(".")[0] for value in node.get("a_share_tickers") or []})}


def _query_executable_codes(stock_codes: list[str], universe_snapshot_id: str) -> set[str]:
    """Return mapped codes that are executable in the target universe slice."""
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




def inspect_historical_theme_score_readiness(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str | None,
    lookback_sessions: int = LOOKBACK_SESSIONS,
    stock_daily_source_id: str = PRIMARY_STOCK_DAILY_SOURCE,
) -> dict[str, Any]:
    """Check whether one historical theme-score input slice is computable."""
    target = _parse_date(trade_date, "trade_date")
    domain = str(domain_id or "").strip()
    if not domain:
        raise ValueError("domain_id is required")
    if not universe_snapshot_id:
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
        key="domain_config_history",
        label="领域配置历史边界",
        status="passed" if not history_reasons else "blocked",
        required=True,
        expected=1,
        covered=1 if not history_reasons else 0,
        missing=[] if not history_reasons else [target],
        blocking_reasons=list(dict.fromkeys(history_reasons)),
        effective_from=effective_from,
        config_version=history.get("config_version"),
        chain_version=history.get("chain_version"),
        policy_version=history.get("policy_version"),
    )

    universe = _load_universe_scope(universe_snapshot_id)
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
    # Only mapped leaf/action nodes become historical themes. Intermediate
    # grouping nodes are navigation structure and do not need score inputs.
    detail_nodes = [
        node
        for node in nodes
        if int(node.get("layer") or 0) >= 2 and node.get("a_share_tickers")
    ]
    stock_codes = sorted({str(code).strip() for node in detail_nodes for code in node.get("a_share_tickers") or [] if str(code).strip()})
    mapping_nodes = [node for node in detail_nodes if node.get("a_share_tickers")]
    mapping_layer = _layer(
        key="chain_a_share_mapping",
        label="产业链 A 股映射",
        status="passed" if mapping_nodes and stock_codes else "blocked",
        required=True,
        expected=len(detail_nodes),
        covered=len(mapping_nodes),
        missing=[str(node.get("node_id") or "") for node in detail_nodes if not node.get("a_share_tickers")],
        theme_count=len(detail_nodes),
        stock_count=len(stock_codes),
    )
    executable_stock_codes = _query_executable_codes(stock_codes, universe_snapshot_id)
    excluded_stock_codes = sorted(set(stock_codes) - executable_stock_codes)

    missing_bottleneck = []
    defaulted_bottleneck = []
    for node in detail_nodes:
        supply_data = node.get("supply_data") or {}
        missing = []
        defaulted = []
        for field in BOTTLENECK_FIELDS:
            if field in supply_data and supply_data.get(field) is not None:
                continue
            if field in BOTTLENECK_DEFAULTS:
                defaulted.append(f"{field}={BOTTLENECK_DEFAULTS[field]}")
            else:
                missing.append(field)
        if missing:
            missing_bottleneck.append(f"{node.get('node_id')}: {','.join(missing)}")
        if defaulted:
            defaulted_bottleneck.append(f"{node.get('node_id')}: {','.join(defaulted)}")
    bottleneck_layer = _layer(
        key="theme_bottleneck_inputs",
        label="题材瓶颈输入",
        status=_status(len(detail_nodes), len(detail_nodes) - len(missing_bottleneck)),
        required=True,
        expected=len(detail_nodes),
        covered=len(detail_nodes) - len(missing_bottleneck),
        missing=missing_bottleneck,
        required_fields=list(BOTTLENECK_FIELDS),
        defaulted_items=defaulted_bottleneck,
        default_rules={key: value for key, value in BOTTLENECK_DEFAULTS.items()},
    )

    history_dates = _target_history_dates(target, lookback_sessions)
    expected_pairs = {
        (history_date, stock_code)
        for history_date in history_dates
        for stock_code in executable_stock_codes
    }
    observed_pairs = _query_stock_daily_pairs(executable_stock_codes, history_dates, stock_daily_source_id)
    missing_pairs = sorted(expected_pairs - observed_pairs)
    daily_layer = _layer(
        key="stock_daily_lookback",
        label="个股日线回看窗口",
        status=_status(len(expected_pairs), len(expected_pairs & observed_pairs)),
        required=True,
        expected=len(expected_pairs),
        covered=len(expected_pairs & observed_pairs),
        missing=[f"{trade_date}:{stock_code}" for trade_date, stock_code in missing_pairs],
        source_id=stock_daily_source_id,
        lookback_dates=history_dates,
        stock_count=len(executable_stock_codes),
        mapped_stock_count=len(stock_codes),
        excluded_stock_codes=excluded_stock_codes,
    )

    observed_score_codes = _query_stock_score_codes(executable_stock_codes, target, universe_snapshot_id, domain_id)
    missing_score_codes = sorted(set(executable_stock_codes) - observed_score_codes)
    score_layer = _layer(
        key="stock_score_snapshot",
        label="目标日个股 Alpha 快照",
        status=_status(len(executable_stock_codes), len(observed_score_codes)),
        required=True,
        expected=len(executable_stock_codes),
        covered=len(observed_score_codes),
        missing=missing_score_codes,
        snapshot_date=target,
        universe_snapshot_id=universe_snapshot_id,
        mapped_stock_count=len(stock_codes),
        excluded_stock_codes=excluded_stock_codes,
    )

    layers = [config_layer, universe_layer, mapping_layer, bottleneck_layer, daily_layer, score_layer]
    blocking_reasons = []
    for item in layers:
        if item["required_for_strict"] and item["status"] != "passed":
            blocking_reasons.append(item["key"] + "_incomplete")
            blocking_reasons.extend(item.get("blocking_reasons") or [])
    blocking_reasons = list(dict.fromkeys(blocking_reasons))
    status = "strict_ready" if not blocking_reasons else ("blocked" if all(item["status"] == "blocked" for item in layers if item["required_for_strict"]) else "partial")
    return {
        "readiness_version": HISTORICAL_THEME_SCORE_READINESS_VERSION,
        "trade_date": target,
        "domain_id": domain,
        "universe_snapshot_id": universe_snapshot_id,
        "status": status,
        "strict_ready": not blocking_reasons,
        "blocking_reasons": blocking_reasons,
        "layers": layers,
        "writes_performed": False,
        "future_data_used": False,
        "rules": {
            "lookback_sessions": lookback_sessions,
            "historical_score_mode": "reuse_target_date_stock_score_snapshot_and_historical_daily_facts",
            "catalyst_is_non_blocking": True,
            "explicit_defaults": {
                "sanctions_risk": {
                    "value": False,
                    "rule": "产业链配置未声明制裁风险时按无已知制裁风险处理；该值不是外部历史事实。",
                }
            },
            "source_policy": "只读目标日前已落库事实，不调用当前题材详情、当前新闻或当前行情。",
            "execution_scope_policy": "停牌或不可交易成员保留在产业链映射中，但不进入目标日个股评分和日线覆盖分母。",
        },
    }


__all__ = [
    "HISTORICAL_THEME_SCORE_READINESS_VERSION",
    "inspect_historical_theme_score_readiness",
]
