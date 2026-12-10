from __future__ import annotations

import json
import os
import re
import site
import sys
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from app.data_sources.probes import _post_tushare
from app.data_sources.tushare_client import query_tushare_df, redact_tushare_error
from app.db.connection import get_conn, init_db

SectorType = Literal["concept", "industry"]


def _records_from_df(frame: Any) -> list[dict[str, Any]]:
    if frame is None or getattr(frame, "empty", True):
        return []
    return [dict(row) for row in frame.to_dict("records")]


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return value
    return None


def _normalize_members(
    records: list[dict[str, Any]],
    sector_name: str,
    sector_type: SectorType,
) -> tuple[list[dict[str, Any]], list[str]]:
    normalized: list[dict[str, Any]] = []
    missing_code_indexes: list[str] = []
    for index, record in enumerate(records):
        stock_code = _pick(record, "stock_code", "con_stock_code", "con_code", "ts_code", "股票代码", "代码", "code")
        stock_name = _pick(record, "stock_name", "con_stock_name", "con_name", "股票名称", "名称", "name")
        if stock_code in (None, ""):
            missing_code_indexes.append(str(index))
            continue
        normalized.append(
            {
                "sector_type": sector_type,
                "sector_name": sector_name,
                "stock_code": str(stock_code).strip(),
                "stock_name": str(stock_name or "").strip(),
                "as_of_date": date.today().isoformat(),
                "raw": record,
            }
        )
    return normalized, missing_code_indexes



SECTOR_MEMBERSHIP_SOURCE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "source_id": "akshare_eastmoney",
        "provider": "akshare",
        "capabilities": ["concept", "industry"],
        "mode": "read_only_probe",
        "status": "implemented",
        "requires_entitlement": False,
        "notes": "EastMoney-backed AkShare board constituent endpoints.",
    },
    {
        "source_id": "tushare/ths_member",
        "provider": "tushare",
        "capabilities": ["concept", "industry"],
        "mode": "read_only_probe",
        "status": "implemented",
        "requires_entitlement": True,
        "notes": "SDK adapter uses TUSHARE_API_URL; runtime audit still gates imports.",
    },
    {
        "source_id": "tushare/index_member_all",
        "provider": "tushare",
        "capabilities": ["industry", "historical_membership_probe"],
        "mode": "read_only_probe",
        "status": "implemented",
        "requires_entitlement": True,
        "notes": "All-industry classification probe; strict history requires closed intervals and a respected filter.",
    },
    {
        "source_id": "reviewed/historical_industry_snapshot",
        "provider": "reviewed-import",
        "capabilities": ["industry", "historical_membership_review"],
        "mode": "reviewed_interval_import",
        "status": "implemented",
        "requires_entitlement": False,
        "notes": "Dry-run-first import for externally evidenced historical intervals; records are marked reviewed and never merged into the primary source.",
    },
    {
        "source_id": "choice/sector",
        "provider": "choice",
        "capabilities": [
            "concept",
            "industry",
            "date_scoped_membership",
            "st_membership",
            "stock_master_mapping_audit",
        ],
        "mode": "explicit_source_import",
        "status": "implemented",
        "requires_entitlement": True,
        "notes": "Read-only member/ST cross-validation and optional independent facts; board daily quote fields are not provided by this adapter.",
    },
)


def list_sector_membership_sources() -> list[dict[str, Any]]:
    return [dict(spec) for spec in SECTOR_MEMBERSHIP_SOURCE_SPECS]


def _choice_login_options() -> str:
    username = os.getenv("CHOICE_QUANTAPI_USERNAME", "").strip()
    password = os.getenv("CHOICE_QUANTAPI_PASSWORD", "")
    if username and password:
        return f"ForceLogin=1,UserName={username},Password={password}"
    return "ForceLogin=1"


