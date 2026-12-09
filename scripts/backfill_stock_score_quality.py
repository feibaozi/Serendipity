"""Backfill quality metadata for existing stock_five_dim_score rows."""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.stock.score_quality import build_score_quality, ensure_score_quality_columns
from db.connection import get_conn, init_db


def backfill(domain_id: str | None = None, limit: int | None = None) -> dict:
    init_db()
    conn = get_conn()
    try:
        ensure_score_quality_columns(conn)
        params: list[object] = []
        sql = (
            "SELECT id, date, stock_code, publish_date_used FROM stock_five_dim_score "
            "WHERE COALESCE(market_data_status, 'unknown')='unknown'"
        )
        if domain_id:
            sql += " AND domain_id=?"
            params.append(domain_id)
        sql += " ORDER BY date DESC, id DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))

        rows = conn.execute(sql, params).fetchall()
        updated = 0
        for row in rows:
            quality = build_score_quality(
                conn,
                str(row["stock_code"] or ""),
                str(row["date"] or ""),
                str(row["publish_date_used"] or "") or None,
            )
            conn.execute(
                """UPDATE stock_five_dim_score
                   SET market_data_status=?,
                       market_data_date=?,
                       financial_data_status=?,
                       financial_data_date=?,
                       score_quality_flags=?
                   WHERE id=?""",
                (
                    quality["market_data_status"],
                    quality["market_data_date"],
                    quality["financial_data_status"],
                    quality["financial_data_date"],
                    quality["score_quality_flags"],
                    row["id"],
                ),
            )
            updated += 1
        conn.commit()

        summary_rows = conn.execute(
            """SELECT COALESCE(market_data_status, 'unknown') AS status, COUNT(*) AS count
               FROM stock_five_dim_score
               GROUP BY COALESCE(market_data_status, 'unknown')
               ORDER BY status"""
        ).fetchall()
        return {"updated": updated, "status_counts": {str(r["status"]): int(r["count"]) for r in summary_rows}}
    finally:
        conn.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill score-quality metadata for stock_five_dim_score")
    parser.add_argument("--domain", default=None)
    parser.add_argument("--limit", type=int, default=None)
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    print(backfill(domain_id=args.domain, limit=args.limit))
