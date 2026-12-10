"""Shared helpers, verification, and publication utilities for QDC market sync."""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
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

