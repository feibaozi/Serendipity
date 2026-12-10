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


def _sync_identity_calendar(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "identity_calendar"
    rels = [
        "cn_governance/listing_identity/full/all.parquet",
        "trade_calendar/full/all.parquet",
    ]
    missing = [r for r in rels if not (source_root / r).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing required identity/calendar files: {missing}")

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
    id_tbl, info1 = _read_parquet_verified(
        source_root,
        rels[0],
        ["symbol", "code6", "name", "market", "listing_date", "listing_type", "ipo_record_status", "predecessor_symbols"],
        after_read_hook=after_read_hook,
    )
    file_infos.append(info1)

    cal_tbl, info2 = _read_parquet_verified(
        source_root,
        rels[1],
        ["exchange", "cal_date", "is_open", "pretrade_date", "nexttrade_date", "confirmed"],
        after_read_hook=after_read_hook,
    )
    file_infos.append(info2)

    id_rows_map: dict[str, tuple[Any, ...]] = {}
    for sym, code6, name, market, ldate, ltype, ipo_status, preds in zip(
        id_tbl.column("symbol").to_pylist(),
        id_tbl.column("code6").to_pylist(),
        id_tbl.column("name").to_pylist(),
        id_tbl.column("market").to_pylist(),
        id_tbl.column("listing_date").to_pylist(),
        id_tbl.column("listing_type").to_pylist(),
        id_tbl.column("ipo_record_status").to_pylist(),
        id_tbl.column("predecessor_symbols").to_pylist(),
    ):
        iid = _clean_text(sym)
        c6 = _clean_text(code6)
        mkt = _clean_text(market)
        if not iid or not c6 or not mkt:
            continue
        is_a = 1 if _is_a_share_identity(mkt, c6, _clean_text(ltype)) else 0
        pred_json = canonical_json(preds) if preds is not None else None
        status = _clean_text(ltype) or _clean_text(ipo_status)
        id_rows_map[iid] = (iid, c6, mkt, _clean_text(name), _iso_day(ldate), status, is_a, pred_json)

    cal_rows_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None
    for exch, cdate, is_open, pre_d, next_d, conf in zip(
        cal_tbl.column("exchange").to_pylist(),
        cal_tbl.column("cal_date").to_pylist(),
        cal_tbl.column("is_open").to_pylist(),
        cal_tbl.column("pretrade_date").to_pylist(),
        cal_tbl.column("nexttrade_date").to_pylist(),
        cal_tbl.column("confirmed").to_pylist(),
    ):
        ex = _clean_text(exch)
        day = _iso_day(cdate)
        if not ex or not day:
            continue
        if min_day is None or day < min_day:
            min_day = day
        if max_day is None or day > max_day:
            max_day = day
        cal_rows_map[(ex, day)] = (
            ex,
            day,
            _clean_int_flag(is_open),
            _iso_day(pre_d),
            _iso_day(next_d),
            _clean_int_flag(conf),
        )

    id_rows = [id_rows_map[k] for k in sorted(id_rows_map)]
    cal_rows = [cal_rows_map[k] for k in sorted(cal_rows_map)]

    def _apply(pub_id: int) -> tuple[int, int, int]:
        i1, r1, u1 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="instrument_identity",
            key_cols=("instrument_id",),
            val_cols=("code6", "market", "name", "listing_date", "status", "is_a_share", "predecessor_json"),
            rows=id_rows,
        )
        i2, r2, u2 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="trade_calendar",
            key_cols=("exchange", "trade_day"),
            val_cols=("is_open", "pretrade_day", "nexttrade_day", "confirmed"),
            rows=cal_rows,
        )
        return i1 + i2, r1 + r2, u1 + u2

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Canonical instrument identity & exchange trade calendar",
        file_infos=file_infos,
        missing_files=[],
        skipped_rows=0,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )



