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


def _sync_overseas_macro(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "overseas_macro"
    fixed_rels = [
        "global_index_1d/full/all.parquet",
        "us_futures_1d/full/all.parquet",
        "cmo_commodity/indices/full/all.parquet",
        "cmo_commodity/prices/full/all.parquet",
        "cn_macro_monthly/econ_indicator/full/all.parquet",
    ]
    present_fixed = [r for r in fixed_rels if (source_root / r).is_file()]
    missing = [r for r in fixed_rels if r not in present_fixed]
    ind_macro_rels = _list_monthly_parquets(source_root, "cn_macro_monthly/industry_indicator/full", start_date, end_date)
    all_rels = [*present_fixed, *ind_macro_rels]
    if not all_rels:
        raise FileNotFoundError(f"No overseas/macro partitions found: {fixed_rels}")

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
    rows_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None
    skipped = 0

    def _keep_day(day: str | None) -> bool:
        if not day:
            return False
        if start_date and day < start_date:
            return False
        if end_date and day > end_date:
            return False
        return True

    def _track(cat: str, sym: str, day: str, name: str | None, close: float | None, val: float | None, unit: str | None) -> None:
        nonlocal min_day, max_day
        rows_map[(cat, sym, day)] = (cat, sym, day, name, close, val, unit)
        if min_day is None or day < min_day:
            min_day = day
        if max_day is None or day > max_day:
            max_day = day

    if fixed_rels[0] in present_fixed:
        tbl, info = _read_parquet_verified(
            source_root, fixed_rels[0], ["ticker", "name", "date", "close"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for tkr, name, dt, close in zip(
            tbl.column("ticker").to_pylist(),
            tbl.column("name").to_pylist(),
            tbl.column("date").to_pylist(),
            tbl.column("close").to_pylist(),
        ):
            sym = _clean_text(tkr)
            day = _iso_day(dt)
            if not sym or not _keep_day(day):
                continue
            _track("global_index", sym, day, _clean_text(name), _clean_float(close), None, "index_points")

    if fixed_rels[1] in present_fixed:
        tbl, info = _read_parquet_verified(
            source_root, fixed_rels[1], ["ticker", "name", "category", "date", "close"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for tkr, name, cat, dt, close in zip(
            tbl.column("ticker").to_pylist(),
            tbl.column("name").to_pylist(),
            tbl.column("category").to_pylist(),
            tbl.column("date").to_pylist(),
            tbl.column("close").to_pylist(),
        ):
            sym = _clean_text(tkr)
            day = _iso_day(dt)
            if not sym or not _keep_day(day):
                continue
            _track("us_futures", sym, day, _clean_text(name), _clean_float(close), None, _clean_text(cat))

    if fixed_rels[2] in present_fixed:
        tbl, info = _read_parquet_verified(
            source_root, fixed_rels[2], ["month", "index_name", "value"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for m, iname, val in zip(
            tbl.column("month").to_pylist(),
            tbl.column("index_name").to_pylist(),
            tbl.column("value").to_pylist(),
        ):
            sym = _clean_text(iname)
            day = _iso_day(m)
            if not sym or not _keep_day(day):
                continue
            _track("cmo_index", sym, day, sym, None, _clean_float(val), "index")

    if fixed_rels[3] in present_fixed:
        tbl, info = _read_parquet_verified(
            source_root, fixed_rels[3], ["month", "commodity", "unit", "price"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for m, comm, unit, price in zip(
            tbl.column("month").to_pylist(),
            tbl.column("commodity").to_pylist(),
            tbl.column("unit").to_pylist(),
            tbl.column("price").to_pylist(),
        ):
            sym = _clean_text(comm)
            day = _iso_day(m)
            if not sym or not _keep_day(day):
                continue
            _track("cmo_price", sym, day, sym, None, _clean_float(price), _clean_text(unit))

    if fixed_rels[4] in present_fixed:
        tbl, info = _read_parquet_verified(
            source_root,
            fixed_rels[4],
            ["indicator", "sub_field", "ref_date", "period_kind", "value_abs", "value_yoy"],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for ind, sub, rdate, pkind, vabs, vyoy in zip(
            tbl.column("indicator").to_pylist(),
            tbl.column("sub_field").to_pylist(),
            tbl.column("ref_date").to_pylist(),
            tbl.column("period_kind").to_pylist(),
            tbl.column("value_abs").to_pylist(),
            tbl.column("value_yoy").to_pylist(),
        ):
            day = _iso_day(rdate)
            ind_s = _clean_text(ind)
            if not ind_s or not _keep_day(day):
                continue
            sub_s = _clean_text(sub) or ""
            pk_s = _clean_text(pkind) or ""
            sym = f"{ind_s}|{sub_s}|{pk_s}"
            val = _clean_float(vabs)
            if val is None:
                val = _clean_float(vyoy)
            _track("cn_macro_econ", sym, day, sub_s or ind_s, None, val, pk_s or None)

    for rel in ind_macro_rels:
        tbl, info = _read_parquet_verified(
            source_root, rel, ["indicator", "sub_field", "ref_date", "value", "src"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for ind, sub, rdate, val, src in zip(
            tbl.column("indicator").to_pylist(),
            tbl.column("sub_field").to_pylist(),
            tbl.column("ref_date").to_pylist(),
            tbl.column("value").to_pylist(),
            tbl.column("src").to_pylist(),
        ):
            day = _iso_day(rdate)
            ind_s = _clean_text(ind)
            if not ind_s or not _keep_day(day):
                continue
            sub_s = _clean_text(sub) or ""
            sym = f"{ind_s}|{sub_s}"
            _track("cn_macro_industry", sym, day, sub_s or ind_s, None, _clean_float(val), _clean_text(src))

    rows = [rows_map[k] for k in sorted(rows_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        return append_table_revisions(
            conn,
            publication_id=pub_id,
            table="overseas_market_daily",
            key_cols=("category", "symbol", "trade_day"),
            val_cols=("name", "close", "value", "unit"),
            rows=rows,
            day_col="trade_day",
            day_bounds=bounds,
        )

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Overseas global indices, US futures, CMO commodities & China macro indicators",
        file_infos=file_infos,
        missing_files=missing,
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )

