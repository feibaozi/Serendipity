"""
Backfill stock_five_dim_score history for one configured Serendipity domain.

Examples:
  python scripts/backfill_stock_five_dim.py --domain minor_metals_all --days 30
"""

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.chain.chain_loader import get_chain_loader
from core.domain.domain_loader import load_domain
from core.stock.five_dim_scorer import score_stock
from core.stock.score_quality import build_score_quality, ensure_score_quality_columns
from core.stock.stock_resolver import resolve_a_share_name
from core.domain.followup_tasks import complete_followup_tasks
from db.connection import get_conn, init_db
from utils.logger import logger


@dataclass
class PoolStock:
    stock_code: str
    stock_name: str
    chain_node_id: str
    theme_name: str
    source: str
    node_strength: float


def _safe_float(value, default=0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _resolved_stock_name(stock_code: str, *candidates: str) -> str:
    for candidate in candidates:
        name = str(candidate or "").strip()
        if name and name != stock_code:
            return name
    resolved = resolve_a_share_name(stock_code)
    return resolved or stock_code


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError:
        return None


def _estimate_purity_inputs(stock: PoolStock) -> tuple[float, bool, bool, bool]:
    if stock.source == "stocks.a_share":
        return 70.0, True, True, True
    if stock.source == "key_suppliers":
        return 55.0, True, False, True
    return 40.0, False, False, False


def _build_domain_stock_pool(domain_id: str) -> list[PoolStock]:
    config = load_domain(domain_id)
    chain_loader = get_chain_loader()
    pool: dict[str, PoolStock] = {}

    for chain_ref in config.chains or []:
        chain_id = str(chain_ref).replace("chains/", "").replace(".json", "")
        try:
            nodes = chain_loader.get_flat_node_list(chain_id)
        except Exception as exc:
            logger.warning(f"Cannot load chain {chain_ref} for stock backfill: {exc}")
            continue

        for node in nodes:
            records = chain_loader.get_a_share_records_for_node(chain_id, node.get("id", ""))
            for record in records:
                code = str(record.get("stock_code", "")).strip()
                if not code:
                    continue
                current = pool.get(code)
                node_strength = 0.0
                if record.get("source") == "stocks.a_share":
                    node_strength = 3.0
                elif record.get("source") == "key_suppliers":
                    node_strength = 2.0
                else:
                    node_strength = 1.0

                candidate = PoolStock(
                    stock_code=code,
                    stock_name=str(record.get("stock_name", "")).strip(),
                    chain_node_id=str(node.get("id", "")).strip(),
                    theme_name=str(node.get("name", "")).strip() or config.name,
                    source=str(record.get("source", "")).strip(),
                    node_strength=node_strength,
                )
                if current is None or candidate.node_strength > current.node_strength:
                    pool[code] = candidate
    return list(pool.values())


def _latest_financial_row(conn, stock_code: str, as_of: date | None):
    if as_of is not None:
        row = conn.execute(
            """SELECT * FROM financial_data
               WHERE stock_code=? AND publish_date<=?
               ORDER BY publish_date DESC, report_period DESC
               LIMIT 1""",
            (stock_code, as_of.isoformat()),
        ).fetchone()
        if row is not None:
            return row
    return conn.execute(
        """SELECT * FROM financial_data
           WHERE stock_code=?
           ORDER BY publish_date DESC, report_period DESC
           LIMIT 1""",
        (stock_code,),
    ).fetchone()


def _load_recent_daily_rows(conn, stock_code: str, cutoff: date):
    return conn.execute(
        """SELECT date, stock_name, close, volume, turnover_rate, pct_change
           FROM stock_daily
           WHERE stock_code=? AND date>=?
           ORDER BY date ASC""",
        (stock_code, cutoff.isoformat()),
    ).fetchall()


def _load_volume_trend(conn, stock_code: str, as_of: str) -> float:
    short_rows = conn.execute(
        """SELECT AVG(volume) FROM (
               SELECT volume FROM stock_daily
               WHERE stock_code=? AND date<=?
               ORDER BY date DESC LIMIT 5
           )""",
        (stock_code, as_of),
    ).fetchone()
    long_rows = conn.execute(
        """SELECT AVG(volume) FROM (
               SELECT volume FROM stock_daily
               WHERE stock_code=? AND date<=?
               ORDER BY date DESC LIMIT 20
           )""",
        (stock_code, as_of),
    ).fetchone()
    short_avg = _safe_float(short_rows[0] if short_rows else 0.0)
    long_avg = _safe_float(long_rows[0] if long_rows else 0.0)
    if long_avg <= 0:
        return 1.0
    return round(short_avg / long_avg, 3)


def _load_monthly_return(conn, stock_code: str, as_of: date) -> float:
    row = conn.execute(
        """SELECT SUM(pct_change) FROM stock_daily
           WHERE stock_code=? AND date>=? AND date<=?""",
        (stock_code, (as_of - timedelta(days=30)).isoformat(), as_of.isoformat()),
    ).fetchone()
    return _safe_float(row[0] if row else 0.0)


def backfill(domain_id: str, days: int = 30) -> dict:
    init_db()
    config = load_domain(domain_id)
    pool = _build_domain_stock_pool(domain_id)
    if not pool:
        logger.warning(f"No A-share stock pool found for {domain_id}")
        return {"scored_rows": 0, "pool_size": 0, "covered_stocks": 0}

    logger.info(f"=== Starting {days}-day stock five-dim backfill for {domain_id} ({len(pool)} stocks) ===")

    conn = get_conn()
    ensure_score_quality_columns(conn)
    cutoff = date.today() - timedelta(days=max(days - 1, 0))
    scored_rows = 0
    covered_stocks = 0
    latest_market_date = conn.execute("SELECT MAX(date) FROM stock_daily").fetchone()[0]

    for stock in pool:
        daily_rows = _load_recent_daily_rows(conn, stock.stock_code, cutoff)
        stock_scored = False

        if daily_rows:
            for daily_row in daily_rows:
                row = dict(daily_row)
                as_of = _parse_iso_date(row.get("date"))
                if as_of is None:
                    continue

                fin_row = _latest_financial_row(conn, stock.stock_code, as_of)
                if fin_row is None:
                    continue
                fin = dict(fin_row)
                revenue_pct, top3_flag, core_flag, expansion_flag = _estimate_purity_inputs(stock)
                publish_date_used = _parse_iso_date(fin.get("publish_date"))
                result = score_stock(
                    stock_code=stock.stock_code,
                    stock_name=_resolved_stock_name(stock.stock_code, row.get("stock_name"), fin.get("stock_name"), stock.stock_name),
                    theme_name=stock.theme_name,
                    domain_id=domain_id,
                    d=as_of,
                    theme_revenue_pct=revenue_pct,
                    has_core_customer_cert=core_flag,
                    has_expansion_plan=expansion_flag,
                    is_top3_in_sector=top3_flag,
                    revenue_yoy=_safe_float(fin.get("revenue_yoy")),
                    net_profit_yoy=_safe_float(fin.get("net_profit_yoy")),
                    gross_margin=_safe_float(fin.get("gross_margin")),
                    roe=_safe_float(fin.get("roe")),
                    operating_cf_ratio=1.0,
                    debt_ratio=_safe_float(fin.get("debt_ratio")),
                    goodwill_ratio=_safe_float(fin.get("goodwill_ratio")),
                    pledge_ratio=_safe_float(fin.get("pledge_ratio")),
                    lhb_net_buy_30d=0.0,
                    lhb_institution_count=0,
                    north_flow_30d=0.0,
                    institution_visit_count=0,
                    shareholder_count_change=0.0,
                    pct_from_ma20=_safe_float(row.get("pct_change")),
                    volume_trend=_load_volume_trend(conn, stock.stock_code, as_of.isoformat()),
                    monthly_return=_load_monthly_return(conn, stock.stock_code, as_of),
                    has_violation_record=False,
                    config=config,
                    publish_date_used=publish_date_used,
                )
                quality = build_score_quality(conn, stock.stock_code, as_of.isoformat(), publish_date_used.isoformat() if publish_date_used else None)
                conn.execute(
                    """INSERT OR REPLACE INTO stock_five_dim_score
                       (date, domain_id, stock_code, stock_name, theme_name, chain_node_id,
                        total_score, score_purity, score_financial, score_capital,
                        score_technical, score_risk, purity_grade, publish_date_used,
                        market_data_status, market_data_date, financial_data_status, financial_data_date, score_quality_flags)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        as_of.isoformat(),
                        domain_id,
                        stock.stock_code,
                        result.stock_name,
                        stock.theme_name,
                        stock.chain_node_id,
                        result.total_score,
                        result.score_purity,
                        result.score_financial,
                        result.score_capital,
                        result.score_technical,
                        result.score_risk,
                        result.purity_grade,
                        publish_date_used.isoformat() if publish_date_used else None,
                        quality["market_data_status"],
                        quality["market_data_date"],
                        quality["financial_data_status"],
                        quality["financial_data_date"],
                        quality["score_quality_flags"],
                    ),
                )
                scored_rows += 1
                stock_scored = True
        else:
            if latest_market_date is None:
                continue
            fin_row = _latest_financial_row(conn, stock.stock_code, _parse_iso_date(latest_market_date))
            if fin_row is None:
                continue
            fin = dict(fin_row)
            as_of = _parse_iso_date(latest_market_date)
            if as_of is None:
                continue
            revenue_pct, top3_flag, core_flag, expansion_flag = _estimate_purity_inputs(stock)
            publish_date_used = _parse_iso_date(fin.get("publish_date"))
            result = score_stock(
                stock_code=stock.stock_code,
                stock_name=_resolved_stock_name(stock.stock_code, fin.get("stock_name"), stock.stock_name),
                theme_name=stock.theme_name,
                domain_id=domain_id,
                d=as_of,
                theme_revenue_pct=revenue_pct,
                has_core_customer_cert=core_flag,
                has_expansion_plan=expansion_flag,
                is_top3_in_sector=top3_flag,
                revenue_yoy=_safe_float(fin.get("revenue_yoy")),
                net_profit_yoy=_safe_float(fin.get("net_profit_yoy")),
                gross_margin=_safe_float(fin.get("gross_margin")),
                roe=_safe_float(fin.get("roe")),
                operating_cf_ratio=1.0,
                debt_ratio=_safe_float(fin.get("debt_ratio")),
                goodwill_ratio=_safe_float(fin.get("goodwill_ratio")),
                pledge_ratio=_safe_float(fin.get("pledge_ratio")),
                lhb_net_buy_30d=0.0,
                lhb_institution_count=0,
                north_flow_30d=0.0,
                institution_visit_count=0,
                shareholder_count_change=0.0,
                pct_from_ma20=0.0,
                volume_trend=1.0,
                monthly_return=0.0,
                has_violation_record=False,
                config=config,
                publish_date_used=publish_date_used,
            )
            quality = build_score_quality(conn, stock.stock_code, as_of.isoformat(), publish_date_used.isoformat() if publish_date_used else None)
            conn.execute(
                """INSERT OR REPLACE INTO stock_five_dim_score
                   (date, domain_id, stock_code, stock_name, theme_name, chain_node_id,
                    total_score, score_purity, score_financial, score_capital,
                    score_technical, score_risk, purity_grade, publish_date_used,
                    market_data_status, market_data_date, financial_data_status, financial_data_date, score_quality_flags)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    as_of.isoformat(),
                    domain_id,
                    stock.stock_code,
                    result.stock_name,
                    stock.theme_name,
                    stock.chain_node_id,
                    result.total_score,
                    result.score_purity,
                    result.score_financial,
                    result.score_capital,
                    result.score_technical,
                    result.score_risk,
                    result.purity_grade,
                    publish_date_used.isoformat() if publish_date_used else None,
                    quality["market_data_status"],
                    quality["market_data_date"],
                    quality["financial_data_status"],
                    quality["financial_data_date"],
                    quality["score_quality_flags"],
                ),
            )
            scored_rows += 1
            stock_scored = True

        if stock_scored:
            covered_stocks += 1
    conn.commit()
    conn.close()
    completed_followups = complete_followup_tasks(domain_id, task_type="stock_score_backfill", entity_type="stock", note=f"stock five-dim backfill completed ({days} days)")
    logger.info(
        f"=== Stock five-dim backfill complete for {domain_id}: {scored_rows} rows across {covered_stocks}/{len(pool)} stocks ==="
    )
    return {
        "scored_rows": scored_rows,
        "pool_size": len(pool),
        "covered_stocks": covered_stocks,
        "completed_followups": completed_followups,
    }

def parse_args():
    parser = argparse.ArgumentParser(description="Backfill stock_five_dim_score history for one domain")
    parser.add_argument("--domain", required=True, help="Domain id from config/domains/*.yaml")
    parser.add_argument("--days", type=int, default=30, help="Number of calendar days to backfill")
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    result = backfill(domain_id=args.domain, days=args.days)
    logger.info(f"Follow-up tasks completed: {result.get('completed_followups', 0)}")
