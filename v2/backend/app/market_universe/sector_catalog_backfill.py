"""Governed backfill for the Tushare full-market sector catalog."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.data_sources.tushare_client import (
    query_tushare_df_paginated,
    redact_tushare_error,
)
from app.db.connection import get_conn, init_db
from app.market_universe.sectors import upsert_sector_registry_records


SOURCE_ID = "tushare/ths_index"
DATA_VERSION = "tushare_ths_index_v1"
PROVIDER_TYPES = ("I", "N", "TH", "S", "BB", "R", "ST")
TARGET_EXCHANGE = "A"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _internal_sector_type(provider_type: str) -> str:
    if provider_type == "I":
        return "industry"
    if provider_type == "N":
        return "concept"
    return "board"


def _prune_catalog_to_target(records: list[dict[str, Any]]) -> dict[str, int]:
    """Remove stale non-target catalog facts after a confirmed replacement.

    ``sector_registry_v2`` is the source of truth for the full-market catalog.
    Membership aliases and daily sector facts that no longer belong to the
    confirmed A-share catalog must be removed together, otherwise coverage
    reports keep counting facts from foreign markets.
    """

    allowed_pairs = sorted(
        {
            (str(row["sector_type"]), str(row["sector_code"]))
            for row in records
        }
    )
    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN")
        conn.execute(
            "CREATE TEMP TABLE _sector_catalog_target ("
            "sector_type TEXT NOT NULL, sector_code TEXT NOT NULL, "
            "PRIMARY KEY (sector_type, sector_code))"
        )
        conn.executemany(
            "INSERT INTO _sector_catalog_target (sector_type, sector_code) VALUES (?, ?)",
            allowed_pairs,
        )
        conn.execute(
            "CREATE TEMP TABLE _sector_catalog_stale (sector_id TEXT PRIMARY KEY)"
        )
        conn.execute(
            """
            INSERT INTO _sector_catalog_stale (sector_id)
            SELECT r.sector_id
            FROM sector_registry_v2 r
            WHERE r.source_id=?
              AND NOT EXISTS (
                  SELECT 1
                  FROM _sector_catalog_target t
                  WHERE t.sector_type=r.sector_type
                    AND t.sector_code=r.sector_code
              )
            """,
            (SOURCE_ID,),
        )
        alias_count = conn.execute(
            "DELETE FROM sector_alias_v2 "
            "WHERE sector_id IN (SELECT sector_id FROM _sector_catalog_stale)"
        ).rowcount
        membership_count = conn.execute(
            "DELETE FROM sector_membership_v2 "
            "WHERE sector_id IN (SELECT sector_id FROM _sector_catalog_stale)"
        ).rowcount
        registry_count = conn.execute(
            "DELETE FROM sector_registry_v2 "
            "WHERE sector_id IN (SELECT sector_id FROM _sector_catalog_stale)"
        ).rowcount
        daily_count = conn.execute(
            """
            DELETE FROM sector_daily_v2
            WHERE NOT EXISTS (
                SELECT 1
                FROM sector_registry_v2 r
                WHERE r.market='CN_A_SHARE'
                  AND r.sector_code=sector_daily_v2.sector_code
            )
            """
        ).rowcount
        conn.execute("DROP TABLE _sector_catalog_stale")
        conn.execute("DROP TABLE _sector_catalog_target")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {
        "pruned_registry_count": max(int(registry_count or 0), 0),
        "pruned_alias_count": max(int(alias_count or 0), 0),
        "pruned_membership_count": max(int(membership_count or 0), 0),
        "pruned_daily_count": max(int(daily_count or 0), 0),
    }


def fetch_sector_catalog(*, page_size: int = 1000, max_pages: int = 20) -> dict[str, Any]:
    """Fetch and normalize the complete sector catalog without writing it."""

    safe_page_size = max(1, min(int(page_size), 3000))
    safe_max_pages = max(1, min(int(max_pages), 100))
    fetched_at = _now()
    try:
        frame = query_tushare_df_paginated(
            "ths_index",
            params={},
            fields="ts_code,name,type,exchange,count,list_date",
            page_size=safe_page_size,
            max_pages=safe_max_pages,
            dedupe_keys=("ts_code",),
            strict_complete=True,
        )
        raw_records = [dict(row) for row in frame.to_dict("records")]
        records: list[dict[str, Any]] = []
        invalid_records: list[dict[str, Any]] = []
        excluded_non_target_market_count = 0
        exchange_counts: dict[str, int] = {}
        for index, raw in enumerate(raw_records):
            sector_code = _text(raw.get("ts_code"))
            sector_name = _text(raw.get("name"))
            provider_type = _text(raw.get("type")).upper()
            exchange = _text(raw.get("exchange")).upper()
            if exchange:
                exchange_counts[exchange] = exchange_counts.get(exchange, 0) + 1
            if not sector_code or not sector_name or not provider_type or not exchange:
                invalid_records.append(
                    {
                        "index": index,
                        "ts_code": sector_code,
                        "name": sector_name,
                        "type": provider_type,
                        "exchange": exchange,
                        "reason": "missing_sector_identity",
                    }
                )
                continue
            if exchange != TARGET_EXCHANGE:
                excluded_non_target_market_count += 1
                continue
            records.append(
                {
                    "sector_type": _internal_sector_type(provider_type),
                    "sector_code": sector_code,
                    "sector_name": sector_name,
                    "provider_type": provider_type,
                    "exchange": exchange,
                    "market": "CN_A_SHARE",
                    "source_row": raw,
                }
            )
        type_counts: dict[str, int] = {}
        internal_type_counts: dict[str, int] = {}
        for record in records:
            provider_type = str(record["provider_type"])
            internal_type = str(record["sector_type"])
            type_counts[provider_type] = type_counts.get(provider_type, 0) + 1
            internal_type_counts[internal_type] = internal_type_counts.get(internal_type, 0) + 1
        return {
            "ok": bool(records) and not invalid_records,
            "status": "ready" if records and not invalid_records else "partial" if records else "failed",
            "source_id": SOURCE_ID,
            "data_version": DATA_VERSION,
            "fetched_at": fetched_at,
            "raw_count": len(raw_records),
            "normalized_count": len(records),
            "invalid_count": len(invalid_records),
            "invalid_records": invalid_records[:100],
            "target_market": TARGET_EXCHANGE,
            "exchange_counts": dict(sorted(exchange_counts.items())),
            "excluded_non_target_market_count": excluded_non_target_market_count,
            "unique_sector_count": len({(row["sector_type"], row["sector_code"]) for row in records}),
            "provider_type_counts": dict(sorted(type_counts.items())),
            "internal_type_counts": dict(sorted(internal_type_counts.items())),
            "pagination": {
                "mode": "limit_offset",
                "page_size": safe_page_size,
                "max_pages": safe_max_pages,
                "strict_complete": True,
                "complete": True,
            },
            "records": records,
            "writes_performed": False,
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": "failed",
            "source_id": SOURCE_ID,
            "data_version": DATA_VERSION,
            "fetched_at": fetched_at,
            "raw_count": 0,
            "normalized_count": 0,
            "invalid_count": 0,
            "invalid_records": [],
            "target_market": TARGET_EXCHANGE,
            "exchange_counts": {},
            "excluded_non_target_market_count": 0,
            "unique_sector_count": 0,
            "provider_type_counts": {},
            "internal_type_counts": {},
            "pagination": {
                "mode": "limit_offset",
                "page_size": safe_page_size,
                "max_pages": safe_max_pages,
                "strict_complete": True,
                "complete": False,
            },
            "error_type": exc.__class__.__name__,
            "error_message": redact_tushare_error(exc),
            "records": [],
            "writes_performed": False,
        }


def backfill_sector_catalog(
    *,
    confirm_write: bool = False,
    page_size: int = 1000,
    max_pages: int = 20,
) -> dict[str, Any]:
    """Fetch the catalog and write only after explicit confirmation."""

    report = fetch_sector_catalog(page_size=page_size, max_pages=max_pages)
    records = list(report.pop("records", []))
    report["confirm_write"] = bool(confirm_write)
    if not report["ok"] or not confirm_write:
        report["write_result"] = None
        return report

    write_records = [
        {
            "sector_type": row["sector_type"],
            "sector_code": row["sector_code"],
            "sector_name": row["sector_name"],
            "market": row["market"],
            "provider_type": row["provider_type"],
            "exchange": row["exchange"],
            "source_row": row["source_row"],
        }
        for row in records
    ]
    write_result = upsert_sector_registry_records(
        write_records,
        source_id=SOURCE_ID,
        fetched_at=report["fetched_at"],
        data_version=DATA_VERSION,
        quality_status="verified",
    )
    report["status"] = "succeeded"
    report["write_result"] = write_result
    report["prune_result"] = _prune_catalog_to_target(records)
    report["writes_performed"] = True
    return report
