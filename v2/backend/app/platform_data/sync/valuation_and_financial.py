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


def _sync_valuation_mainflow(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    symbol_filter: set[str] | None,
    src_to_id: Mapping[str, str],
    a_shares: set[str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "valuation_mainflow"
    val_rels = _list_monthly_parquets(source_root, "cn_valuation_1d/full", start_date, end_date)
    mf_rels = _list_monthly_parquets(source_root, "cn_mainflow_1d/full", start_date, end_date)
    all_rels = [*val_rels, *mf_rels]
    missing: list[str] = []
    if not val_rels:
        missing.append("cn_valuation_1d/full")
    if not mf_rels:
        missing.append("cn_mainflow_1d/full")
    if not all_rels:
        raise FileNotFoundError(f"No valuation/mainflow partitions found: {missing}")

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

    val_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    for rel in val_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            [
                "symbol",
                "trade_date",
                "close",
                "pe_ttm",
                "pb",
                "ps_ttm",
                "market_cap",
                "circulating_market_cap",
                "total_shares",
                "circulating_shares",
            ],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for sym, tdate, c, pe, pb, ps, mc, cmc, ts, cs in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("trade_date").to_pylist(),
            tbl.column("close").to_pylist(),
            tbl.column("pe_ttm").to_pylist(),
            tbl.column("pb").to_pylist(),
            tbl.column("ps_ttm").to_pylist(),
            tbl.column("market_cap").to_pylist(),
            tbl.column("circulating_market_cap").to_pylist(),
            tbl.column("total_shares").to_pylist(),
            tbl.column("circulating_shares").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper())
            if not iid or iid not in a_shares:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            day = _iso_day(tdate)
            if not day:
                skipped += 1
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            val_map[(iid, day)] = (
                iid,
                day,
                _clean_float(c),
                _clean_float(pe),
                _clean_float(pb),
                _clean_float(ps),
                _clean_float(mc),
                _clean_float(cmc),
                _clean_float(ts),
                _clean_float(cs),
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    mf_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    for rel in mf_rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            [
                "symbol",
                "trade_date",
                "today_main_net_inflow",
                "today_main_net_inflow_ratio",
                "today_mega_order_net_inflow",
                "today_mega_order_net_inflow_ratio",
                "today_large_order_net_inflow",
                "today_large_order_net_inflow_ratio",
            ],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for sym, tdate, m_amt, m_rat, mg_amt, mg_rat, l_amt, l_rat in zip(
            tbl.column("symbol").to_pylist(),
            tbl.column("trade_date").to_pylist(),
            tbl.column("today_main_net_inflow").to_pylist(),
            tbl.column("today_main_net_inflow_ratio").to_pylist(),
            tbl.column("today_mega_order_net_inflow").to_pylist(),
            tbl.column("today_mega_order_net_inflow_ratio").to_pylist(),
            tbl.column("today_large_order_net_inflow").to_pylist(),
            tbl.column("today_large_order_net_inflow_ratio").to_pylist(),
        ):
            iid = src_to_id.get(str(sym or "").strip().upper())
            if not iid or iid not in a_shares:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            day = _iso_day(tdate)
            if not day:
                skipped += 1
                continue
            if start_date and day < start_date:
                continue
            if end_date and day > end_date:
                continue
            ma = _clean_float(m_amt)
            mga = _clean_float(mg_amt)
            la = _clean_float(l_amt)
            # Source inflows are in 万元 -> multiply by 10,000 for yuan
            mf_map[(iid, day)] = (
                iid,
                day,
                ma * 10000.0 if ma is not None else None,
                _clean_float(m_rat),
                mga * 10000.0 if mga is not None else None,
                _clean_float(mg_rat),
                la * 10000.0 if la is not None else None,
                _clean_float(l_rat),
            )
            if min_day is None or day < min_day:
                min_day = day
            if max_day is None or day > max_day:
                max_day = day

    val_rows = [val_map[k] for k in sorted(val_map)]
    mf_rows = [mf_map[k] for k in sorted(mf_map)]
    bounds = (min_day, max_day) if (min_day and max_day) else None

    def _apply(pub_id: int) -> tuple[int, int, int]:
        i1, r1, u1 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_valuation_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=(
                "close",
                "pe_ttm",
                "pb",
                "ps_ttm",
                "market_cap",
                "circulating_market_cap",
                "total_shares",
                "circulating_shares",
            ),
            rows=val_rows,
            day_col="trade_day",
            day_bounds=bounds,
        )
        i2, r2, u2 = append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_mainflow_daily",
            key_cols=("instrument_id", "trade_day"),
            val_cols=(
                "main_net_amount",
                "main_net_ratio",
                "mega_net_amount",
                "mega_net_ratio",
                "large_net_amount",
                "large_net_ratio",
            ),
            rows=mf_rows,
            day_col="trade_day",
            day_bounds=bounds,
        )
        return i1 + i2, r1 + r2, u1 + u2

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="A-share daily valuation & main order flow (B-shares rejected, yuan / %)",
        file_infos=file_infos,
        missing_files=missing,
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )



def _sync_financial_current(
    conn: sqlite3.Connection,
    source_root: Path,
    scope: str,
    start_date: str | None,
    end_date: str | None,
    symbol_filter: set[str] | None,
    by_id: Mapping[str, Mapping[str, Any]],
    src_to_id: Mapping[str, str],
    after_read_hook: Callable[[str, Path], None] | None,
) -> dict[str, Any]:
    domain = "financial_current"
    rels = _list_monthly_parquets(source_root, "cn_financial_indicator/full", start_date, end_date)
    if not rels:
        raise FileNotFoundError("No cn_financial_indicator partitions found")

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
    rows_map: dict[tuple[str, str], tuple[Any, ...]] = {}
    min_day: str | None = None
    max_day: str | None = None
    skipped = 0

    for rel in rels:
        tbl, info = _read_parquet_verified(
            source_root,
            rel,
            [
                "SECUCODE",
                "REPORT_DATE",
                "REPORT_TYPE",
                "NOTICE_DATE",
                "UPDATE_DATE",
                "CURRENCY",
                "XSMLL",
                "XSJLL",
                "ZCFZL",
                "TOTALOPERATEREVETZ",
                "PARENTNETPROFITTZ",
                "ROEJQ",
            ],
            after_read_hook=after_read_hook,
        )
        file_infos.append(info)
        for secucode, rdate, rtype, ndate, udate, curr, gm, nm, da, rev_yoy, np_yoy, roe in zip(
            tbl.column("SECUCODE").to_pylist(),
            tbl.column("REPORT_DATE").to_pylist(),
            tbl.column("REPORT_TYPE").to_pylist(),
            tbl.column("NOTICE_DATE").to_pylist(),
            tbl.column("UPDATE_DATE").to_pylist(),
            tbl.column("CURRENCY").to_pylist(),
            tbl.column("XSMLL").to_pylist(),
            tbl.column("XSJLL").to_pylist(),
            tbl.column("ZCFZL").to_pylist(),
            tbl.column("TOTALOPERATEREVETZ").to_pylist(),
            tbl.column("PARENTNETPROFITTZ").to_pylist(),
            tbl.column("ROEJQ").to_pylist(),
        ):
            sc = _clean_text(secucode)
            if not sc:
                skipped += 1
                continue
            sc_upper = sc.upper()
            # Explicitly exclude .NQ (NEEQ) and require .SH/.SZ/.BJ matched in listing_identity
            if not sc_upper.endswith((".SH", ".SZ", ".BJ")):
                skipped += 1
                continue
            iid = src_to_id.get(sc_upper)
            if not iid:
                skipped += 1
                continue
            if symbol_filter and iid not in symbol_filter:
                continue
            period = _iso_day(rdate)
            if not period:
                skipped += 1
                continue
            listing = by_id[iid].get("listing_date")
            listed_at = (1 if period >= listing else 0) if listing else None
            rows_map[(iid, period)] = (
                iid,
                period,
                _clean_text(rtype),
                _iso_day(ndate),
                _iso_day(udate),
                _clean_text(curr),
                listed_at,
                _clean_float(gm),
                _clean_float(nm),
                _clean_float(da),
                _clean_float(rev_yoy),
                _clean_float(np_yoy),
                _clean_float(roe),
            )
            if min_day is None or period < min_day:
                min_day = period
            if max_day is None or period > max_day:
                max_day = period

    rows = [rows_map[k] for k in sorted(rows_map)]

    def _apply(pub_id: int) -> tuple[int, int, int]:
        return append_table_revisions(
            conn,
            publication_id=pub_id,
            table="stock_financial_current",
            key_cols=("instrument_id", "report_period"),
            val_cols=(
                "report_type",
                "notice_date",
                "update_date",
                "currency",
                "listed_at_report_date",
                "sales_gross_margin_pct",
                "sales_net_margin_pct",
                "debt_to_assets_pct",
                "total_operating_revenue_yoy_pct",
                "parent_netprofit_yoy_pct",
                "weighted_roe_pct",
            ),
            rows=rows,
        )

    return _finalize_publication(
        conn,
        domain=domain,
        scope=scope,
        purpose="Current financial indicator revisions (.SH/.SZ/.BJ matched, .NQ excluded)",
        file_infos=file_infos,
        missing_files=[],
        skipped_rows=skipped,
        source_min_day=min_day,
        source_max_day=max_day,
        apply_tables=_apply,
    )

