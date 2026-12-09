"""Backfill stock_daily rows for configured domain chain tickers."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.domain_loader import load_domain
from core.domain.domain_validator import collect_domain_chain_tickers
from db.connection import get_conn, init_db


def _build_fetchers() -> list[tuple[str, Any]]:
    fetchers: list[tuple[str, Any]] = []
    try:
        from data.fetchers.sina_fetcher import SinaFetcher

        fetchers.append(("sina", SinaFetcher()))
    except Exception:
        pass
    try:
        from data.fetchers.eastmoney_fetcher import EastMoneyFetcher

        fetchers.append(("eastmoney", EastMoneyFetcher()))
    except Exception:
        pass
    try:
        from data.fetchers.akshare_fetcher import AkShareStockFetcher

        fetchers.append(("akshare", AkShareStockFetcher()))
    except Exception:
        pass
    return fetchers


def _insert_stock_daily_rows(conn: Any, stock_code: str, source_name: str, df: Any) -> int:
    inserted = 0
    for _, row in df.iterrows():
        conn.execute(
            """INSERT OR REPLACE INTO stock_daily
               (date, stock_code, stock_name, open, high, low, close, pre_close,
                volume, amount, turnover_rate, pct_change, is_st, is_suspended, source)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row.get("date"),
                str(row.get("stock_code") or stock_code).zfill(6),
                row.get("stock_name", ""),
                row.get("open", 0),
                row.get("high", 0),
                row.get("low", 0),
                row.get("close", 0),
                row.get("pre_close", 0),
                row.get("volume", 0),
                row.get("amount", 0),
                row.get("turnover_rate", 0),
                row.get("pct_change", 0),
                bool(row.get("is_st", False)),
                bool(row.get("is_suspended", False)),
                source_name,
            ),
        )
        inserted += 1
    return inserted


def _domain_tickers(domain_id: str) -> list[str]:
    cfg = load_domain(domain_id)
    return sorted(collect_domain_chain_tickers(cfg.chains or []))


def backfill(domains: list[str], days: int = 120) -> dict[str, Any]:
    init_db()
    start = date.today() - timedelta(days=max(days - 1, 0))
    end = date.today()
    fetchers = _build_fetchers()
    if not fetchers:
        return {"status": "failed", "error": "no_fetcher_available"}

    target_codes: list[str] = []
    for domain_id in domains:
        target_codes.extend(_domain_tickers(domain_id))
    target_codes = sorted(dict.fromkeys(target_codes))

    conn = get_conn()
    try:
        existing = {
            str(row[0]).strip()
            for row in conn.execute(
                f"SELECT DISTINCT stock_code FROM stock_daily WHERE stock_code IN ({','.join('?' for _ in target_codes)})",
                target_codes,
            ).fetchall()
        } if target_codes else set()

        synced_codes = 0
        rows_inserted = 0
        errors: list[dict[str, str]] = []
        for code in target_codes:
            code_synced = False
            for source_name, fetcher in fetchers:
                try:
                    df = fetcher.fetch_daily_kline(code, start, end)
                    if df is None or df.empty:
                        continue
                    rows_inserted += _insert_stock_daily_rows(conn, code, source_name, df)
                    synced_codes += 1
                    code_synced = True
                    break
                except Exception as exc:
                    if len(errors) < 20:
                        errors.append({"stock_code": code, "source": source_name, "error": str(exc)})
            if not code_synced and len(errors) < 20:
                errors.append({"stock_code": code, "source": "all", "error": "no_rows"})
        conn.commit()
        after = {
            str(row[0]).strip()
            for row in conn.execute(
                f"SELECT DISTINCT stock_code FROM stock_daily WHERE stock_code IN ({','.join('?' for _ in target_codes)})",
                target_codes,
            ).fetchall()
        } if target_codes else set()
    finally:
        conn.close()

    return {
        "status": "ok",
        "domains": domains,
        "days": days,
        "target_codes": len(target_codes),
        "existing_before": len(existing),
        "synced_codes": synced_codes,
        "covered_after": len(after),
        "rows_inserted": rows_inserted,
        "missing_after": [code for code in target_codes if code not in after][:50],
        "errors": errors,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill stock_daily for domain chain tickers")
    parser.add_argument("--domains", nargs="+", required=True, help="Domain ids")
    parser.add_argument("--days", type=int, default=120)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(backfill(args.domains, days=args.days))