def _load_choice_client():
    project_root = Path(__file__).resolve().parents[4]
    sdk_root = os.getenv("CHOICE_QUANTAPI_PYTHON3", "").strip()
    if not sdk_root:
        bundled_sdk = project_root / ".codex_tmp" / "choice_quantapi" / "sdk" / "EMQuantAPI_Python" / "python3"
        if (bundled_sdk / "EmQuantAPI.py").is_file():
            sdk_root = str(bundled_sdk)
    if not sdk_root:
        raise RuntimeError("Choice Quant API SDK is not configured; set CHOICE_QUANTAPI_PYTHON3")
    sdk_path = Path(sdk_root).expanduser().resolve()
    if not (sdk_path / "EmQuantAPI.py").is_file():
        raise RuntimeError(f"Choice Quant API SDK is invalid: {sdk_path}")
    if "EmQuantAPI" not in sys.modules:
        runtime_site = project_root / ".codex_tmp" / "choice_runtime" / "site-packages"
        runtime_site.mkdir(parents=True, exist_ok=True)
        (runtime_site / "EmQuantAPI.pth").write_text(str(sdk_path), encoding="utf-8")
        site.addsitedir(str(runtime_site))
        runtime_site_text = str(runtime_site)
        if runtime_site_text in sys.path:
            sys.path.remove(runtime_site_text)
        sys.path.insert(0, runtime_site_text)
    from EmQuantAPI import c

    return c


