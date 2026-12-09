"""Normalize and persist Choice sector membership facts.

Choice is an independent source. Its rows use dedicated tables so existing
SW/THS consumers cannot accidentally count them in their default denominator.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.choice_sector_policy import (
    classify_choice_response,
    is_project_a_share_code,
    legacy_fact_status,
    normalize_choice_stock_code,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID

CHOICE_DATA_VERSION = "choice-sector-v1"
CHOICE_CATALOG_VERSION = "choice-sector-catalog-v2"
EXPECTED_CHOICE_SECTOR_COUNT = 893
_CHOICE_CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "choice_sector_catalog_20260910.json"


def _text(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def sector_type_for_choice_kind(kind: Any) -> str:
    return "industry" if _text(kind).startswith("industry") else "concept"


def choice_sector_name(record: dict[str, Any]) -> str:
    name = _text(record.get("board_name") or record.get("sector_name"))
    # The historical catalog contains replacement characters for a few names.
    # Keep those raw bytes in raw_json but do not expose mojibake as canonical UI text.
    if not name or "\ufffd" in name:
        return f"Choice板块 { _text(record.get('board_code')) }".strip()
    return name


def load_choice_sector_catalog(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Load and validate the project's fixed 893-board Choice catalog."""

    catalog_path = Path(path) if path is not None else _CHOICE_CATALOG_PATH
    try:
        payload = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Choice 板块目录不可用，请先完成目录探测") from exc
    records = payload.get("records")
    if not isinstance(records, list) or len(records) != EXPECTED_CHOICE_SECTOR_COUNT:
        actual_count = len(records) if isinstance(records, list) else 0
        raise ValueError(
            f"Choice 板块目录必须包含 {EXPECTED_CHOICE_SECTOR_COUNT} 条记录，当前为 {actual_count} 条"
        )
    if int(payload.get("record_count") or 0) != len(records):
        raise ValueError("Choice 板块目录 record_count 与 records 数量不一致")

    by_code: dict[str, dict[str, Any]] = {}
    for raw_record in records:
        if not isinstance(raw_record, dict):
            raise ValueError("Choice 板块目录包含非对象记录")
        record = dict(raw_record)
        code = _text(record.get("board_code"))
        kind = _text(record.get("kind"))
        if not re.fullmatch(r"\d{6}|\d{9}|\d{12}", code):
            raise ValueError(f"Choice 板块代码格式无效：{code or '<empty>'}")
        if code in by_code:
            raise ValueError(f"Choice 板块代码重复：{code}")
        if not _text(record.get("board_name")):
            raise ValueError(f"Choice 板块名称为空：{code}")
        if code.startswith("004"):
            expected_kind = {
                6: "industry_l1",
                9: "industry_l2",
                12: "industry_l3",
            }[len(code)]
            expected_parent = None if len(code) == 6 else code[:-3]
        elif code.startswith("007") and len(code) == 6:
            expected_kind = "concept_or_style"
            expected_parent = None
        else:
            raise ValueError(f"Choice 板块代码不在项目目录范围内：{code}")
        if kind != expected_kind:
            raise ValueError(f"Choice 板块类型不匹配：{code} 应为 {expected_kind}，实际为 {kind or '<empty>'}")
        actual_parent = _text(record.get("parent_code")) or None
        if actual_parent != expected_parent:
            raise ValueError(
                f"Choice 板块父级不匹配：{code} 应为 {expected_parent or '<empty>'}，实际为 {actual_parent or '<empty>'}"
            )
        by_code[code] = record

    for code, record in by_code.items():
        parent_code = _text(record.get("parent_code"))
        if parent_code and parent_code not in by_code:
            raise ValueError(f"Choice 板块父级不存在：{code} -> {parent_code}")
    return list(by_code.values())


def find_choice_sector_catalog_record(
    sector_code: str,
    *,
    sector_type: str,
) -> dict[str, Any] | None:
    """Return the canonical Choice name for one numeric sector code."""

    code = _text(sector_code)
    if not re.fullmatch(r"\d{4,12}", code):
        return None
    if sector_type not in {"industry", "concept"}:
        raise ValueError("sector_type must be industry or concept")
    for record in load_choice_sector_catalog():
        if _text(record.get("board_code")) != code:
            continue
        if sector_type_for_choice_kind(record.get("kind")) != sector_type:
            continue
        return {
            "board_code": code,
            "board_name": choice_sector_name(record),
            "kind": _text(record.get("kind")),
            "level": record.get("level"),
            "parent_code": _text(record.get("parent_code")) or None,
        }
    return None


def load_stock_master() -> dict[str, dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code, canonical_name FROM stock_master_v2"
        ).fetchall()
        return {str(row["stock_code"]): dict(row) for row in rows}
    finally:
        conn.close()


def reconcile_choice_sector_memberships(*, as_of_date: str, write: bool = False) -> dict[str, Any]:
    """Resolve captured positive codes once exact same-day identities arrive.

    Original observations remain immutable. Never infer members from industry
    names, a neighboring date, or the current stock directory.
    """
    target = date.fromisoformat(as_of_date).isoformat()
    captured_at = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        if write:
            conn.execute('BEGIN IMMEDIATE')
        observations = conn.execute(
            "SELECT o.* FROM choice_sector_observation_v2 o "
            "JOIN choice_sector_registry_v2 r ON r.sector_id=o.sector_id "
            "AND r.sector_code=o.sector_code AND r.sector_type=o.sector_type "
            "WHERE o.as_of_date=? AND o.source_status='ok' AND o.is_accounted=1 "
            "AND r.source_id=? ORDER BY o.sector_type,o.sector_code",
            (target, CHOICE_SECTOR_SOURCE_ID),
        ).fetchall()
        identities = {
            str(row['stock_code']) for row in conn.execute(
                "SELECT stock_code FROM stock_master_history_v2 WHERE as_of_date=? "
                "AND LOWER(quality_status) IN ('verified','passed') "
                "AND COALESCE(list_status,'') NOT IN ('D','d','delisted','delist') "
                "AND list_date<=as_of_date AND (delist_date IS NULL OR delist_date>as_of_date)",
                (target,),
            )
        }
        existing = {
            (row['sector_id'], row['stock_code']) for row in conn.execute(
                'SELECT sector_id,stock_code FROM choice_sector_membership_v2 WHERE as_of_date=?', (target,)
            )
        }
        records = []
        stocks = set()
        for row in observations:
            unmatched = json.loads(row['unmatched_codes_json'] or '[]')
            if not isinstance(unmatched, list) or any(not isinstance(code, str) for code in unmatched):
                raise ValueError('Choice unmatched code evidence must be a list of exact codes')
            for code in sorted(set(unmatched)):
                if (not re.fullmatch(r'\d{6}', code) or not is_project_a_share_code(code)
                        or code not in identities or (row['sector_id'], code) in existing):
                    continue
                raw = json.dumps({
                    'provider':'choice', 'mapping_resolution':'same_day_verified_identity',
                    'source_observation_id':row['observation_id'],
                    'source_observed_at':row['fetched_at'], 'source_run_id':row['source_run_id'],
                    'stock_code':code, 'as_of_date':target,
                }, ensure_ascii=False, sort_keys=True)
                records.append((row['sector_id'],row['sector_type'],row['sector_code'],code,target,
                    CHOICE_SECTOR_SOURCE_ID,row['source_run_id'],captured_at,CHOICE_DATA_VERSION,raw))
                existing.add((row['sector_id'], code))
                stocks.add(code)
        invalidated = 0
        if write and records:
            conn.executemany(
                "INSERT INTO choice_sector_membership_v2 "
                "(sector_id,sector_type,sector_code,stock_code,as_of_date,is_member,source_id,"
                "source_run_id,fetched_at,data_version,quality_status,raw_json) "
                "VALUES (?,?,?,?,?,1,?,?,?,?,'verified',?)", records,
            )
            # The metric writer skips existing rows. Invalidate only metrics
            # whose exact same-day member set changed, in this transaction.
            for sector_code in sorted({row[2] for row in records}):
                invalidated += conn.execute(
                    'DELETE FROM sector_daily_canonical_v2 '
                    'WHERE trade_date=? AND sector_code=? AND member_source_id=?',
                    (target, sector_code, CHOICE_SECTOR_SOURCE_ID),
                ).rowcount
        if write:
            conn.commit()
        return {'as_of_date':target, 'resolved_count':len(records), 'stock_codes':sorted(stocks),
            'inserted_count':len(records) if write else 0, 'invalidated_metric_count':invalidated,
            'writes_performed':bool(write and records)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def build_choice_sector_facts(
    catalog_record: dict[str, Any],
    *,
    trade_date: str,
    raw_members: list[Any],
    error_code: int = 0,
    error_message: str | None = None,
    stock_master: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build registry and membership facts from one Choice ``sector`` call.

    Choice returns alternating ``code, name`` values. Only codes in the local
    stock master and the project's A-share scope become usable membership facts.
    Empty/error responses are reported and produce no membership rows.
    """

    board_code = _text(catalog_record.get("board_code"))
    if not board_code:
        raise ValueError("Choice sector record requires board_code")
    if not re.fullmatch(r"\d{4,12}", trade_date.replace("-", "")):
        raise ValueError(f"Invalid trade_date: {trade_date!r}")
    normalized_date = (
        f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]}"
        if re.fullmatch(r"\d{8}", trade_date)
        else trade_date
    )
    master = stock_master or {}
    classification = classify_choice_response(
        raw_members=raw_members,
        error_code=error_code,
        error_message=error_message,
        stock_master=master,
    )
    values = list(raw_members or [])
    member_name_by_code = classification["member_name_by_code"]
    unmatched_codes = list(classification["unmatched_codes"])
    excluded_codes = list(classification["excluded_codes"])
    usable_codes = sorted(
        code
        for code in member_name_by_code
        if is_project_a_share_code(code) and code in master
    )
    sector_type = sector_type_for_choice_kind(catalog_record.get("kind"))
    sector_name = choice_sector_name(catalog_record)
    registry_record = {
        "sector_type": sector_type,
        "sector_code": board_code,
        "sector_name": sector_name,
        "aliases": [
            _text(catalog_record.get("board_name")),
            _text(catalog_record.get("parent_code")),
        ],
        "market": "CN_A_SHARE",
        "raw": {
            "provider": "choice",
            "catalog_record": catalog_record,
            "trade_date": normalized_date,
            "error_code": error_code,
            "error_message": error_message,
        },
    }
    membership_records = [
        {
            "sector_type": sector_type,
            "sector_code": board_code,
            "sector_name": sector_name,
            "stock_code": code,
            "as_of_date": normalized_date,
            "is_member": 1,
            "raw": {
                "provider": "choice",
                "choice_code": code,
                "choice_name": _text(member_name_by_code.get(code)),
                "catalog_record": catalog_record,
            },
        }
        for code in usable_codes
    ]
    status = legacy_fact_status(classification)
    return {
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "sector_type": sector_type,
        "sector_code": board_code,
        "sector_name": sector_name,
        "as_of_date": normalized_date,
        "status": status,
        "source_status": classification["source_status"],
        "observation_state": classification["observation_state"],
        "verification_required": classification["verification_required"],
        "verification_state": classification["verification_state"],
        "retryable": classification["retryable"],
        "mapping_status": classification["mapping_status"],
        "materialization_status": classification["materialization_status"],
        "error_code": int(error_code or 0),
        "error_message": error_message,
        "raw_member_count": len(values) // 2,
        "valid_code_count": classification["valid_code_count"],
        "unique_code_count": classification["unique_code_count"],
        "parsed_member_count": classification["parsed_member_count"],
        "eligible_member_count": classification["eligible_member_count"],
        "usable_member_count": len(usable_codes),
        "malformed_count": classification["malformed_count"],
        "duplicate_count": classification["duplicate_count"],
        "unmatched_codes": unmatched_codes,
        "excluded_codes": excluded_codes,
        "registry_record": registry_record,
        "membership_records": membership_records,
    }


def _choice_sector_id(sector_type: str, sector_code: str) -> str:
    return f"choice:{sector_type}:{sector_code}"


def persist_choice_sector_catalog(
    records: list[dict[str, Any]] | None = None,
    *,
    write: bool = False,
    captured_at: str | None = None,
) -> dict[str, Any]:
    """Register the complete fixed Choice catalog without member facts."""

    catalog_records = records if records is not None else load_choice_sector_catalog()
    if len(catalog_records) != EXPECTED_CHOICE_SECTOR_COUNT:
        raise ValueError(
            f"Choice 板块目录必须包含 {EXPECTED_CHOICE_SECTOR_COUNT} 条记录，当前为 {len(catalog_records)} 条"
        )
    captured = captured_at or datetime.now(timezone.utc).isoformat()
    registry_rows = []
    for record in catalog_records:
        sector_code = _text(record.get("board_code"))
        sector_type = sector_type_for_choice_kind(record.get("kind"))
        sector_name = choice_sector_name(record)
        registry_rows.append(
            (
                _choice_sector_id(sector_type, sector_code),
                sector_type,
                sector_code,
                sector_name,
                json.dumps([sector_name], ensure_ascii=False),
                "CN_A_SHARE",
                CHOICE_SECTOR_SOURCE_ID,
                captured,
                CHOICE_CATALOG_VERSION,
                "catalog_only",
                json.dumps({"provider": "choice", "catalog_record": record}, ensure_ascii=False),
                captured,
            )
        )
    result = {
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "catalog_version": CHOICE_CATALOG_VERSION,
        "catalog_count": len(registry_rows),
        "writes_performed": False,
        "status": "ready",
        "storage": "choice_sector_registry_v2",
    }
    if not write:
        return result
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sector_type, sector_code) DO UPDATE SET
                canonical_name=excluded.canonical_name,
                name_aliases_json=excluded.name_aliases_json,
                market=excluded.market,
                raw_json=excluded.raw_json,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                updated_at=excluded.updated_at
            """,
            registry_rows,
        )
        conn.commit()
        stored_count = int(
            conn.execute(
                "SELECT COUNT(*) AS count FROM choice_sector_registry_v2 WHERE source_id=?",
                (CHOICE_SECTOR_SOURCE_ID,),
            ).fetchone()["count"]
        )
    finally:
        conn.close()
    result.update(
        {
            "writes_performed": True,
            "status": "written",
            "stored_count": stored_count,
        }
    )
    return result


def persist_choice_sector_facts(
    facts: list[dict[str, Any]],
    *,
    write: bool = False,
    source_run_id: str | None = None,
    fetched_at: str | None = None,
    verification_overrides: dict[tuple[str, str], str] | None = None,
) -> dict[str, Any]:
    """Preview or write Choice facts into the dedicated Choice tables.

    The default is preview-only. Dedicated tables make cross-source codes
    valid and remove the need for an overwrite-prone collision workaround.
    """

    registry_records_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    membership_records: list[tuple[dict[str, Any], str]] = []
    for fact in facts:
        status = str(fact.get("status") or "")
        # A response-level mapping warning must not downgrade every valid
        # member row.  Keep the warning in choice_sector_observation_v2 and
        # mark only source-valid member facts as verified for strict readers.
        quality_status = "verified" if str(fact.get("source_status") or "") == "ok" else "partial"
        if status in {"verified", "partial", "empty"}:
            record = dict(fact["registry_record"])
            key = (_text(record.get("sector_type")), _text(record.get("sector_code")))
            registry_records_by_key[key] = record
        if status in {"verified", "partial"}:
            membership_records.extend(
                (dict(row), quality_status)
                for row in fact.get("membership_records", [])
            )
    registry_records = list(registry_records_by_key.values())
    result = {
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "fact_count": len(facts),
        "registry_count": len(registry_records),
        "membership_count": len(membership_records),
        "storage": {
            "registry_table": "choice_sector_registry_v2",
            "membership_table": "choice_sector_membership_v2",
            "observation_table": "choice_sector_observation_v2",
        },
        "observation_count": len(facts),
        "writes_performed": False,
        "status": "ready",
    }
    if not write:
        return result
    captured_at = fetched_at or datetime.now(timezone.utc).isoformat()
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sector_type, sector_code) DO UPDATE SET
                canonical_name=excluded.canonical_name,
                name_aliases_json=excluded.name_aliases_json,
                market=excluded.market,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json,
                updated_at=excluded.updated_at
            """,
            [
                (
                    _choice_sector_id(_text(record.get("sector_type")), _text(record.get("sector_code"))),
                    _text(record.get("sector_type")),
                    _text(record.get("sector_code")),
                    _text(record.get("sector_name")),
                    json.dumps(record.get("aliases") or [], ensure_ascii=False),
                    _text(record.get("market")) or "CN_A_SHARE",
                    CHOICE_SECTOR_SOURCE_ID,
                    captured_at,
                    CHOICE_DATA_VERSION,
                    "catalog_only",
                    json.dumps(record.get("raw") or record, ensure_ascii=False, default=str),
                    captured_at,
                )
                for record in registry_records
            ],
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member,
             source_id, source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sector_id, stock_code, as_of_date) DO UPDATE SET
                is_member=excluded.is_member,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            [
                (
                    _choice_sector_id(_text(record.get("sector_type")), _text(record.get("sector_code"))),
                    _text(record.get("sector_type")),
                    _text(record.get("sector_code")),
                    _text(record.get("stock_code")),
                    _text(record.get("as_of_date")),
                    int(record.get("is_member") or 1),
                    CHOICE_SECTOR_SOURCE_ID,
                    source_run_id,
                    captured_at,
                    CHOICE_DATA_VERSION,
                    quality_status,
                    json.dumps(record.get("raw") or record, ensure_ascii=False, default=str),
                )
                for record, quality_status in membership_records
            ],
        )
        conn.commit()
    finally:
        conn.close()
    registry_result = {"written_count": len(registry_records)}
    membership_result = {"written_count": len(membership_records)}
    observation_result = persist_choice_sector_observations(
        facts,
        write=True,
        source_run_id=source_run_id,
        fetched_at=captured_at,
        verification_overrides=verification_overrides,
    )
    result.update(
        {
            "status": "written",
            "writes_performed": True,
            "registry_result": registry_result,
            "membership_result": membership_result,
            "observation_result": observation_result,
        }
    )
    return result


def persist_choice_sector_observations(
    facts: list[dict[str, Any]],
    *,
    write: bool = False,
    source_run_id: str | None = None,
    fetched_at: str | None = None,
    verification_overrides: dict[tuple[str, str], str] | None = None,
) -> dict[str, Any]:
    """Persist one final observation row per board/date.

    ``verification_overrides`` is used by a traversal runner after its control
    probes confirm that a source-level empty response is legitimate.  The
    default remains pending so a direct one-off import cannot silently assert
    that an empty response is valid.
    """

    overrides = verification_overrides or {}
    captured_at = fetched_at or datetime.now(timezone.utc).isoformat()
    rows: list[tuple[Any, ...]] = []
    for fact in facts:
        sector_type = _text(fact.get("sector_type"))
        sector_code = _text(fact.get("sector_code"))
        as_of_date = _text(fact.get("as_of_date"))
        sector_id = _choice_sector_id(sector_type, sector_code)
        key = (sector_code, as_of_date)
        verification_state = str(
            overrides.get(key, fact.get("verification_state") or "pending")
        )
        source_status = _text(fact.get("source_status")) or "source_failed"
        observation_state = _text(fact.get("observation_state")) or source_status
        is_accounted = int(
            observation_state == "members_observed"
            or (source_status == "no_observation" and verification_state == "confirmed")
        )
        rows.append(
            (
                f"{sector_id}@{as_of_date}",
                sector_id,
                sector_type,
                sector_code,
                as_of_date,
                CHOICE_CATALOG_VERSION,
                source_status,
                observation_state,
                verification_state,
                _text(fact.get("materialization_status")) or "not_ready",
                is_accounted,
                int(bool(fact.get("retryable"))),
                int(fact.get("attempt_count") or 1),
                int(fact.get("raw_member_count") or 0),
                int(fact.get("parsed_member_count") or 0),
                int(fact.get("eligible_member_count") or 0),
                int(fact.get("usable_member_count") or 0),
                int(fact.get("malformed_count") or 0),
                int(fact.get("duplicate_count") or 0),
                json.dumps(fact.get("unmatched_codes") or [], ensure_ascii=False),
                json.dumps(fact.get("excluded_codes") or [], ensure_ascii=False),
                int(fact.get("error_code") or 0),
                _text(fact.get("error_message")) or None,
                json.dumps(
                    {
                        "provider": "choice",
                        "sector_name": _text(fact.get("sector_name")),
                        "catalog_version": CHOICE_CATALOG_VERSION,
                        "verification_reason": "control_probe_and_response_semantics"
                        if verification_state == "confirmed"
                        else None,
                        "registry_raw": (fact.get("registry_record") or {}).get("raw", {}),
                    },
                    ensure_ascii=False,
                    default=str,
                ),
                source_run_id,
                captured_at,
                captured_at,
            )
        )
    result = {
        "status": "ready",
        "writes_performed": False,
        "observation_count": len(rows),
        "accounted_count": sum(row[10] for row in rows),
        "storage": "choice_sector_observation_v2",
    }
    if not write:
        return result
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_observation_v2
            (observation_id, sector_id, sector_type, sector_code, as_of_date,
             catalog_version, source_status, observation_state, verification_state,
             materialization_status, is_accounted, retryable, attempt_count,
             raw_member_count, parsed_member_count, eligible_member_count,
             usable_member_count, malformed_count, duplicate_count,
             unmatched_codes_json, excluded_codes_json, error_code, error_message,
             evidence_json, source_run_id, fetched_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sector_id, as_of_date) DO UPDATE SET
                catalog_version=excluded.catalog_version,
                source_status=excluded.source_status,
                observation_state=excluded.observation_state,
                verification_state=excluded.verification_state,
                materialization_status=excluded.materialization_status,
                is_accounted=excluded.is_accounted,
                retryable=excluded.retryable,
                attempt_count=excluded.attempt_count,
                raw_member_count=excluded.raw_member_count,
                parsed_member_count=excluded.parsed_member_count,
                eligible_member_count=excluded.eligible_member_count,
                usable_member_count=excluded.usable_member_count,
                malformed_count=excluded.malformed_count,
                duplicate_count=excluded.duplicate_count,
                unmatched_codes_json=excluded.unmatched_codes_json,
                excluded_codes_json=excluded.excluded_codes_json,
                error_code=excluded.error_code,
                error_message=excluded.error_message,
                evidence_json=excluded.evidence_json,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                updated_at=excluded.updated_at
            WHERE choice_sector_observation_v2.is_accounted=0
               OR excluded.is_accounted=1
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    result.update({"status": "written", "writes_performed": True})
    return result
