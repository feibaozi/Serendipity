"""Unified incremental QDC -> qdc_market.sqlite sync orchestrator (qdc_platform_sync).

Reads D:/数据/QDCData strictly read-only, double-checks (size, mtime_ns, SHA-256)
before and after reading each partition, skips unchanged partitions idempotently,
isolates per-domain failures, and writes append-only revisions in short transactions.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any, Callable, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict

from app.db.connection import get_market_db_path
from app.platform_data.market_store import (
    DOMAINS,
    append_table_revisions,
    canonical_json,
    connect_rw,
    hash_member_set,
    initialize_market_store,
    upsert_product_pointer,
)


SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")


def default_qdc_root() -> Path:
    configured = (os.environ.get("SERENDIPITY_QDC_ROOT") or "").strip()
    return Path(configured or "D:/数据/QDCData").resolve()


class QdcMarketSyncSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_root: Path | None = None
    store_path: Path | None = None
    domains: list[str] | None = None
    start_date: str | None = None
    end_date: str | None = None
    symbols: list[str] | None = None


def _iso_day(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return datetime.fromisoformat(text).date().isoformat()


def _clean_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Boolean not allowed for numeric field: {value!r}")
    num = float(value)
    if not math.isfinite(num):
        return None
    return num


def _clean_nonneg_float(value: Any, field_name: str) -> float | None:
    num = _clean_float(value)
    if num is not None and num < 0:
        raise ValueError(f"Negative value for {field_name}: {num}")
    return num


def _clean_int_flag(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return 1 if int(value) != 0 else 0
    text = str(value).strip().lower()
    if text in {"1", "true", "yes"}:
        return 1
    if text in {"0", "false", "no"}:
        return 0
    return None


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _ts_ms_to_shanghai_day(ts_ms: int, cache: dict[int, str]) -> str:
    cached = cache.get(ts_ms)
    if cached is not None:
        return cached
    day = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone(SHANGHAI_TZ).strftime("%Y-%m-%d")
    cache[ts_ms] = day
    return day


def _checked_source_file(source_root: Path, relative: str) -> Path:
    path = source_root / relative
    if path.is_symlink():
        raise ValueError(f"Symlink rejected in QDC source: {relative}")
    resolved = path.resolve()
    if not resolved.is_relative_to(source_root):
        raise ValueError(f"Source file escapes QDC root: {relative}")
    return resolved


def _stat_and_hash(path: Path) -> tuple[int, int, str]:
    st = path.stat()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return st.st_size, st.st_mtime_ns, digest


def _read_parquet_verified(
    source_root: Path,
    relative: str,
    columns: Sequence[str] | None = None,
    *,
    after_read_hook: Callable[[str, Path], None] | None = None,
) -> tuple[pa.Table, dict[str, Any]]:
    path = _checked_source_file(source_root, relative)
    if not path.is_file():
        raise FileNotFoundError(f"Missing QDC parquet file: {relative}")
    size_before, mtime_before, sha_before = _stat_and_hash(path)
    try:
        table = pq.read_table(path, columns=list(columns) if columns else None)
    except (pa.ArrowException, OSError, ValueError) as exc:
        raise RuntimeError(f"Corrupt or incomplete parquet partition {relative}: {exc}") from exc
    if after_read_hook is not None:
        after_read_hook(relative, path)
    size_after, mtime_after, sha_after = _stat_and_hash(path)
    if (size_before, mtime_before, sha_before) != (size_after, mtime_after, sha_after):
        raise RuntimeError(f"Source partition changed during read (in-flight write): {relative}")
    info = {
        "relative_path": relative,
        "file_size": size_after,
        "mtime_ns": mtime_after,
        "sha256": sha_after,
        "num_rows": table.num_rows,
    }
    return table, info


def _list_monthly_parquets(
    source_root: Path,
    rel_dir: str,
    start_date: str | None,
    end_date: str | None,
) -> list[str]:
    folder = source_root / rel_dir
    if not folder.is_dir():
        return []
    start_m = start_date[:7] if start_date else None
    end_m = end_date[:7] if end_date else None
    out: list[str] = []
    for p in sorted(folder.glob("*.parquet")):
        stem = p.stem
        if stem == "all":
            out.append(p.relative_to(source_root).as_posix())
            continue
        if len(stem) == 7 and stem[4] == "-":
            if start_m and stem < start_m:
                continue
            if end_m and stem > end_m:
                continue
            out.append(p.relative_to(source_root).as_posix())
    return out


def _scope_key(start_date: str | None, end_date: str | None, symbols: set[str] | None) -> str:
    payload = {
        "start_date": start_date,
        "end_date": end_date,
        "symbols": sorted(symbols) if symbols else None,
    }
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()[:24]


def _check_domain_partitions_unchanged(
    conn: sqlite3.Connection,
    domain: str,
    scope: str,
    source_root: Path,
    relative_paths: Sequence[str],
) -> tuple[bool, int | None]:
    if not relative_paths:
        return False, None
    stored_rows = conn.execute(
        """
        SELECT relative_path, file_size, mtime_ns, sha256, publication_id
        FROM sync_partition_state
        WHERE domain=? AND scope_key=?
        """,
        (domain, scope),
    ).fetchall()
    if len(stored_rows) != len(relative_paths):
        return False, None
    stored = {r["relative_path"]: r for r in stored_rows}
    pub_id: int | None = None
    for rel in relative_paths:
        rec = stored.get(rel)
        if rec is None:
            return False, None
        path = _checked_source_file(source_root, rel)
        if not path.is_file():
            return False, None
        size, mtime_ns, sha = _stat_and_hash(path)
        if (size, mtime_ns, sha) != (rec["file_size"], rec["mtime_ns"], rec["sha256"]):
            return False, None
        pub_id = int(rec["publication_id"])
    return True, pub_id


def _record_partition_states(
    conn: sqlite3.Connection,
    domain: str,
    scope: str,
    publication_id: int,
    file_infos: Sequence[Mapping[str, Any]],
) -> None:
    conn.execute(
        "DELETE FROM sync_partition_state WHERE domain=? AND scope_key=?",
        (domain, scope),
    )
    conn.executemany(
        """
        INSERT INTO sync_partition_state (
            domain, scope_key, relative_path, file_size, mtime_ns, sha256, publication_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                domain,
                scope,
                info["relative_path"],
                info["file_size"],
                info["mtime_ns"],
                info["sha256"],
                publication_id,
            )
            for info in file_infos
        ],
    )


def _load_identity_maps(conn: sqlite3.Connection) -> tuple[dict[str, dict[str, Any]], dict[str, str], set[str]]:
    """Return (by_instrument_id, source_code_to_instrument_id, a_share_instrument_ids)."""
    rows = conn.execute(
        """
        SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
        FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
            FROM instrument_identity
        ) WHERE rn = 1
        """
    ).fetchall()
    by_id: dict[str, dict[str, Any]] = {}
    src_to_id: dict[str, str] = {}
    a_shares: set[str] = set()
    for r in rows:
        item = dict(r)
        iid = item["instrument_id"]
        by_id[iid] = item
        src_to_id[f"{item['code6']}.{item['market']}"] = iid
        src_to_id[iid] = iid
        if item["is_a_share"] == 1:
            a_shares.add(iid)
    return by_id, src_to_id, a_shares


def _resolve_symbol_filter(
    raw_symbols: Sequence[str] | None,
    src_to_id: Mapping[str, str],
) -> set[str] | None:
    if not raw_symbols:
        return None
    resolved: set[str] = set()
    for s in raw_symbols:
        key = s.strip().upper()
        if not key:
            continue
        resolved.add(src_to_id.get(key, key))
    return resolved or None


def _is_a_share_identity(market: str, code6: str, listing_type: str | None) -> bool:
    if listing_type == "b_share":
        return False
    if market == "SH":
        return code6.startswith("6")
    if market == "SZ":
        return code6.startswith(("0", "3"))
    if market == "BJ":
        return True
    return False


def _finalize_publication(
    conn: sqlite3.Connection,
    *,
    domain: str,
    scope: str,
    purpose: str,
    file_infos: Sequence[Mapping[str, Any]],
    missing_files: Sequence[str],
    skipped_rows: int,
    source_min_day: str | None,
    source_max_day: str | None,
    apply_tables: Callable[[int], tuple[int, int, int]],
) -> dict[str, Any]:
    file_sig = [
        {"path": f["relative_path"], "sha256": f["sha256"], "size": f["file_size"]}
        for f in sorted(file_infos, key=lambda x: x["relative_path"])
    ]
    fingerprint = hashlib.sha256(
        canonical_json({"domain": domain, "scope": scope, "files": file_sig}).encode("utf-8")
    ).hexdigest()
    batch_key = f"{domain}:{scope}:{fingerprint[:16]}"

    existing_pub = conn.execute(
        "SELECT * FROM dataset_publication WHERE batch_key=?", (batch_key,)
    ).fetchone()
    if existing_pub is not None:
        pub_id = int(existing_pub["id"])
        _record_partition_states(conn, domain, scope, pub_id, file_infos)
        upsert_product_pointer(
            conn,
            product_id=f"qdc.{domain}",
            domain=domain,
            purpose=purpose,
            definition={"scope": scope, "domain": domain},
            publication_id=pub_id,
        )
        return {
            "status": "unchanged",
            "reused": True,
            "publication_id": pub_id,
            "platform_updated_at": existing_pub["published_at"],
            "source_min_day": existing_pub["source_min_day"],
            "source_max_day": existing_pub["source_max_day"],
            "inserted": 0,
            "revised": 0,
            "unchanged": existing_pub["inserted"] + existing_pub["revised"] + existing_pub["unchanged"],
            "missing_files": list(missing_files),
            "skipped_rows": skipped_rows,
            "files": len(file_infos),
        }

    manifest = {
        "domain": domain,
        "scope": scope,
        "files": list(file_infos),
        "missing_files": list(missing_files),
        "skipped_rows": skipped_rows,
    }
    cursor = conn.execute(
        """
        INSERT INTO dataset_publication (
            domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day,
            inserted, revised, unchanged
        ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0)
        """,
        (domain, batch_key, fingerprint, canonical_json(manifest), source_min_day, source_max_day),
    )
    pub_id = int(cursor.lastrowid)
    inserted, revised, unchanged = apply_tables(pub_id)
    conn.execute(
        "UPDATE dataset_publication SET inserted=?, revised=?, unchanged=? WHERE id=?",
        (inserted, revised, unchanged, pub_id),
    )
    if inserted + revised > 0:
        conn.execute(
            "INSERT OR IGNORE INTO consumer_pending (domain, publication_id) VALUES (?, ?)",
            (domain, pub_id),
        )
    upsert_product_pointer(
        conn,
        product_id=f"qdc.{domain}",
        domain=domain,
        purpose=purpose,
        definition={"scope": scope, "domain": domain},
        publication_id=pub_id,
    )
    _record_partition_states(conn, domain, scope, pub_id, file_infos)
    published_at = conn.execute(
        "SELECT published_at FROM dataset_publication WHERE id=?", (pub_id,)
    ).fetchone()[0]
    return {
        "status": "published" if (inserted + revised) > 0 else "unchanged",
        "reused": False,
        "publication_id": pub_id,
        "platform_updated_at": published_at,
        "source_min_day": source_min_day,
        "source_max_day": source_max_day,
        "inserted": inserted,
        "revised": revised,
        "unchanged": unchanged,
        "missing_files": list(missing_files),
        "skipped_rows": skipped_rows,
        "files": len(file_infos),
    }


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