def audit_choice_sector_membership_source(
    *,
    sector_type: SectorType = "concept",
    sector_name: str | None = None,
    sector_code: str | None = None,
    as_of_date: str | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Audit one Choice date-scoped member response without writing facts.

    Choice's ``sector`` endpoint is a member endpoint. It is intentionally not
    treated as a board quote source: the returned capabilities explicitly mark
    board daily OHLCV/amount as unavailable.
    """

    from app.market_universe.choice_sector_import import (
        build_choice_sector_facts,
        load_stock_master,
    )

    source_id = "choice/sector"
    names_source_id = "choice/sector_catalog"
    started = time.perf_counter()
    normalized_code = str(sector_code or "").strip()
    normalized_date = str(as_of_date or date.today().isoformat()).strip()
    base: dict[str, Any] = {
        "source_id": source_id,
        "names_source_id": names_source_id,
        "sector_type": sector_type,
        "sector_name": (sector_name or "").strip() or None,
        "sector_code": normalized_code or None,
        "row_count": 0,
        "usable_row_count": 0,
        "missing_code_count": 0,
        "latency_ms": None,
        "latest_date": normalized_date,
        "error_type": None,
        "error_message": None,
        "sample": [],
        "writes_performed": False,
        "capabilities": {
            "date_scoped_membership": True,
            "st_membership": normalized_code in {"001017", "001018", "001023"},
            "board_daily_quote_supported": False,
            "board_daily_quote_reason": "Choice Quant API sector adapter returns members only; no verified CLOSE/PCTCHANGE/VOLUME/AMOUNT response.",
        },
    }
    if sector_type not in {"concept", "industry"}:
        return {
            **base,
            "ok": False,
            "status": "failed",
            "error_type": "unsupported_sector_type",
            "error_message": f"Unsupported sector_type: {sector_type}",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    if not re.fullmatch(r"\d{4,12}", normalized_code):
        return {
            **base,
            "ok": False,
            "status": "failed",
            "error_type": "sector_code_required",
            "error_message": "Choice audit requires a Choice sector code; names are not resolved implicitly.",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    try:
        normalized_date = date.fromisoformat(normalized_date[:10]).isoformat()
        base["latest_date"] = normalized_date
    except ValueError:
        return {
            **base,
            "ok": False,
            "status": "failed",
            "error_type": "invalid_as_of_date",
            "error_message": f"Invalid Choice as_of_date: {as_of_date!r}",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    client = None
    try:
        client = _load_choice_client()
        login = client.start(_choice_login_options())
        if int(getattr(login, "ErrorCode", 1) or 0) != 0:
            return {
                **base,
                "ok": False,
                "status": "failed",
                "error_type": "choice_login_failed",
                "error_message": str(getattr(login, "ErrorMsg", "Choice login failed")),
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        catalog_record = {
            "board_code": normalized_code,
            "board_name": (sector_name or "").strip(),
            "kind": "industry_l1" if sector_type == "industry" else "concept_or_style",
        }
        stock_master = load_stock_master()
        facts: dict[str, Any] | None = None
        attempts = 0
        max_retries = 2
        while attempts <= max_retries:
            attempts += 1
            response = client.sector(normalized_code, normalized_date, "Ispandas=0")
            raw_members = list(getattr(response, "Data", []) or [])
            error_code = int(getattr(response, "ErrorCode", 0) or 0)
            error_message = str(getattr(response, "ErrorMsg", "") or "") or None
            if error_code == 0 and error_message and error_message.casefold() == "success":
                error_message = None
            facts = build_choice_sector_facts(
                catalog_record,
                trade_date=normalized_date,
                raw_members=raw_members,
                error_code=error_code,
                error_message=error_message,
                stock_master=stock_master,
            )
            if not facts["retryable"] or attempts > max_retries:
                break
            time.sleep(min(1.5, 0.15 * (2 ** (attempts - 1))))
        if facts is None:  # pragma: no cover - loop always executes once
            raise RuntimeError("Choice source audit did not produce a fact")
        raw_member_count = int(facts["raw_member_count"])
        valid_code_count = int(facts["valid_code_count"])
        eligible_count = valid_code_count - len(facts["excluded_codes"])
        usable_count = int(facts["usable_member_count"])
        match_rate = usable_count / eligible_count if eligible_count else 0.0
        source_status = str(facts.get("source_status") or "source_failed")
        status = (
            "no_observation"
            if source_status == "no_observation"
            else (
                "passed"
                if source_status == "ok" and not facts["unmatched_codes"]
                else ("degraded" if source_status == "ok" else source_status)
            )
        )
        capabilities = dict(base["capabilities"])
        capabilities.update(
            {
                "stock_master_match_rate": round(match_rate, 6),
                "stock_master_match_rate_pct": round(match_rate * 100.0, 4),
                "excluded_non_a_share_count": len(facts["excluded_codes"]),
                "unmatched_local_master_count": len(facts["unmatched_codes"]),
                "choice_error_code": error_code,
                "observation_state": facts["observation_state"],
                "verification_required": facts["verification_required"],
                "mapping_status": facts["mapping_status"],
                "materialization_status": facts["materialization_status"],
                "retryable": facts["retryable"],
                "attempt_count": attempts,
            }
        )
        return {
            **base,
            "ok": status in {"passed", "degraded", "no_observation"},
            "status": status,
            "row_count": raw_member_count,
            "usable_row_count": usable_count,
            "missing_code_count": max(0, raw_member_count - valid_code_count),
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error_type": "choice_source_error" if source_status not in {"ok", "no_observation"} else None,
            "error_message": error_message if source_status not in {"ok", "no_observation"} else None,
            "sample": facts["membership_records"][: max(1, min(int(sample_limit), 500))],
            "capabilities": capabilities,
            "unmatched_stock_codes": facts["unmatched_codes"],
            "excluded_codes": facts["excluded_codes"],
        }
    except Exception as exc:
        return {
            **base,
            "ok": False,
            "status": "failed",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error_type": exc.__class__.__name__,
            "error_message": str(exc),
        }
    finally:
        if client is not None:
            try:
                client.stop()
            except Exception:
                pass


def audit_akshare_sector_membership_source(
    *,
    sector_type: SectorType = "concept",
    sector_name: str | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Run a bounded, read-only probe for one sector membership sample.

    A passed probe only proves source capability. It never writes V2 rows.
    """
    if sector_type not in {"concept", "industry"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    started = time.perf_counter()
    source_id = f"akshare_eastmoney/stock_board_{sector_type}_cons_em"
    names_source_id = f"akshare_eastmoney/stock_board_{sector_type}_name_em"
    try:
        import akshare as ak

        name_reader = getattr(ak, f"stock_board_{sector_type}_name_em")
        member_reader = getattr(ak, f"stock_board_{sector_type}_cons_em")
        selected_name = (sector_name or "").strip()
        if not selected_name:
            names_frame = name_reader()
            name_records = _records_from_df(names_frame)
            if not name_records:
                raise RuntimeError("sector name source returned no rows")
            selected_name = str(
                _pick(name_records[0], "sector_name", "板块名称", "名称", "name") or ""
            ).strip()
        if not selected_name:
            raise RuntimeError("sector name source returned no usable sector name")
        members_frame = member_reader(symbol=selected_name)
        raw_records = _records_from_df(members_frame)
        normalized, missing_code_indexes = _normalize_members(
            raw_records, selected_name, sector_type
        )
        bounded = normalized[: max(1, min(int(sample_limit), 500))]
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if not raw_records:
            return {
                "ok": False,
                "status": "failed",
                "source_id": source_id,
                "names_source_id": names_source_id,
                "sector_type": sector_type,
                "sector_name": selected_name,
                "row_count": 0,
                "usable_row_count": 0,
                "missing_code_count": 0,
                "latency_ms": latency_ms,
                "latest_date": date.today().isoformat(),
                "error_type": "empty_response",
                "error_message": "sector membership source returned no rows",
                "sample": [],
                "writes_performed": False,
            }
        if not normalized:
            status = "failed"
            error_type = "missing_stock_code"
        else:
            status = "passed" if not missing_code_indexes else "degraded"
            error_type = "partial_schema" if missing_code_indexes else None
        return {
            "ok": status in {"passed", "degraded"},
            "status": status,
            "source_id": source_id,
            "names_source_id": names_source_id,
            "sector_type": sector_type,
            "sector_name": selected_name,
            "row_count": len(raw_records),
            "usable_row_count": len(normalized),
            "missing_code_count": len(missing_code_indexes),
            "missing_code_indexes": missing_code_indexes[:50],
            "latency_ms": latency_ms,
            "latest_date": date.today().isoformat(),
            "error_type": error_type,
            "error_message": "Some rows are missing stock codes" if error_type else None,
            "sample": bounded,
            "writes_performed": False,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            "ok": False,
            "status": "failed",
            "source_id": source_id,
            "names_source_id": names_source_id,
            "sector_type": sector_type,
            "sector_name": sector_name,
            "row_count": 0,
            "usable_row_count": 0,
            "missing_code_count": 0,
            "latency_ms": latency_ms,
            "latest_date": None,
            "error_type": exc.__class__.__name__,
            "error_message": str(exc),
            "sample": [],
            "writes_performed": False,
        }



def _records_from_tushare(payload: dict[str, Any]) -> list[dict[str, Any]]:
    fields = [str(field) for field in payload.get("fields") or []]
    records: list[dict[str, Any]] = []
    for row in payload.get("items") or []:
        record = {
            fields[index]: row[index] if index < len(row) else None
            for index in range(len(fields))
        }
        if record.get("con_stock_code") and not record.get("stock_code"):
            record["stock_code"] = record["con_stock_code"]
        if record.get("con_code") and not record.get("stock_code"):
            record["stock_code"] = record["con_code"]
        if record.get("con_stock_name") and not record.get("stock_name"):
            record["stock_name"] = record["con_stock_name"]
        if record.get("con_name") and not record.get("stock_name"):
            record["stock_name"] = record["con_name"]
        records.append(record)
    return records


def _safe_error_message(exc: Exception) -> str:
    return redact_tushare_error(exc)


def _is_ths_index_code(value: str) -> bool:
    normalized = str(value or "").strip().upper()
    return normalized.endswith(".TI") and len(normalized.split(".", 1)[0]) == 6


def _resolve_tushare_sector_code(selected_name: str, sector_type: SectorType) -> str:
    """Resolve a display name to the THS index code required by ths_member."""

    if _is_ths_index_code(selected_name):
        return selected_name.strip().upper()
    type_code = "N" if sector_type == "concept" else "I"
    payload = _post_tushare(
        "ths_index",
        {"type": type_code},
        "ts_code,name,count,exchange,list_date,type",
    )
    records = _records_from_tushare(payload)
    requested = selected_name.strip().casefold().replace(" ", "")
    for record in records:
        candidate_name = str(_pick(record, "name", "sector_name") or "").strip()
        candidate = candidate_name.casefold().replace(" ", "")
        if candidate == requested:
            code = str(_pick(record, "ts_code") or "").strip().upper()
            if _is_ths_index_code(code):
                return code
    raise RuntimeError(
        f"Tushare ths_index could not resolve sector name: {selected_name}"
    )


def audit_tushare_sector_membership_source(
    *,
    sector_type: SectorType = "concept",
    sector_name: str | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Probe Tushare ths_member without writing V2 membership facts."""
    if sector_type not in {"concept", "industry"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    started = time.perf_counter()
    source_id = "tushare/ths_member"
    names_source_id = "tushare/ths_index"
    selected_name = (sector_name or "").strip()
    sector_code: str | None = None
    base = {
        "source_id": source_id,
        "names_source_id": names_source_id,
        "sector_type": sector_type,
        "sector_name": selected_name or None,
        "sector_code": None,
        "row_count": 0,
        "usable_row_count": 0,
        "missing_code_count": 0,
        "latency_ms": None,
        "latest_date": None,
        "error_type": None,
        "error_message": None,
        "sample": [],
        "writes_performed": False,
    }
    if not selected_name:
        base.update(
            {
                "status": "failed",
                "error_type": "sector_name_required",
                "error_message": "Tushare ths_member probe requires a named sector.",
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        )
        return {**base, "ok": False}
    try:
        sector_code = _resolve_tushare_sector_code(selected_name, sector_type)
        base["sector_code"] = sector_code
        payload = _post_tushare(
            "ths_member",
            {"ts_code": sector_code},
            "ts_code,con_code,con_name,weight,in_date,out_date,is_new",
        )
        raw_records = _records_from_tushare(payload)
        normalized, missing_code_indexes = _normalize_members(
            raw_records, selected_name, sector_type
        )
        usable = normalized[: max(1, min(int(sample_limit), 500))]
        source_dates = sorted(
            {
                str(_pick(record, "con_date", "in_date", "out_date", "trade_date", "date") or "").strip()
                for record in raw_records
                if _pick(record, "con_date", "in_date", "out_date", "trade_date", "date")
            }
        )
        if not raw_records:
            status = "failed"
            error_type = "empty_response"
            error_message = "Tushare ths_member returned no rows."
        elif not normalized:
            status = "failed"
            error_type = "missing_stock_code"
            error_message = "Tushare ths_member returned no usable stock codes."
        else:
            status = "degraded" if missing_code_indexes else "passed"
            error_type = "partial_schema" if missing_code_indexes else None
            error_message = "Some rows are missing stock codes." if error_type else None
        return {
            **base,
            "ok": status in {"passed", "degraded"},
            "status": status,
            "row_count": len(raw_records),
            "usable_row_count": len(normalized),
            "missing_code_count": len(missing_code_indexes),
            "missing_code_indexes": missing_code_indexes[:50],
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "latest_date": source_dates[-1] if source_dates else date.today().isoformat(),
            "error_type": error_type,
            "error_message": error_message,
            "sector_code": sector_code,
            "sample": usable,
        }
    except Exception as exc:
        return {
            **base,
            "ok": False,
            "status": "failed",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error_type": exc.__class__.__name__,
            "error_message": _safe_error_message(exc),
        }


def audit_tushare_historical_membership_source(
    *,
    sector_type: SectorType = "industry",
    sector_name: str | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    """Audit the Tushare all-industry membership response without writing facts.

    ``index_member_all`` is intentionally called without a ``fields`` override.
    The configured proxy has returned member identity and industry hierarchy only
    in that shape.  The result is not treated as historical-ready unless the
    response also contains closed intervals and the provider honors a sector
    filter.  This prevents a current all-market snapshot from being projected
    backward into a backtest.
    """

    source_id = "tushare/index_member_all"
    names_source_id = "tushare/index_classify"
    started = time.perf_counter()
    base: dict[str, Any] = {
        "source_id": source_id,
        "names_source_id": names_source_id,
        "sector_type": sector_type,
        "sector_name": (sector_name or "").strip() or None,
        "sector_code": None,
        "row_count": 0,
        "usable_row_count": 0,
        "missing_code_count": 0,
        "latency_ms": None,
        "latest_date": None,
        "error_type": None,
        "error_message": None,
        "sample": [],
        "writes_performed": False,
    }
    if sector_type != "industry":
        return {
            **base,
            "ok": False,
            "status": "failed",
            "error_type": "unsupported_sector_type",
            "error_message": "index_member_all is an industry classification source, not a concept source.",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "capabilities": {"historical_interval_ready": False},
        }

    try:
        bounded_limit = max(20, min(int(sample_limit), 500))

        def read_probe(params: dict[str, Any]) -> list[dict[str, Any]]:
            frame = query_tushare_df(
                "index_member_all",
                params={**params, "limit": bounded_limit, "offset": 0},
                # Do not request a field subset: the proxy drops member identity
                # when this argument is supplied for this endpoint.
                fields="",
            )
            return _records_from_df(frame)

        current_records = read_probe({"is_new": "Y"})
        historical_records = read_probe({"is_new": "N"})
        filter_a_records = read_probe({"is_new": "Y", "l1_code": "801080.SI"})
        filter_b_records = read_probe({"is_new": "Y", "l1_code": "801010.SI"})
        records = current_records + historical_records
        if not records:
            return {
                **base,
                "ok": False,
                "status": "failed",
                "error_type": "empty_response",
                "error_message": "Tushare index_member_all returned no rows.",
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                "capabilities": {"historical_interval_ready": False},
            }

        code_count = sum(1 for record in records if _pick(record, "ts_code", "stock_code"))
        name_count = sum(1 for record in records if _pick(record, "name", "stock_name"))
        in_date_count = sum(1 for record in records if _pick(record, "in_date", "inDate"))
        historical_out_date_count = sum(
            1 for record in historical_records if _pick(record, "out_date", "outDate")
        )
        hierarchy_count = sum(
            1
            for record in records
            if _pick(record, "l1_code") and _pick(record, "l2_code") and _pick(record, "l3_code")
        )
        filter_honored = bool(filter_a_records) and bool(filter_b_records) and (
            all(_pick(record, "l1_code") == "801080.SI" for record in filter_a_records)
            and all(_pick(record, "l1_code") == "801010.SI" for record in filter_b_records)
            and {
                str(_pick(record, "ts_code", "stock_code") or "") for record in filter_a_records
            }
            != {
                str(_pick(record, "ts_code", "stock_code") or "") for record in filter_b_records
            }
        )
        closed_interval_ratio = round(
            historical_out_date_count / len(historical_records), 6
        ) if historical_records else 0.0
        quality_ratios = {
            "stock_code_coverage_pct": round(code_count / len(records) * 100.0, 4),
            "stock_name_coverage_pct": round(name_count / len(records) * 100.0, 4),
            "industry_hierarchy_coverage_pct": round(hierarchy_count / len(records) * 100.0, 4),
            "in_date_coverage_pct": round(in_date_count / len(records) * 100.0, 4),
            "out_date_coverage_pct": round(
                historical_out_date_count / len(historical_records) * 100.0, 4
            ) if historical_records else 0.0,
            "closed_interval_ratio": closed_interval_ratio,
            "current_member_sample_count": len(current_records),
            "historical_member_sample_count": len(historical_records),
        }
        required_identity_ready = code_count == len(records) and name_count == len(records)
        historical_interval_ready = (
            required_identity_ready
            and in_date_count == len(records)
            and historical_records
            and historical_out_date_count == len(historical_records)
            and filter_honored
        )
        status = "passed" if historical_interval_ready else "degraded"
        reasons: list[str] = []
        if not required_identity_ready:
            reasons.append("member_identity_incomplete")
        if in_date_count != len(records):
            reasons.append("in_date_incomplete")
        if not historical_records:
            reasons.append("historical_members_absent")
        elif historical_out_date_count != len(historical_records):
            reasons.append("closed_intervals_incomplete")
        if not filter_honored:
            reasons.append("sector_filter_not_honored")
        return {
            **base,
            "ok": True,
            "status": status,
            "row_count": len(records),
            "usable_row_count": code_count,
            "missing_code_count": len(records) - code_count,
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error_type": "historical_capability_gap" if reasons else None,
            "error_message": "; ".join(reasons) if reasons else None,
            "sample": records[: max(1, min(int(sample_limit), 100))],
            "capabilities": {
                "historical_interval_ready": historical_interval_ready,
                "filter_honored": filter_honored,
                "current_member_source": "is_new=Y",
                "historical_member_source": "is_new=N",
                "query_fields_mode": "omitted",
                "required_fields": [
                    "ts_code",
                    "name",
                    "l1_code",
                    "l1_name",
                    "l2_code",
                    "l2_name",
                    "l3_code",
                    "l3_name",
                    "in_date",
                    "out_date",
                ],
                "observed_fields": sorted({key for record in records for key in record}),
                "quality_ratios": quality_ratios,
                "blockers": reasons,
            },
        }
    except Exception as exc:
        return {
            **base,
            "ok": False,
            "status": "failed",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "error_type": exc.__class__.__name__,
            "error_message": _safe_error_message(exc),
            "capabilities": {"historical_interval_ready": False},
        }


def audit_sector_membership_source(
    *,
    source_id: str = "akshare_eastmoney",
    sector_type: SectorType = "concept",
    sector_name: str | None = None,
    sector_code: str | None = None,
    as_of_date: str | None = None,
    sample_limit: int = 100,
) -> dict[str, Any]:
    if source_id == "akshare_eastmoney":
        result = audit_akshare_sector_membership_source(
            sector_type=sector_type,
            sector_name=sector_name,
            sample_limit=sample_limit,
        )
        result["adapter_id"] = source_id
        return result
    if source_id == "tushare/ths_member":
        result = audit_tushare_sector_membership_source(
            sector_type=sector_type,
            sector_name=sector_name,
            sample_limit=sample_limit,
        )
        result["adapter_id"] = source_id
        return result
    if source_id == "tushare/index_member_all":
        result = audit_tushare_historical_membership_source(
            sector_type=sector_type,
            sector_name=sector_name,
            sample_limit=sample_limit,
        )
        result["adapter_id"] = source_id
        return result
    if source_id == "choice/sector":
        result = audit_choice_sector_membership_source(
            sector_type=sector_type,
            sector_name=sector_name,
            sector_code=sector_code,
            as_of_date=as_of_date,
            sample_limit=sample_limit,
        )
        result["adapter_id"] = source_id
        return result
    return {
        "ok": False,
        "status": "failed",
        "adapter_id": source_id,
        "source_id": source_id,
        "names_source_id": None,
        "sector_type": sector_type,
        "sector_name": sector_name,
        "row_count": 0,
        "usable_row_count": 0,
        "missing_code_count": 0,
        "latency_ms": 0,
        "latest_date": None,
        "error_type": "unsupported_source",
        "error_message": f"Unsupported sector membership source: {source_id}",
        "sample": [],
        "writes_performed": False,
    }


def persist_sector_source_audit(result: dict[str, Any]) -> str:
    audit_id = str(uuid.uuid4())
    completed_at = datetime.now(timezone.utc).isoformat()
    requested_at = str(result.get("requested_at") or completed_at)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_source_audit_v2
            (audit_id, adapter_id, source_id, names_source_id, sector_type, sector_name, status,
             row_count, usable_row_count, missing_code_count, latency_ms, latest_date,
             error_type, error_message, sample_json, capabilities_json,
             writes_performed, requested_at, completed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                result.get("adapter_id") or result.get("source_id") or "",
                result.get("source_id") or "",
                result.get("names_source_id"),
                result.get("sector_type") or "",
                result.get("sector_name"),
                result.get("status") or "failed",
                int(result.get("row_count") or 0),
                int(result.get("usable_row_count") or 0),
                int(result.get("missing_code_count") or 0),
                result.get("latency_ms"),
                result.get("latest_date"),
                result.get("error_type"),
                result.get("error_message"),
                json.dumps(result.get("sample") or [], ensure_ascii=False, default=str),
                json.dumps(result.get("capabilities") or {}, ensure_ascii=False, default=str),
                1 if result.get("writes_performed") else 0,
                requested_at,
                str(result.get("completed_at") or completed_at),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return audit_id


def list_sector_source_audits(
    *,
    adapter_id: str | None = None,
    source_id: str | None = None,
    status: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if adapter_id:
        clauses.append("adapter_id=?")
        params.append(adapter_id)
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    if status:
        clauses.append("status=?")
        params.append(status)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 100)))
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sector_source_audit_v2'"
        ).fetchone():
            return []
        rows = conn.execute(
            f"SELECT * FROM sector_source_audit_v2{where} "
            "ORDER BY completed_at DESC LIMIT ?",
            params,
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["writes_performed"] = bool(item["writes_performed"])
            item["sample"] = json.loads(item.pop("sample_json") or "[]")
            item["capabilities"] = json.loads(item.pop("capabilities_json") or "{}")
            result.append(item)
        return result
    finally:
        conn.close()
