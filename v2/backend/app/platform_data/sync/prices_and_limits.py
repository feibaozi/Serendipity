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


def _sync_stock_daily(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    symbol_filter: set[str] | None,
    src_to_id: Mapping[str, str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "stock_daily"
    rels = _list_monthly_parquets(source_root, "cn_daily_full/full", start_date, end_date)
    if not rels:
        raise FileNotFoundError("No cn_daily_full partitions found for requested window")

    unchanged_parts, prev_pub = _check_domain_partitions_unchanged(conn, domain, scope, source_root, rels)
    if unchanged_parts and prev_pub is not None:
        pub = conn.execute("SELECT * FROM dataset_publication WHERE id=?", (prev_pub,)).fetchone()
        return {
            "status": "unchanged",
            "reused": True,
            "publication_id": prev_pub,
            "platform_updated_at": pub["published_at"],
            "source_min_day": pub["source_min_day"],
            "source_max_day": pub["source_max_day"],
            "inserted": 0,
            "revised": 0,
            "unchanged": pub["inserted"] + pub["revised"] + pub["unchanged"],
            "missing_files": [],
            "skipped_rows": 0,
            "files": len(rels),
        }

    file_infos: list[dict[str, Any]] = []
    ts_cache: dict[int, str] = {}
    rows_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None
    skipped = 0

    for rel in rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["ts", "symbol", "open", "high", "low", "close", "volume", "amount"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for ts_val, sym, o, h, l, c, vol, amt in zip(
            tbl.column("ts").to_pylist(),
            tbl.column("symbol").to_pylist(),
            tbl.column("open").to_pylist(),
            tbl.column("high").to_pylist(),
            tbl.column("low").to_pylist(),
            tbl.column("close").to_pylist(),
            tbl.column("volume").to_pylist(),
            tbl.column("amount").to_pylist(),
        ):
            if ts_val is None or sym is None:
                skipped += 1
                continue
            iid = src_to_id.get(str(sym).strip().upper(), str(sym).strip().upper())
            if symbol_filter and iid not in symbol_filter:
                continue
            day = _ts_ms_to_shanghai_day(int(ts_val), ts_cache)
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            row = (
                iid,
                day,
                _clean_nonneg_float(o, "open"),
                _clean_nonneg_float(h, "high"),
                _clean_nonneg_float(l, "low"),
                _clean_nonneg_float(c, "close"),
                _clean_nonneg_float(vol, "volume_shares"),
                _clean_nonneg_float(amt, "amount_yuan"),
            )
            key = (iid, day)
            if key in rows_map and rows_map[key] != row:
                raise ValueError(f"Conflicting stock_daily values for {key}")
            rows_map[key] = row
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    rows = [rows_map[k] for k in sorted(rows_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        return append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=("open", "high", "low", "close", "volume_shares", "amount_yuan"),
            rows=rows,
            day_col="trade_day",
            day_bounds=bounds,
        )

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Unadjusted A-share daily OHLCV with confirmed yuan amount",
        file_infos=file_infos,
        missing_files=[],
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )



def _sync_index_daily(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "index_daily"
    rels = _list_monthly_parquets(source_root, "cn_index_1d/full", start_date, end_date)
    if not rels:
        raise FileNotFoundError("No cn_index_1d partitions found for requested window")

    unchanged_parts, prev_pub = _check_domain_partitions_unchanged(conn, domain, scope, source_root, rels)
    if unchanged_parts and prev_pub is not None:
        pub = conn.execute("SELECT * FROM dataset_publication WHERE id=?", (prev_pub,)).fetchone()
        return {
            "status": "unchanged",
            "reused": True,
            "publication_id": prev_pub,
            "platform_updated_at": pub["published_at"],
            "source_min_day": pub["source_min_day"],
            "source_max_day": pub["source_max_day"],
            "inserted": 0,
            "revised": 0,
            "unchanged": pub["inserted"] + pub["revised"] + pub["unchanged"],
            "missing_files": [],
            "skipped_rows": 0,
            "files": len(rels),
        }

    file_infos: list[dict[str, Any]] = []
    ts_cache: dict[int, str] = {}
    rows_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None
    skipped = 0

    for rel in rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["ts", "symbol", "open", "high", "low", "close", "volume", "amount"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for ts_val, sym, o, h, l, c, vol, amt in zip(
            tbl.column("ts").to_pylist(),
            tbl.column("symbol").to_pylist(),
            tbl.column("open").to_pylist(),
            tbl.column("high").to_pylist(),
            tbl.column("low").to_pylist(),
            tbl.column("close").to_pylist(),
            tbl.column("volume").to_pylist(),
            tbl.column("amount").to_pylist(),
        ):
            if ts_val is None or sym is None:
                skipped += 1
                continue
            code = str(sym).strip().upper()
            day = _ts_ms_to_shanghai_day(int(ts_val), ts_cache)
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            rows_map[(code, day)] = (
                code,
                day,
                _clean_float(o),
                _clean_float(h),
                _clean_float(l),
                _clean_float(c),
                _clean_float(vol),
                _clean_float(amt),
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    rows = [rows_map[k] for k in sorted(rows_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        return append_table_revisions(
            conn,
            publication_id=pub_id,
            table="index_daily",
            key_cols=("index_code", "trade_day"),
            val_cols=("open", "high", "low", "close", "volume", "amount"),
            rows=rows,
            day_col="trade_day",
            day_bounds=bounds,
        )

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="China index daily OHLCV (554 indices incl. 000300.XSHG)",
        file_infos=file_infos,
        missing_files=[],
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )



def _sync_limit_status(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    symbol_filter: set[str] | None,
    src_to_id: Mapping[str, str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "limit_status"
    status_rels = _list_monthly_parquets(source_root, "cn_limit_flag/status/full", start_date, end_date)
    lud_rels = _list_monthly_parquets(source_root, "cn_limitupdown_1d/full", start_date, end_date)
    all_rels = [*status_rels, *lud_rels]
    if not all_rels:
        raise FileNotFoundError("No cn_limit_flag/status or cn_limitupdown_1d partitions found")

    unchanged_parts, prev_pub = _check_domain_partitions_unchanged(conn, domain, scope, source_root, all_rels)
    if unchanged_parts and prev_pub is not None:
        pub = conn.execute("SELECT * FROM dataset_publication WHERE id=?", (prev_pub,)).fetchone()
        return {
            "status": "unchanged",
            "reused": True,
            "publication_id": prev_pub,
            "platform_updated_at": pub["published_at"],
            "source_min_day": pub["source_min_day"],
            "source_max_day": pub["source_max_day"],
            "inserted": 0,
            "revised": 0,
            "unchanged": pub["inserted"] + pub["revised"] + pub["unchanged"],
            "missing_files": [],
            "skipped_rows": 0,
            "files": len(all_rels),
        }

    file_infos: list[dict[str, Any]] = []
    lud_extra: dict[tuple[str, str], tuple[str | None, str | None, str | None, str | None, str | None, float | None]] = {}
    skipped = 0

    for rel in lud_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["symbol", "trade_date", "limit_up_time", "board_start_time", "limit_up_streak", "tag", "sector", "pct_chg"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for sym, tdate, lut, bst, streak, tag, sector, pct in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("trade_date").to_pylist(),
            tbl.column("limit_up_time").to_pylist(),
            tbl.column("board_start_time").to_pylist(),
            tbl.column("limit_up_streak").to_pylist(),
            tbl.column("tag").to_pylist(),
            tbl.column("sector").to_pylist(),
            tbl.column("pct_chg").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper(), str(sym or "").strip().upper())
            day = _iso_day(tdate)
            if not iid or not day:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            lud_extra[(iid, day)] = (
                _clean_text(lut),
                _clean_text(bst),
                _clean_text(streak),
                _clean_text(tag),
                _clean_text(sector),
                _clean_float(pct),
            )

    rows_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None

    for rel in status_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["date", "symbol", "trading_state", "close_limit_up", "close_limit_down", "touched_up", "touched_down", "pct_chg"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for tdate, sym, tstate, clu, cld, tu, td, pct in zip(
            tbl.column("date").to_pylist(),
            tbl.column("symbol").to_pylist(),
            tbl.column("trading_state").to_pylist(),
            tbl.column("close_limit_up").to_pylist(),
            tbl.column("close_limit_down").to_pylist(),
            tbl.column("touched_up").to_pylist(),
            tbl.column("touched_down").to_pylist(),
            tbl.column("pct_chg").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper(), str(sym or "").strip().upper())
            day = _iso_day(tdate)
            if not iid or not day:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            extra = lud_extra.get((iid, day))
            pct_val = _clean_float(pct)
            if extra is not None:
                lut, bst, streak, tag, sector, extra_pct = extra
                if pct_val is None:
                    pct_val = extra_pct
            else:
                lut = bst = streak = tag = sector = None
            rows_map[(iid, day)] = (
                iid,
                day,
                _clean_text(tstate),
                _clean_int_flag(clu),
                _clean_int_flag(cld),
                _clean_int_flag(tu),
                _clean_int_flag(td),
                pct_val,
                lut,
                bst,
                streak,
                tag,
                sector,
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    # Include any limitupdown rows missing from status
    for (iid, day), (lut, bst, streak, tag, sector, extra_pct) in lud_extra.items():
        if (iid, day) not in rows_map:
            rows_map[(iid, day)] = (
                iid,
                day,
                None,
                None,
                None,
                None,
                None,
                extra_pct,
                lut,
                bst,
                streak,
                tag,
                sector,
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    rows = [rows_map[k] for k in sorted(rows_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        return append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_limit_status",
            key_cols=("instrument_id", "trade_day"),
            val_cols=(
                "trading_state",
                "close_limit_up",
                "close_limit_down",
                "touched_up",
                "touched_down",
                "pct_chg",
                "limit_up_time",
                "board_start_time",
                "limit_up_streak",
                "tag",
                "sector",
            ),
            rows=rows,
            day_col="trade_day",
            day_bounds=bounds,
        )

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Daily limit up/down & intraday touch status merged with streak/tag metadata",
        file_infos=file_infos,
        missing_files=[],
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )

