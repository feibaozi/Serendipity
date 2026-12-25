"""Online WAL-safe personal digital asset cold-backup engine (SOP 23 Package O0).

Packages ``serendipity_app.sqlite`` (via ``sqlite3.Connection.backup()`` with
``PRAGMA quick_check`` verification) together with personal YAML/JSON config
assets (``config/domains/*.yaml``, ``config/chains/*.json``,
``config/llm_routing.yaml``) into a SHA-256 manifested ZIP archive under
``D:/数据/SerendipityDATAbase/backups/`` (overridable via
``SERENDIPITY_BACKUP_DIR`` or explicit parameter for isolated testing).

Strict safety red lines:
- NEVER packages ``.env`` / ``.env.*`` secrets or ``qdc_market.sqlite``.
- NEVER writes into ``D:/个人知识库`` or ``D:/数据/QDCData``.
- ``list_personal_backups()`` is strictly read-only (``writes_performed=False``).
- Zero LLM calls (``llm_calls=0``).
- Automatic rotation retains only the latest ``MAX_PERSONAL_BACKUPS = 10`` archives.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
import zipfile
from zoneinfo import ZoneInfo

from app.db import connection as db_connection

MAX_PERSONAL_BACKUPS = 10
DEFAULT_BACKUP_DIR = Path("D:/数据/SerendipityDATAbase/backups")
FORBIDDEN_BACKUP_ROOTS: tuple[Path, ...] = (
    Path("D:/个人知识库"),
    Path("D:/数据/QDCData"),
)
ARCHIVE_PREFIX = "personal-assets-"
ARCHIVE_SUFFIX = ".zip"
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

CORE_ASSET_TABLES: tuple[tuple[str, str], ...] = (
    ("user_watchlist_item_v1", "自选池"),
    ("user_compare_preset_v1", "多标的对比方案"),
    ("user_chart_drawing_v1", "图表画线标注"),
    ("research_event_v2", "研究事件"),
    ("quant_paper_portfolio_v1", "模拟盘"),
    ("matching_network_snapshot_v2", "图谱版本"),
    ("news_navigation_job_v2", "新闻导航"),
    ("news_screening_run_v2", "新闻筛选"),
    ("quant_factor_v1", "量化因子"),
    ("standard_object_v2", "标准对象"),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_same_or_subpath(candidate: Path, parent: Path) -> bool:
    try:
        cand_res = candidate.resolve()
        parent_res = parent.resolve()
        return cand_res == parent_res or cand_res.is_relative_to(parent_res)
    except OSError:
        return False


def resolve_backup_dir(backup_dir: str | Path | None = None) -> Path:
    """Resolve and validate the target backup directory (rejects forbidden roots)."""
    if backup_dir is not None:
        target = Path(backup_dir).resolve()
    else:
        env_dir = (os.environ.get("SERENDIPITY_BACKUP_DIR") or "").strip()
        target = Path(env_dir).resolve() if env_dir else DEFAULT_BACKUP_DIR.resolve()

    for forbidden in FORBIDDEN_BACKUP_ROOTS:
        if _is_same_or_subpath(target, forbidden):
            raise ValueError(f"Forbidden backup directory inside protected root: {forbidden}")
    return target


def _is_forbidden_archive_member(arcname: str) -> bool:
    """Return True if an archive member name is forbidden (.env secrets or qdc_market.sqlite)."""
    norm = arcname.replace("\\", "/").strip().lower()
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return True
    basename = parts[-1]
    if basename == ".env" or basename.startswith(".env."):
        return True
    if basename.startswith("qdc_market.sqlite"):
        return True
    return False


_ARCHIVE_SHA256_CACHE: dict[tuple[str, int, int], str] = {}


def _sha256_file(path: Path) -> str:
    st = path.stat()
    key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    cached = _ARCHIVE_SHA256_CACHE.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    if len(_ARCHIVE_SHA256_CACHE) > 64:
        _ARCHIVE_SHA256_CACHE.clear()
    _ARCHIVE_SHA256_CACHE[key] = digest
    return digest


def _collect_config_files(project_root: Path) -> list[tuple[Path, str]]:
    """Collect whitelisted personal config files (strictly excludes .env)."""
    items: list[tuple[Path, str]] = []
    config_root = project_root / "config"

    domains_dir = config_root / "domains"
    if domains_dir.is_dir():
        for p in sorted(domains_dir.glob("*.yaml")):
            if p.is_file():
                items.append((p, f"config/domains/{p.name}"))

    chains_dir = config_root / "chains"
    if chains_dir.is_dir():
        for p in sorted(chains_dir.glob("*.json")):
            if p.is_file():
                items.append((p, f"config/chains/{p.name}"))

    llm_routing = config_root / "llm_routing.yaml"
    if llm_routing.is_file():
        items.append((llm_routing, "config/llm_routing.yaml"))

    for _path, arcname in items:
        if _is_forbidden_archive_member(arcname):
            raise ValueError(f"Refusing to archive forbidden member: {arcname}")
    return items


def _backup_sqlite_online(src_db_path: Path, dst_db_path: Path) -> tuple[str, dict[str, int | None]]:
    """Create a WAL-safe online snapshot using sqlite3.Connection.backup() and run quick_check."""
    src_conn = sqlite3.connect(str(src_db_path), timeout=30.0)
    try:
        src_conn.execute("PRAGMA query_only=ON")
        dst_conn = sqlite3.connect(str(dst_db_path), timeout=30.0)
        try:
            src_conn.backup(dst_conn)
            dst_conn.commit()

            qc_rows = dst_conn.execute("PRAGMA quick_check").fetchall()
            qc_values = [str(r[0]) for r in qc_rows]
            quick_check = "ok" if qc_values == ["ok"] else "; ".join(qc_values)

            table_counts: dict[str, int | None] = {}
            existing_tables = {
                str(r[0])
                for r in dst_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            for tbl, _label in CORE_ASSET_TABLES:
                if tbl in existing_tables:
                    row = dst_conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()
                    table_counts[tbl] = int(row[0]) if row else 0
                else:
                    table_counts[tbl] = None
            return quick_check, table_counts
        finally:
            dst_conn.close()
    finally:
        src_conn.close()


def _build_archive_name(target_dir: Path, timestamp: datetime | None = None) -> str:
    ts = timestamp if timestamp is not None else datetime.now(timezone.utc).astimezone(SHANGHAI_TZ)
    base = f"{ARCHIVE_PREFIX}{ts.strftime('%Y%m%d-%H%M%S')}"
    candidate = f"{base}{ARCHIVE_SUFFIX}"
    if not (target_dir / candidate).exists():
        return candidate
    for seq in range(1, 100):
        alt = f"{base}-{seq:02d}{ARCHIVE_SUFFIX}"
        if not (target_dir / alt).exists():
            return alt
    raise RuntimeError(f"Unable to allocate unique backup archive name for {base}")


def _rotate_backups(target_dir: Path, max_backups: int) -> list[str]:
    keep = max(1, int(max_backups))
    archives = sorted(
        (
            p
            for p in target_dir.glob(f"{ARCHIVE_PREFIX}*{ARCHIVE_SUFFIX}")
            if p.is_file()
        ),
        key=lambda p: (p.name, p.stat().st_mtime_ns),
        reverse=True,
    )
    pruned: list[str] = []
    for old_archive in archives[keep:]:
        try:
            old_archive.unlink()
            pruned.append(old_archive.name)
        except OSError:
            continue
    return pruned


def _inspect_archive_summary(archive_path: Path) -> dict[str, Any]:
    size_bytes = archive_path.stat().st_size
    archive_sha256 = _sha256_file(archive_path)
    manifest: dict[str, Any] = {}
    contains_env = False
    member_count = 0
    valid_zip = True

    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            names = zf.namelist()
            member_count = len(names)
            contains_env = any(_is_forbidden_archive_member(n) for n in names)
            if "manifest.json" in names:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    except (zipfile.BadZipFile, json.JSONDecodeError, OSError):
        valid_zip = False

    return {
        "archive_name": archive_path.name,
        "archive_path": str(archive_path),
        "size_bytes": size_bytes,
        "archive_sha256": archive_sha256,
        "created_at": manifest.get("created_at"),
        "sqlite_quick_check": manifest.get("sqlite_quick_check"),
        "table_row_counts": manifest.get("table_row_counts") or {},
        "file_count": int(manifest.get("total_files") or max(0, member_count - (1 if manifest else 0))),
        "total_uncompressed_bytes": int(manifest.get("total_uncompressed_bytes") or 0),
        "contains_env": contains_env,
        "valid_zip": valid_zip,
    }


def list_personal_backups(
    *,
    backup_dir: str | Path | None = None,
    max_backups: int = MAX_PERSONAL_BACKUPS,
) -> dict[str, Any]:
    """Strictly read-only listing of personal backup archives (writes_performed=False, llm_calls=0)."""
    target_dir = resolve_backup_dir(backup_dir)
    if not target_dir.is_dir():
        return {
            "backup_dir": str(target_dir),
            "directory_exists": False,
            "max_backups": max(1, int(max_backups)),
            "count": 0,
            "latest_archive": None,
            "items": [],
            "writes_performed": False,
            "llm_calls": 0,
            "as_of": _utc_now_iso(),
        }

    archives = sorted(
        (
            p
            for p in target_dir.glob(f"{ARCHIVE_PREFIX}*{ARCHIVE_SUFFIX}")
            if p.is_file()
        ),
        key=lambda p: (p.name, p.stat().st_mtime_ns),
        reverse=True,
    )
    items = [_inspect_archive_summary(p) for p in archives]
    return {
        "backup_dir": str(target_dir),
        "directory_exists": True,
        "max_backups": max(1, int(max_backups)),
        "count": len(items),
        "latest_archive": items[0] if items else None,
        "items": items,
        "writes_performed": False,
        "llm_calls": 0,
        "as_of": _utc_now_iso(),
    }


def create_personal_backup(
    *,
    backup_dir: str | Path | None = None,
    app_db_path: str | Path | None = None,
    project_root: str | Path | None = None,
    max_backups: int = MAX_PERSONAL_BACKUPS,
    timestamp: datetime | None = None,
) -> dict[str, Any]:
    """Create an online WAL-safe ZIP snapshot of personal digital assets (llm_calls=0)."""
    target_dir = resolve_backup_dir(backup_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    resolved_app_db = (
        Path(app_db_path).resolve() if app_db_path is not None else db_connection.get_v2_db_path().resolve()
    )
    resolved_root = (
        Path(project_root).resolve() if project_root is not None else db_connection.get_project_root().resolve()
    )

    archive_name = _build_archive_name(target_dir, timestamp=timestamp)
    archive_path = target_dir / archive_name
    tmp_zip_path = target_dir / f".{archive_name}.tmp"

    file_entries: list[dict[str, Any]] = []
    sqlite_quick_check = "skipped_missing_db"
    table_row_counts: dict[str, int | None] = {tbl: None for tbl, _ in CORE_ASSET_TABLES}

    with tempfile.TemporaryDirectory(prefix="serendipity-backup-") as tmp_stage:
        stage_dir = Path(tmp_stage)
        staged_files: list[tuple[Path, str]] = []

        if resolved_app_db.is_file():
            snapshot_db = stage_dir / "serendipity_app.sqlite"
            sqlite_quick_check, table_row_counts = _backup_sqlite_online(resolved_app_db, snapshot_db)
            if sqlite_quick_check != "ok":
                raise RuntimeError(f"SQLite backup integrity check failed: {sqlite_quick_check}")
            staged_files.append((snapshot_db, "db/serendipity_app.sqlite"))

        staged_files.extend(_collect_config_files(resolved_root))

        total_uncompressed = 0
        for src_path, arcname in staged_files:
            if _is_forbidden_archive_member(arcname):
                raise ValueError(f"Refusing to package forbidden file: {arcname}")
            size = src_path.stat().st_size
            digest = _sha256_file(src_path)
            total_uncompressed += size
            file_entries.append(
                {
                    "arcname": arcname,
                    "size_bytes": size,
                    "sha256": digest,
                }
            )

        manifest: dict[str, Any] = {
            "schema_version": "personal_backup_v1",
            "archive_name": archive_name,
            "created_at": _utc_now_iso(),
            "sqlite_quick_check": sqlite_quick_check,
            "table_row_counts": table_row_counts,
            "table_labels": {tbl: label for tbl, label in CORE_ASSET_TABLES},
            "excluded_patterns": [
                ".env",
                ".env.*",
                "qdc_market.sqlite",
                "D:/个人知识库",
                "D:/数据/QDCData",
            ],
            "total_files": len(file_entries),
            "total_uncompressed_bytes": total_uncompressed,
            "files": file_entries,
        }

        try:
            with zipfile.ZipFile(tmp_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for src_path, arcname in staged_files:
                    zf.write(src_path, arcname=arcname)
                zf.writestr(
                    "manifest.json",
                    json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
                )
            os.replace(tmp_zip_path, archive_path)
        except Exception:
            if tmp_zip_path.exists():
                try:
                    tmp_zip_path.unlink()
                except OSError:
                    pass
            raise

    pruned_archives = _rotate_backups(target_dir, max_backups=max_backups)
    archive_size = archive_path.stat().st_size
    archive_sha256 = _sha256_file(archive_path)
    retained = list(target_dir.glob(f"{ARCHIVE_PREFIX}*{ARCHIVE_SUFFIX}"))

    return {
        "archive_name": archive_name,
        "archive_path": str(archive_path),
        "backup_dir": str(target_dir),
        "size_bytes": archive_size,
        "archive_sha256": archive_sha256,
        "sqlite_quick_check": sqlite_quick_check,
        "contains_env": False,
        "manifest": manifest,
        "pruned_archives": pruned_archives,
        "retained_count": len(retained),
        "max_backups": max(1, int(max_backups)),
        "llm_calls": 0,
    }


__all__ = [
    "CORE_ASSET_TABLES",
    "DEFAULT_BACKUP_DIR",
    "MAX_PERSONAL_BACKUPS",
    "create_personal_backup",
    "list_personal_backups",
    "resolve_backup_dir",
]
