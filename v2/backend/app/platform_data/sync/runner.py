from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any, Callable, Iterable, Mapping, Sequence

import pyarrow as pa
import pyarrow.parquet as pq

from app.platform_data.market_store import (
    DOMAINS,
    append_table_revisions,
    canonical_json,
    connect_rw,
    hash_member_set,
    initialize_market_store,
    upsert_product_pointer,
)
from app.platform_data.sync.common import (
    QdcMarketSyncSettings,
    SHANGHAI_TZ,
    _check_domain_partitions_unchanged,
    _checked_source_file,
    _clean_float,
    _clean_int_flag,
    _clean_nonneg_float,
    _clean_text,
    _finalize_publication,
    _is_a_share_identity,
    _iso_day,
    _list_monthly_parquets,
    _load_identity_maps,
    _read_parquet_verified,
    _record_partition_states,
    _resolve_symbol_filter,
    _scope_key,
    _stat_and_hash,
    _ts_ms_to_shanghai_day,
    default_qdc_root,
)
from app.db.connection import get_market_db_path
from app.platform_data.sync.boards_and_industry import _sync_board_industry
from app.platform_data.sync.identity_and_ref import _sync_identity_calendar, _sync_reference_events
from app.platform_data.sync.overseas_macro import _sync_overseas_macro
from app.platform_data.sync.prices_and_limits import _sync_index_daily, _sync_limit_status, _sync_stock_daily
from app.platform_data.sync.valuation_and_financial import _sync_financial_current, _sync_valuation_mainflow


def sync_qdc_market(
    *,
    source_root: str | Path | None = None,
    store_path: str | Path | None = None,
    domains: Sequence[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    symbols: Sequence[str] | None = None,
    after_read_hook: Callable[[str, Path], None] | None = None,
) -> dict[str, Any]:
    """Run unified topological incremental sync from QDCData into qdc_market.sqlite."""
    started = perf_counter()
    if start_date:
        date.fromisoformat(start_date)
    if end_date:
        date.fromisoformat(end_date)
    if start_date and end_date and start_date > end_date:
        raise ValueError("start_date must be <= end_date")

    src = Path(source_root).resolve() if source_root is not None else default_qdc_root()
    dst = Path(store_path).resolve() if store_path is not None else get_market_db_path()
    assert dst is not None
    if dst.is_relative_to(src):
        raise ValueError("Target market database must be outside the read-only QDC source root")
    if not src.is_dir():
        raise FileNotFoundError(f"QDC source root not found: {src}")

    requested_domains = list(DOMAINS) if domains is None else list(domains)
    unknown = [d for d in requested_domains if d not in DOMAINS]
    if unknown:
        raise ValueError(f"Unsupported domains: {unknown}")
    ordered_domains = [d for d in DOMAINS if d in requested_domains]

    initialize_market_store(dst)
    raw_sym_set = {s.strip().upper() for s in symbols if s.strip()} if symbols else None
    scope = _scope_key(start_date, end_date, raw_sym_set)

    domain_status: dict[str, Any] = {}
    total_inserted = 0
    total_revised = 0
    total_unchanged = 0
    failed_domains: list[str] = []

    for domain in ordered_domains:
        t0 = perf_counter()
        conn = connect_rw(dst)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if domain == "identity_calendar":
                res = _sync_identity_calendar(conn, src, scope, after_read_hook)
            else:
                by_id, src_to_id, a_shares = _load_identity_maps(conn)
                sym_filter = _resolve_symbol_filter(symbols, src_to_id)
                if domain == "reference_events":
                    res = _sync_reference_events(conn, src, scope, sym_filter, src_to_id, after_read_hook)
                elif domain == "stock_daily":
                    res = _sync_stock_daily(conn, src, scope, start_date, end_date, sym_filter, src_to_id, after_read_hook)
                elif domain == "index_daily":
                    res = _sync_index_daily(conn, src, scope, start_date, end_date, after_read_hook)
                elif domain == "limit_status":
                    res = _sync_limit_status(conn, src, scope, start_date, end_date, sym_filter, src_to_id, after_read_hook)
                elif domain == "board_industry":
                    res = _sync_board_industry(conn, src, scope, start_date, end_date, sym_filter, src_to_id, after_read_hook)
                elif domain == "valuation_mainflow":
                    res = _sync_valuation_mainflow(
                        conn, src, scope, start_date, end_date, sym_filter, src_to_id, a_shares, after_read_hook
                    )
                elif domain == "financial_current":
                    res = _sync_financial_current(
                        conn, src, scope, start_date, end_date, sym_filter, by_id, src_to_id, after_read_hook
                    )
                elif domain == "overseas_macro":
                    res = _sync_overseas_macro(conn, src, scope, start_date, end_date, after_read_hook)
                else:
                    raise ValueError(f"Unhandled domain: {domain}")
            conn.commit()
            res["elapsed_seconds"] = round(perf_counter() - t0, 3)
            domain_status[domain] = res
            total_inserted += int(res.get("inserted", 0))
            total_revised += int(res.get("revised", 0))
            total_unchanged += int(res.get("unchanged", 0))
        except Exception as exc:
            conn.rollback()
            failed_domains.append(domain)
            domain_status[domain] = {
                "status": "failed",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "elapsed_seconds": round(perf_counter() - t0, 3),
            }
        finally:
            conn.close()

    overall = "succeeded"
    if failed_domains:
        overall = "failed" if len(failed_domains) == len(ordered_domains) else "partial"

    return {
        "status": overall,
        "source_root": str(src),
        "store_path": str(dst),
        "start_date": start_date,
        "end_date": end_date,
        "domains_requested": ordered_domains,
        "failed_domains": failed_domains,
        "total_inserted": total_inserted,
        "total_revised": total_revised,
        "total_unchanged": total_unchanged,
        "elapsed_seconds": round(perf_counter() - started, 3),
        "domain_status": domain_status,
    }



def run_qdc_platform_sync(config: Mapping[str, Any]) -> dict[str, Any]:
    """Explicit scheduler task entrypoint for `qdc_platform_sync`."""
    raw = config.get("qdc_market") or {}
    settings = QdcMarketSyncSettings.model_validate(raw)
    return sync_qdc_market(
        source_root=settings.source_root,
        store_path=settings.store_path,
        domains=settings.domains,
        start_date=settings.start_date or config.get("start_date"),
        end_date=settings.end_date or config.get("end_date"),
        symbols=settings.symbols if settings.symbols is not None else (config.get("symbols") or None),
    )