def _sync_reference_events(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    symbol_filter: set[str] | None,
    src_to_id: Mapping[str, str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "reference_events"
    rels = [
        "cn_adj_factor/full/all.parquet",
        "cn_suspend/full/all.parquet",
        "cn_st/full/all.parquet",
    ]
    present = [r for r in rels if (source_root / r).is_file()]
    missing = [r for r in rels if r not in present]
    if not present:
        raise FileNotFoundError(f"Missing all reference_events files: {rels}")

    unchanged_parts, prev_pub = _check_domain_partitions_unchanged(conn, domain, scope, source_root, present)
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
            "files": len(present),
        }

    file_infos: list[dict[str, Any]] = []
    skipped = 0
    min_day: str | None = None
    max_day: str | None = None

    adj_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    if rels[0] in present:
        tbl, info = _read_parquet_verified(
            source_root, rels[0], ["symbol", "d", "hfq_factor"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for sym, eff_d, factor in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("d").to_pylist(),
            tbl.column("hfq_factor").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper(), str(sym or "").strip().upper())
            if not iid or (symbol_filter and iid not in symbol_filter):
                continue
            day = _iso_day(eff_d)
            val = _clean_float(factor)
            if not day or val is None or val <= 0:
                skipped += 1
                continue
            adj_map[(iid, day)] = (iid, day, val)
            if day != "1900-01-01":
                if min_day is None or day < min_day:
                    min_day = day
                if max_day is None or day > max_day:
                    max_day = day

    susp_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    if rels[1] in present:
        tbl, info = _read_parquet_verified(
            source_root, rels[1], ["ts_code", "suspend_date", "resume_date", "source"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for code, sdate, rdate, src in zip(
            tbl.column("ts_code").to_pylist(),
            tbl.column("suspend_date").to_pylist(),
            tbl.column("resume_date").to_pylist(),
            tbl.column("source").to_pylist(),
        ):
            raw = str(code or "").strip().upper()
            iid = src_to_id.get(raw)
            if not iid:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            sd = _iso_day(sdate)
            if not sd:
                skipped += 1
                continue
            rd = _iso_day(rdate)
            origin = _clean_text(src) or "unknown"
            susp_map[(iid, sd, origin)] = (iid, sd, origin, rd)
            if min_day is None or sd < min_day:
                min_day = sd
            if max_day is None or sd > max_day:
                max_day = sd

    st_map: dict[tuple[str, str, str], tuple[Any, ...]] = {}
    if rels[2] in present:
        tbl, info = _read_parquet_verified(
            source_root, rels[2], ["ts_code", "st_start", "st_end", "source"], after_read_hook=after_read_hook
        )
        file_infos.append(info)
        for code, sdate, edate, src in zip(
            tbl.column("ts_code").to_pylist(),
            tbl.column("st_start").to_pylist(),
            tbl.column("st_end").to_pylist(),
            tbl.column("source").to_pylist(),
        ):
            raw = str(code or "").strip().upper()
            iid = src_to_id.get(raw)
            if not iid:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            sd = _iso_day(sdate)
            if not sd:
                skipped += 1
                continue
            ed = _iso_day(edate)
            origin = _clean_text(src) or "unknown"
            st_map[(iid, sd, origin)] = (iid, sd, origin, ed)
            if min_day is None or sd < min_day:
                min_day = sd
            if max_day is None or sd > max_day:
                max_day = sd

    adj_rows = [adj_map[k] for k in sorted(adj_map)]
    susp_rows = [susp_map[k] for k in sorted(susp_map)]
    st_rows = [st_map[k] for k in sorted(st_map)]

    def _apply(pub_id: int) -> tuple[int, int, int]:
        i1, r1, u1 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_adj_factor",
            key_cols=("instrument_id", "effective_day"),
            val_cols=("hfq_factor",),
            rows=adj_rows,
        )
        i2, r2, u2 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_suspend",
            key_cols=("instrument_id", "start_day", "origin"),
            val_cols=("resume_day",),
            rows=susp_rows,
        )
        i3, r3, u3 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_st",
            key_cols=("instrument_id", "start_day", "origin"),
            val_cols=("end_day",),
            rows=st_rows,
        )
        return i1 + i2 + i3, r1 + r2 + r3, u1 + u2 + u3

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Adjustment factors, suspension & ST intervals",
        file_infos=file_infos,
        missing_files=missing,
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )

