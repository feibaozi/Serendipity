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


def _sync_board_industry(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    symbol_filter: set[str] | None,
    src_to_id: Mapping[str, str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "board_industry"
    dc_index_rels = _list_monthly_parquets(source_root, "cn_board/dc_index/full", start_date, end_date)
    dc_daily_rels = _list_monthly_parquets(source_root, "cn_board/dc_daily/full", start_date, end_date)
    dc_member_rels = _list_monthly_parquets(source_root, "cn_board/dc_member/full", start_date, end_date)
    ind_rel = "cn_industry_tdx/full/all.parquet"
    ind_rels = [ind_rel] if (source_root / ind_rel).is_file() else []
    all_rels = [*dc_index_rels, *dc_daily_rels, *dc_member_rels, *ind_rels]
    missing: list[str] = []
    if not dc_index_rels:
        missing.append("cn_board/dc_index/full")
    if not dc_daily_rels:
        missing.append("cn_board/dc_daily/full")
    if not dc_member_rels:
        missing.append("cn_board/dc_member/full")
    if not ind_rels:
        missing.append(ind_rel)
    if not all_rels:
        raise FileNotFoundError(f"No board/industry files found: {missing}")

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
            "missing_files": missing,
            "skipped_rows": 0,
            "files": len(all_rels),
        }

    file_infos: list[dict[str, Any]] = []
    min_day: str | None = None
    max_day: str | None = None
    skipped = 0
    system = "eastmoney"

    dir_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    for rel in dc_index_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["ts_code", "trade_date", "name", "idx_type", "pct_change"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for bcode, tdate, name, itype, pct in zip(
            tbl.column("ts_code").to_pylist(),
            tbl.column("trade_date").to_pylist(),
            tbl.column("name").to_pylist(),
            tbl.column("idx_type").to_pylist(),
            tbl.column("pct_change").to_pylist(),
        ):
            code = _clean_text(bcode)
            day = _iso_day(tdate)
            if not code or not day:
                skipped += 1
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            dir_map[(system, code, day)] = (
                system,
                code,
                day,
                _clean_text(name),
                _clean_text(itype),
                _clean_float(pct),
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    daily_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    for rel in dc_daily_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["ts_code", "trade_date", "open", "high", "low", "close", "pct_change", "vol", "amount"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for bcode, tdate, o, h, l, c, pct, vol, amt in zip(
            tbl.column("ts_code").to_pylist(),
            tbl.column("trade_date").to_pylist(),
            tbl.column("open").to_pylist(),
            tbl.column("high").to_pylist(),
            tbl.column("low").to_pylist(),
            tbl.column("close").to_pylist(),
            tbl.column("pct_change").to_pylist(),
            tbl.column("vol").to_pylist(),
            tbl.column("amount").to_pylist(),
        ):
            code = _clean_text(bcode)
            day = _iso_day(tdate)
            if not code or not day:
                skipped += 1
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            daily_map[(system, code, day)] = (
                system,
                code,
                day,
                _clean_float(o),
                _clean_float(h),
                _clean_float(l),
                _clean_float(c),
                _clean_float(pct),
                _clean_float(vol),
                _clean_float(amt),
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    # Process dc_member month-by-month with content-addressed hashing to keep memory & DB compact
    mset_rows_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    unique_member_sets: dict[str, list[str]] = {}
    day_str_cache: dict[Any, str | None] = {}
    for rel in dc_member_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["trade_date", "ts_code", "con_code"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        month_sets: dict[tuple[str, str], set[str]] = {}
        for tdate, bcode, con in zip(
            tbl.column("trade_date").to_pylist(),
            tbl.column("ts_code").to_pylist(),
            tbl.column("con_code").to_pylist(),
        ):
            if tdate not in day_str_cache:
                day_str_cache[tdate] = _iso_day(tdate)
            day = day_str_cache[tdate]
            if not day or not bcode or not con:
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            member_norm = src_to_id.get(con, con)
            if symbol_filter and member_norm not in symbol_filter:
                continue
            key = (bcode, day)
            bucket = month_sets.get(key)
            if bucket is None:
                month_sets[key] = {member_norm}
            else:
                bucket.add(member_norm)
        for (bcode, day), members in month_sets.items():
            digest, ordered = hash_member_set(members)
            if digest not in unique_member_sets:
                unique_member_sets[digest] = ordered
            mset_rows_map[(system, bcode, day)] = (
                system,
                bcode,
                day,
                digest,
                len(ordered),
                None,  # expected_member_count unknown historically (ADR-02)
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    ind_map: dict[str, tuple[Any, ...]] = {}
    for rel in ind_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            ["symbol", "l1_name", "l2_name", "l3_name", "sw_code", "snapshot_date"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for sym, l1, l2, l3, sw, sdate in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("l1_name").to_pylist(),
            tbl.column("l2_name").to_pylist(),
            tbl.column("l3_name").to_pylist(),
            tbl.column("sw_code").to_pylist(),
            tbl.column("snapshot_date").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper(), str(sym or "").strip().upper())
            if not iid or (symbol_filter and iid not in symbol_filter):
                continue
            ind_map[iid] = (
                iid,
                _clean_text(l1),
                _clean_text(l2),
                _clean_text(l3),
                _clean_text(sw),
                _iso_day(sdate),
            )

    dir_rows = [dir_map[k] for k in sorted(dir_map)]
    daily_rows = [daily_map[k] for k in sorted(daily_map)]
    mset_rows = [mset_rows_map[k] for k in sorted(mset_rows_map)]
    ind_rows = [ind_map[k] for k in sorted(ind_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        # Insert content-addressed board_member rows only for hashes not yet stored
        if unique_member_sets:
            existing_hashes = {
                r[0]
                for r in conn.execute("SELECT DISTINCT member_set_hash FROM board_member").fetchall()
            }
            new_pairs: list[tuple[str, str]] = []
            for digest, members in unique_member_sets.items():
                if digest not in existing_hashes:
                    for m in members:
                        new_pairs.append((digest, m))
            if new_pairs:
                conn.executemany(
                    "INSERT OR IGNORE INTO board_member (member_set_hash, member_code) VALUES (?, ?)",
                    new_pairs,
                )

        i1, r1, u1 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="board_directory",
            key_cols=("system", "board_code", "trade_day"),
            val_cols=("name", "classification", "directory_pct"),
            rows=dir_rows,
            day_col="trade_day",
            day_bounds=bounds,
        )
        i2, r2, u2 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="board_daily",
            key_cols=("system", "board_code", "trade_day"),
            val_cols=("open", "high", "low", "close", "price_pct", "volume", "amount"),
            rows=daily_rows,
            day_col="trade_day",
            day_bounds=bounds,
        )
        i3, r3, u3 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="board_member_set",
            key_cols=("system", "board_code", "trade_day"),
            val_cols=("member_set_hash", "observed_member_count", "expected_member_count"),
            rows=mset_rows,
            day_col="trade_day",
            day_bounds=bounds,
        )
        i4, r4, u4 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_industry",
            key_cols=("instrument_id",),
            val_cols=("l1_name", "l2_name", "l3_name", "sw_code", "snapshot_date"),
            rows=ind_rows,
        )
        return i1 + i2 + i3 + i4, r1 + r2 + r3 + r4, u1 + u2 + u3 + u4

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Eastmoney boards (directory/daily/members) & TDX/SW stock industry mapping",
        file_infos=file_infos,
        missing_files=missing,
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )

