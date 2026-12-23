"""Legacy multi-source scheduler stage runners (isolated from lean QDC runs)."""
from __future__ import annotations
import json
import os
import time
import uuid
import psutil
import math
from app.scheduler.reading import read_rows
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any
from app.data_history.jobs import create_stock_daily_job, execute_stock_daily_job, get_stock_daily_job
from app.platform_data.eod_update import run_qdc_eod_update
from app.platform_data.sync_engine import run_qdc_platform_sync
from app.data_history.stock_basic import get_stock_basic_quality, upsert_stock_basic_records
from app.data_history.stock_daily import get_stock_daily_quality
from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.exceptions import sync_financial_exception_cases
from app.data_history.market_breadth import get_market_breadth_quality, upsert_market_breadth_records
from app.data_history.market_breadth_adapter import fetch_and_write_market_breadth
from app.data_history.source_governance import require_approved_baseline
from app.data_history.news import get_news_quality, upsert_news_records
from app.data_history.datahubco_news_import import (
    DATAHUBCO_NEWS_SOURCE_ID,
    import_datahubco_news,
    _within_cutoff,
)
from app.data_history.news_incremental import collect_news_incremental
from app.data_history.sector_daily_canonical import get_system_sector_daily_quality
from app.data_history.capital_flow import get_market_moneyflow_quality
from app.data_history.stock_fact_refresh import refresh_stock_facts
from app.data_history.market_snapshot import get_market_snapshot_quality, upsert_market_snapshot
from app.data_history.overseas_facts import fetch_overseas_facts, persist_overseas_facts
from app.data_history.overseas_fact_metrics import materialize_overseas_fact_metrics
from app.data_history.overseas_fact_linkage import materialize_overseas_fact_context_links
from app.data_history.market_environment import (
    get_latest_market_environment_snapshot,
    get_market_environment_quality,
    persist_market_environment_score,
)
from app.data_history.market_environment_backfill import (
    DERIVED_SOURCE_ID as MARKET_ENVIRONMENT_BACKFILL_SOURCE_ID,
    _benchmark_context,
    backfill_market_environment_from_stock_daily,
)
from app.data_history.trade_calendar import get_open_trade_dates
from app.catalysts.repository import get_catalyst_event_quality
from app.news_policy.executors import run_configured_daily_news
from app.data_sources.router import get_market_breadth, get_news_policy, get_stock_basic
from app.data_sources.news_window import read_news_window
from app.data_history.gap_jobs import create_financial_coverage_gap_job, execute_coverage_gap_job, get_coverage_gap_job
from app.market_data.snapshot import build_market_snapshot
from app.data_history.market_breadth import list_market_breadth_records
from app.scoring.market_environment import compute_market_environment_score
from app.scoring.snapshots import get_stock_score_snapshot_quality
from app.themes.batch_snapshots import run_theme_score_snapshot_batch, run_trade_signal_snapshot_batch
from app.themes.historical_theme_v2_batch import run_historical_theme_v2_batch
from app.themes.stage_batch import run_theme_stage_snapshot_batch
from app.themes.snapshots import get_theme_score_snapshot_quality
from app.themes.stages import get_theme_stage_snapshot_quality
from app.themes.opportunities import (
    get_chain_opportunity_snapshot_quality,
    run_chain_opportunity_snapshot_batch,
)
from app.data_sources.audit import persist_audit_run, run_audit, write_audit_artifacts
from app.db.connection import get_conn, get_project_root, init_db
from app.market_universe.daily_update import (
    create_daily_update_job,
    execute_daily_update_job,
    get_daily_update_job,
    get_daily_update_quality,
)
from app.market_universe.choice_sector_daily_update import run_choice_sector_daily_update
from app.market_universe.choice_sector_canonical_daily_update import run_choice_sector_canonical_daily_update
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_universe.sectors import get_choice_full_market_sector_coverage
from app.market_universe.service import get_universe_coverage
from app.market_universe.daily_quality_scan import (
    classify_daily_quality_report,
    create_daily_quality_scan_job,
    create_retry_jobs_from_daily_quality_scan,
    execute_daily_quality_scan_job,
    execute_retry_jobs_and_refresh_scan,
    get_daily_quality_scan_job,
)
from app.market_universe.scope import resolve_universe_scope, resolve_universe_scope_for_trade_date
from app.market_discovery.snapshots import run_sector_anomaly_snapshot_batch
from app.domains.catalog import list_domains
from app.signals.historical_replay import run_historical_signal_replay
from app.signals.historical_analysis_batch import run_historical_analysis_batch
from app.research.daily_brief import build_daily_research_brief
from app.scheduler.quality_contract import (
    attach_root_cause,
    classify_source_attempts,
    collect_repair_actions,
    collect_root_causes,
    make_root_cause,
)

from app.scheduler.qdc_runs import (
    _json_load,
    _persist_pipeline_progress,
    _update_run,
    _utc_now,
    get_pipeline_run,
)

CHOICE_SECTOR_TASK = "choice_sector_membership_update"

CHOICE_SECTOR_CANONICAL_TASK = "choice_sector_canonical_update"

DATAHUBCO_NEWS_IMPORT_TASK = "datahubco_news_import"

DATAHUBCO_NEWS_DAILY_TASK = "datahubco_news_daily_update"

STANDARD_NEWS_TASK = "standard_news_daily_update"

STANDARD_NEWS_REMATCH_TASK = "standard_news_graph_rematch"

OBJECT_IDENTITY_TASK = "domain_object_identity_initialize"

OBJECT_PROFILE_TASK = "domain_object_profile_build"

OBJECT_GRAPH_TASK = "domain_object_graph_complete"

OVERSEAS_DAILY_CONTEXT_TASKS = [
    "overseas_fact_update",
    "overseas_fact_metrics_update",
    "overseas_fact_context_linkage_update",
]

NON_BLOCKING_DAILY_CLOSEOUT_STAGES = {
    *OVERSEAS_DAILY_CONTEXT_TASKS,
}

ANALYSIS_SCOPE_REQUIRED_TASKS = {
    "theme_score_snapshot_update",
    "theme_stage_snapshot_update",
    "chain_opportunity_snapshot_update",
    "trade_signal_snapshot_update",
}

THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS = 5

def _theme_score_history_warmup_window(target_date: str) -> tuple[str, str]:
    """Return five prior open sessions plus the target date."""

    target = date.fromisoformat(str(target_date or "")[:10])
    dates = [
        str(item)[:10]
        for item in get_open_trade_dates(
            (target - timedelta(days=60)).isoformat(),
            target.isoformat(),
            market="CN_A_SHARE",
        )
    ]
    if target.isoformat() not in dates:
        raise ValueError(f"目标日 {target.isoformat()} 不在 A 股开市日历中")
    if len(dates) < THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS + 1:
        raise ValueError("题材评分历史暖机至少需要目标日前 5 个开市日")
    return dates[-(THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS + 1)], target.isoformat()



def _run_audit() -> dict[str, Any]:
    result = run_audit(mode="fast")
    persist_audit_run(result)
    output_dir: Path = write_audit_artifacts(result)
    return {
        "run_id": result.run_id,
        "status": result.overall_status,
        "summary": result.summary,
        "output_dir": str(output_dir),
    }



def _run_stock_basic_update() -> dict[str, Any]:
    result = get_stock_basic(limit=10000, prefer_history=False)
    data = result.get("data") or {}
    source = data.get("source") or {}
    records = [
        row for row in (data.get("records") or [])
        if isinstance(row, dict) and str(row.get("stock_code") or "").strip()
    ]
    source_id = str(source.get("source_id") or "unknown/stock_basic")
    if not result.get("ok") or not records:
        return {
            "status": "degraded",
            "source_id": source_id,
            "error": result.get("error") or "stock basic response has no usable records",
            "attempted_sources": data.get("attempted_sources") or [],
        }
    missing_name_count = sum(1 for row in records if not str(row.get("stock_name") or "").strip())
    quality_flags = list(data.get("quality_flags") or [])
    write_result = upsert_stock_basic_records(
        records,
        source_id=source_id,
        data_version="router_v2",
        quality_status="degraded" if quality_flags or missing_name_count else "passed",
    )
    return {
        "status": "succeeded" if write_result["written_count"] else "degraded",
        "source_id": source_id,
        "write": write_result,
        "missing_name_count": missing_name_count,
        "quality_flags": quality_flags,
        "latest_date": source.get("latest_date"),
    }



def _run_market_breadth_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    # The Sina spot endpoint occasionally returns a transient JSON decoding
    # error. Retry the whole routed read so the fallback chain is re-evaluated,
    # while keeping the semantic coverage checks below as the write gate.
    result: dict[str, Any] = {}
    max_attempts = 3
    for attempt in range(max_attempts):
        result = get_market_breadth(limit=5, prefer_history=False)
        data = result.get("data") or {}
        records = data.get("records") or []
        usable = [
            row for row in records
            if isinstance(row, dict)
            and row.get("up_count") is not None
            and row.get("down_count") is not None
            and row.get("amount") is not None
        ]
        if result.get("ok") and usable:
            break
        if attempt < max_attempts - 1:
            time.sleep(1.5 * (attempt + 1))
    data = result.get("data") or {}
    source = data.get("source") or {}
    records = data.get("records") or []
    source_id = str(source.get("source_id") or "unknown/market_breadth")
    if bool((config or {}).get("enforce_source_baseline", False)):
        try:
            governance = require_approved_baseline("broken_board", source_id)
        except ValueError as exc:
            return {
                "status": "blocked",
                "source_id": source_id,
                "error_code": getattr(exc, "code", "source_baseline_rejected"),
                "error": str(exc),
                "attempted_sources": data.get("attempted_sources") or [],
            }
    else:
        governance = None
    usable = [
        row for row in records
        if isinstance(row, dict)
        and row.get("up_count") is not None
        and row.get("down_count") is not None
        and row.get("amount") is not None
    ]
    if not result.get("ok") or not usable:
        return {
            "status": "degraded",
            "source_id": source_id,
            "error": result.get("error") or "market breadth response missing required fields",
            "attempted_sources": data.get("attempted_sources") or [],
        }
    write_result = upsert_market_breadth_records(
        usable[:5],
        source_id=source_id,
        fetched_at=data.get("snapshot_at"),
        data_version="router_v2",
        quality_status="passed",
        baseline_id=governance.get("baseline_id") if governance else None,
        source_probe_job_id=governance.get("source_probe_job_id") if governance else None,
    )
    return {
        "status": "succeeded" if write_result["written_count"] else "degraded",
        "source_id": source_id,
        "write": write_result,
        "latest_date": data.get("source", {}).get("latest_date"),
    }



def _news_source_cutoff(config: dict[str, Any]) -> datetime:
    zone = ZoneInfo("Asia/Shanghai")
    now = datetime.now(zone)
    target_date = str(
        config.get("analysis_as_of_date") or config.get("universe_as_of_date") or config.get("end_date") or ""
    ).strip()[:10]
    latest = now
    if target_date:
        latest = min(now, datetime.combine(date.fromisoformat(target_date), datetime.max.time(), tzinfo=zone))
    stored = config.get("news_source_cutoff_at")
    if stored:
        cutoff = datetime.fromisoformat(str(stored).replace("Z", "+00:00"))
        if cutoff.tzinfo is None or cutoff > latest:
            raise ValueError("news_source_cutoff_at must be timezone-aware and within the target observation")
        return cutoff
    config["news_source_cutoff_at"] = latest.isoformat()
    return latest



def _run_news_policy_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    source_cutoff = _news_source_cutoff(config)
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    if target_date:
        window = read_news_window(target_date, target_date, page_size=100, prefer_history=True)
        result = {
            "ok": window.source_status in {"ready", "partial"},
            "data": {
                "source": {
                    "source_id": window.source_id or "unknown/news_policy",
                    "latest_date": (window.returned_window or {}).get("end_date"),
                },
                "records": window.records,
                "attempted_sources": [],
                "quality_flags": window.quality_flags,
                "window_status": window.source_status,
                "excluded_future_count": window.excluded_future_count,
                "excluded_undated_count": window.excluded_undated_count,
                "window_truncated": window.truncated,
            },
            "error": None if window.source_status in {"ready", "partial"} else (
                f"news window source status: {window.source_status}"
            ),
        }
    else:
        result = get_news_policy(limit=100, prefer_history=False)
    data = result.get("data") or {}
    source = data.get("source") or {}
    records = data.get("records") or []
    source_id = str(source.get("source_id") or "unknown/news_policy")
    window_status = str(data.get("window_status") or "").strip()
    usable = [
        row for row in records
        if isinstance(row, dict)
        and (str(row.get("title") or "").strip()
             or str(row.get("summary") or "").strip()
             or str(row.get("content") or "").strip())
    ]

    def visible_date(row: dict[str, Any]) -> str | None:
        values = []
        for field in ("published_at", "first_seen_at", "fetched_at"):
            value = str(row.get(field) or "").strip()
            if len(value) == 8 and value.isdigit():
                value = f"{value[:4]}-{value[4:6]}-{value[6:8]}"
            if len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-":
                values.append(value[:10])
        return max(values) if values else None

    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    for row in usable:
        if not any(str(row.get(field) or "").strip() for field in ("published_at", "first_seen_at", "fetched_at")):
            row["first_seen_at"] = captured_at

    future_records = []
    undated_records = []
    if target_date:
        if window_status:
            future_count = int(data.get("excluded_future_count") or 0)
            undated_count = int(data.get("excluded_undated_count") or 0)
            future_records = [{} for _ in range(future_count)]
            undated_records = [{} for _ in range(undated_count)]
        else:
            undated_records = [
                row for row in usable
                if not visible_date(row)
            ]
            future_records = [
                row for row in usable
                if visible_date(row) and visible_date(row) > target_date
            ]
        usable = [
            row for row in usable
            if visible_date(row) and visible_date(row) <= target_date
        ]
    admitted = [row for row in usable if _within_cutoff(row, source_cutoff)]
    cutoff_excluded_count = len(usable) - len(admitted)
    usable = admitted
    if result.get("ok") and not usable and cutoff_excluded_count and not future_records and not undated_records:
        return {
            "status": "succeeded", "quality_status": "passed", "quality_state": "normal_empty",
            "target_date": target_date, "source_id": source_id,
            "source_cutoff_at": source_cutoff.isoformat(), "cutoff_excluded_count": cutoff_excluded_count,
            "written_count": 0,
        }
    if not result.get("ok") or not usable:
        root_causes = []
        historical_target = bool(target_date and target_date < datetime.now().date().isoformat())
        if window_status == "empty" and target_date:
            root_causes.append(make_root_cause(
                "news.target_date_source_not_ready",
                layer="source_fact",
                message=(
                    f"资讯窗口 {target_date} 没有可用历史观测。"
                    + ("该日期已视为来源边界，不重复重试。" if historical_target else "当前日期仍可重试。")
                ),
                retryable=not historical_target,
                action_id="retry_news_for_target_date" if not historical_target else None,
                details={
                    "target_date": target_date,
                    "source_id": source_id,
                    "window_status": window_status,
                    "historical_target": historical_target,
                    "excluded_future_count": len(future_records),
                },
            ))
        elif not future_records and not undated_records:
            source_error = str(result.get("error") or "资讯源未返回可用记录").strip()
            root_causes.append(make_root_cause(
                "news.source_read_failed",
                layer="source_fact",
                message=f"资讯源未返回目标日可用记录：{source_error}",
                retryable=True,
                action_id="retry_news_for_target_date" if target_date else "retry_news_source",
                details={
                    "target_date": target_date,
                    "source_id": source_id,
                    "provider_ok": bool(result.get("ok")),
                    "record_count": len(records),
                },
            ))
        if target_date and future_records:
            root_causes.append(make_root_cause(
                "news.target_date_source_not_ready",
                layer="source_fact",
                message=(
                    f"资讯源当前只返回 {len(future_records)} 条晚于目标日 {target_date} 的记录。"
                    + ("该历史目标日没有可用历史观测，不重复重试。" if historical_target else "")
                ),
                retryable=not historical_target,
                action_id="retry_news_for_target_date" if not historical_target else None,
                details={
                    "target_date": target_date,
                    "future_record_count": len(future_records),
                    "historical_target": historical_target,
                },
            ))
        if target_date and undated_records:
            root_causes.append(make_root_cause(
                "news.target_date_undated_records",
                layer="source_fact",
                message=f"有 {len(undated_records)} 条资讯缺少发布时间和系统首见时间，不能进入历史目标日。",
                retryable=False,
                action_id="review_news_date_scope",
                details={"target_date": target_date, "undated_record_count": len(undated_records)},
            ))
        historical_source_boundary = bool(
            target_date
            and historical_target
            and (future_records or window_status == "empty")
        )
        return {
            "status": "not_applicable" if historical_source_boundary else "degraded",
            "source_id": source_id,
            "source_cutoff_at": source_cutoff.isoformat(),
            "cutoff_excluded_count": cutoff_excluded_count,
            "quality_status": "not_applicable" if historical_source_boundary else (
                "source_not_ready"
                if target_date and (future_records or window_status == "empty")
                else "source_incomplete"
            ),
            "quality_state": "not_applicable" if historical_source_boundary else "source_incomplete",
            "target_date": target_date,
            "excluded_future_count": len(future_records),
            "root_causes": root_causes,
            "repair_actions": collect_repair_actions(root_causes),
            "error": (
                "历史目标日没有可用资讯观测，已按资讯源边界处理。"
                if historical_source_boundary
                else result.get("error") or "news response has no usable text for target date"
            ),
            "attempted_sources": data.get("attempted_sources") or [],
        }
    write_result = upsert_news_records(
        usable,
        source_id=source_id,
        data_version="router_v2",
        quality_status="passed",
    )
    root_causes = []
    archive_result: dict[str, Any] = {"status": "deferred_until_linkage"}
    if target_date and future_records:
        root_causes.append(make_root_cause(
            "news.future_records_excluded",
            layer="date_scope",
            message=f"已排除 {len(future_records)} 条晚于目标日 {target_date} 的资讯。",
            retryable=False,
            action_id="review_news_date_scope",
            details={"target_date": target_date, "future_record_count": len(future_records)},
        ))
    if target_date and undated_records:
        root_causes.append(make_root_cause(
            "news.target_date_undated_records",
            layer="source_fact",
            message=f"已排除 {len(undated_records)} 条缺少发布时间和系统首见时间的资讯。",
            retryable=False,
            action_id="review_news_date_scope",
            details={"target_date": target_date, "undated_record_count": len(undated_records)},
        ))
    return {
        "status": "succeeded" if write_result["written_count"] and archive_result.get("status") != "failed" else "degraded",
        "quality_status": "passed" if not root_causes else "source_incomplete",
        "target_date": target_date,
        "excluded_future_count": len(future_records),
        "source_cutoff_at": source_cutoff.isoformat(),
        "cutoff_excluded_count": cutoff_excluded_count,
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
        "source_id": source_id,
        "write": write_result,
        "archive": archive_result,
        "latest_date": source.get("latest_date"),
    }



def _run_datahubco_news_daily_update(config: dict[str, Any] | None = None, *, on_news_ids=None, observation_batch_id=None) -> dict[str, Any]:
    """Read each configured source up to the run's fixed cutoff.

    Historical gaps are deferred. The daily closeout requests its target day
    only and advances each source's cutoff after durable ownership and a complete read/write.
    """

    config = config or {}
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    from contextlib import nullcontext
    from app.db.connection import get_v2_db_path
    from app.news_policy.live_snapshot import observe_batch
    observation = (observe_batch(get_v2_db_path().parent/'news_observation.sqlite3', observation_batch_id, 'collection')
                   if observation_batch_id else nullcontext())
    with observation:
        result = collect_news_incremental(
            cutoff_at=_news_source_cutoff(config).isoformat(), on_news_ids=on_news_ids)
    imported_status = str(result.get("status") or "failed")
    if imported_status == "empty":
        return {
            **result,
            "status": "succeeded",
            "quality_status": "passed",
            "quality_state": "normal_empty",
            "normal_empty": True,
            "import_status": imported_status,
            "target_date": target_date,
        }
    return {
        **result,
        "target_date": target_date,
        "import_status": imported_status,
    }



def _run_market_snapshot_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    trade_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    result = (
        build_market_snapshot(
            trade_date=trade_date,
            sector_source_id=CHOICE_SECTOR_SOURCE_ID,
        )
        if trade_date
        else build_market_snapshot(sector_source_id=CHOICE_SECTOR_SOURCE_ID)
    )
    if not result.get("ok"):
        return {
            "status": "degraded",
            "error": result.get("error") or "market snapshot failed",
        }
    snapshot = result.get("data") or {}
    saved = upsert_market_snapshot(snapshot, snapshot_type="close")
    return {
        "status": "succeeded" if snapshot.get("status") == "passed" else "degraded",
        "snapshot_id": saved.get("snapshot_id"),
        "trade_date": saved.get("trade_date"),
        "market_status": saved.get("market_status"),
        "quality_flags": saved.get("quality_flags") or [],
    }



def _resolve_overseas_fact_window(config: dict[str, Any]) -> tuple[str, str]:
    start_date = str(
        config.get("start_date")
        or config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10]
    end_date = str(
        config.get("end_date")
        or config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or start_date
        or ""
    ).strip()[:10]
    return start_date, end_date



def _run_overseas_fact_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    start_date, end_date = _resolve_overseas_fact_window(config)
    if not start_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "quality_state": "blocked",
            "error_code": "overseas_fact_date_required",
            "error": "海外事实任务缺少开始日期。",
        }
    try:
        result = fetch_overseas_facts(start_date, end_date)
        persisted = persist_overseas_facts(result)
    except Exception as exc:
        return {
            "status": "failed",
            "quality_status": "failed",
            "quality_state": "failed",
            "error_code": "overseas_fact_update_failed",
            "error": str(exc)[:500],
            "start_date": start_date,
            "end_date": end_date,
        }
    status = str(result.get("status") or "failed")
    quality_state = str(result.get("quality_state") or persisted.get("quality_state") or status)
    return {
        **persisted,
        "status": status,
        "quality_status": status,
        "quality_state": quality_state,
        "start_date": result.get("start_date") or start_date,
        "end_date": result.get("end_date") or end_date,
        "source_results": result.get("source_results") or [],
    }



def _run_overseas_fact_metrics_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    start_date, end_date = _resolve_overseas_fact_window(config)
    if not start_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "quality_state": "blocked",
            "error_code": "overseas_fact_metrics_date_required",
            "error": "海外事实派生指标任务缺少开始日期。",
        }
    try:
        return materialize_overseas_fact_metrics(start_date, end_date)
    except Exception as exc:
        return {
            "status": "failed",
            "quality_status": "failed",
            "quality_state": "failed",
            "error_code": "overseas_fact_metrics_update_failed",
            "error": str(exc)[:500],
            "start_date": start_date,
            "end_date": end_date,
        }



def _run_overseas_fact_context_linkage_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    start_date, end_date = _resolve_overseas_fact_window(config)
    if not start_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "quality_state": "blocked",
            "error_code": "overseas_fact_context_date_required",
            "error": "海外事实关联任务缺少开始日期。",
        }
    try:
        return materialize_overseas_fact_context_links(start_date, end_date)
    except Exception as exc:
        return {
            "status": "failed",
            "quality_status": "failed",
            "quality_state": "failed",
            "error_code": "overseas_fact_context_linkage_failed",
            "error": str(exc)[:500],
            "start_date": start_date,
            "end_date": end_date,
        }



def _run_theme_score_snapshot_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    kwargs: dict[str, Any] = {
        "domain_ids": list(config.get("theme_domain_ids") or []),
        "themes_per_domain": int(config.get("theme_limit") or 20),
        "max_workers": int(config.get("theme_workers") or 2),
        "universe_snapshot_id": config.get("analysis_universe_snapshot_id"),
        "analysis_cutoff": config.get("analysis_cutoff"),
    }
    fact_date = config.get("analysis_as_of_date") or config.get("end_date")
    if fact_date:
        kwargs["fact_date"] = fact_date
    if bool(config.get("persist_stock_scores", False)):
        kwargs.update(
            {
                "stock_limit": int(config.get("analysis_stock_limit") or 5),
                "persist_stock_scores": True,
                "universe_snapshot_id": config.get("analysis_universe_snapshot_id"),
            }
        )
    if config.get("persist_trade_signals") is not None:
        kwargs["persist_trade_signals"] = config.get("persist_trade_signals")
    result = run_theme_score_snapshot_batch(**kwargs)
    if result.get("status") in {"partial", "failed", "degraded"}:
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.theme_score_partial",
                layer="derived_snapshot",
                message="题材评分或个股 Alpha 快照存在部分失败，通常表示源事实或评分输入仍不完整。",
                retryable=True,
                action_id="retry_theme_score_snapshot",
                details={
                    "candidate_count": result.get("candidate_count", 0),
                    "failed_count": result.get("failed_count", 0),
                    "stock_partial_count": result.get("stock_snapshot_partial_count", 0),
                    "alpha_partial_count": result.get("alpha_stock_snapshot_partial_count", 0),
                },
            ),
        )
    return result



def _run_trade_signal_snapshot_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    kwargs: dict[str, Any] = {
        "domain_ids": list(config.get("theme_domain_ids") or []),
        "themes_per_domain": int(config.get("theme_limit") or 20),
        "max_workers": int(config.get("theme_workers") or 2),
        "stock_limit": int(config.get("analysis_stock_limit") or 5),
        "universe_snapshot_id": config.get("analysis_universe_snapshot_id"),
        "analysis_cutoff": config.get("analysis_cutoff"),
    }
    fact_date = config.get("analysis_as_of_date") or config.get("end_date")
    if fact_date:
        kwargs["fact_date"] = fact_date
    result = run_trade_signal_snapshot_batch(**kwargs)
    if result.get("status") in {"partial", "failed", "degraded"}:
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.trade_signal_partial",
                layer="derived_snapshot",
                message="动作信号部分生成，依赖的题材评分、个股 Alpha 或行情输入存在缺口。",
                retryable=True,
                action_id="retry_trade_signal_snapshot",
                details={
                    "candidate_count": result.get("candidate_count", 0),
                    "trade_signal_partial_count": result.get("trade_signal_snapshot_partial_count", 0),
                    "trade_signal_failed_count": result.get("trade_signal_snapshot_failed_count", 0),
                },
            ),
        )
    return result



def _run_theme_stage_snapshot_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    return run_theme_stage_snapshot_batch(
        domain_ids=list(config.get("theme_domain_ids") or []),
        themes_per_domain=int(config.get("theme_limit") or 20),
        universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
        as_of=config.get("analysis_as_of_date") or config.get("end_date"),
        analysis_cutoff=config.get("analysis_cutoff"),
    )



def _run_chain_opportunity_snapshot_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    result = run_chain_opportunity_snapshot_batch(
        domain_ids=list(config.get("theme_domain_ids") or []),
        nodes_per_domain=int(config.get("chain_node_limit") or 200),
        universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
        as_of=config.get("analysis_as_of_date") or config.get("end_date"),
        analysis_cutoff=config.get("analysis_cutoff"),
    )
    if result.get("status") in {"partial", "failed", "degraded"}:
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.chain_opportunity_partial",
                layer="derived_snapshot",
                message="产业链机会评分部分完成，至少一个节点缺少可用的产业、市场或个股输入。",
                retryable=True,
                action_id="retry_chain_opportunity_snapshot",
                details={
                    "candidate_count": result.get("candidate_count", 0),
                    "partial_count": result.get("partial_count", 0),
                    "failed_count": result.get("failed_count", 0),
                },
            ),
        )
    return result



def _run_market_discovery_anomaly_snapshot(
    config: dict[str, Any] | None = None,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    config = config or {}
    task_names = ["market_discovery_anomaly_snapshot"]

    def report(progress: dict[str, Any]) -> None:
        if not run_id:
            return
        _persist_pipeline_progress(
            run_id,
            task_names,
            {},
            status="running",
            current_task=task_names[0],
            details={"market_discovery_progress": progress},
        )

    return run_sector_anomaly_snapshot_batch(
        trade_date=str(config.get("market_discovery_trade_date") or config.get("start_date") or ""),
        sector_type=str(config.get("market_discovery_sector_type") or "all"),
        profile_id=str(config.get("market_discovery_profile_id") or "market_confirmation"),
        sector_limit=int(config.get("market_discovery_sector_limit") or 5000),
        sector_source_id=config.get("market_discovery_sector_source_id"),
        progress_callback=report if run_id else None,
    )



def _run_financial_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    financial_mode = str(config.get("financial_mode") or "full_gap_refill").strip().lower()
    as_of = config.get("financial_as_of") or config.get("end_date")
    start_period = config.get("financial_start_period")
    end_period = config.get("financial_end_period")
    max_symbols = int(config.get("financial_max_symbols") or 5000)
    if financial_mode == "daily_incremental" and not start_period and not end_period:
        # Daily core runs should not replay every historical report period.
        # Use only the latest due period; the dedicated financial refill flow
        # remains responsible for old multi-period gaps.
        coverage = get_financial_coverage(as_of=as_of, detail_limit=0)
        periods = [
            str(row.get("report_period") or "")
            for row in (coverage.get("report_periods") or [])
            if str(row.get("report_period") or "").strip()
        ]
        latest_period = max(periods) if periods else None
        if latest_period:
            start_period = latest_period
            end_period = latest_period
        max_symbols = min(max_symbols, 500)
    try:
        job = create_financial_coverage_gap_job(
            as_of=as_of,
            start_period=start_period,
            end_period=end_period,
            max_symbols=max_symbols,
            max_retries=int(config.get("max_retries") or 1),
        )
    except ValueError as exc:
        message = str(exc)
        if (
            "No financial coverage gap" in message
            or "No repairable financial stock gap" in message
            or "No due financial report periods" in message
        ):
            return {
                "status": "skipped",
                "reason": message,
                "external_request_count": 0,
            }
        return {
            "status": "degraded",
            "error": message,
            "external_request_count": 0,
        }

    def read_financial_state(current_job: dict[str, Any]) -> tuple[
        dict[str, Any],
        dict[str, Any],
        dict[str, Any],
        list[str],
        list[dict[str, Any]],
        list[str],
        list[str],
    ]:
        current_summary = current_job.get("summary") or {}
        current_coverage = current_summary.get("coverage_after") or current_summary.get("coverage_before") or {}
        current_source_observations = [
            item
            for key in ("source_no_observation", "source_missing_cells")
            for item in (current_summary.get(key) or [])
            if isinstance(item, dict)
        ]
        current_exception_sync = sync_financial_exception_cases(
            current_coverage,
            source_run_id=str(current_job.get("job_id") or "") or None,
            source_observations=current_source_observations,
        )
        current_missing_overdue = list(current_coverage.get("missing_overdue_stock_codes") or [])
        current_exception_cases = list(current_exception_sync.get("cases") or [])
        current_active_exceptions = [
            item
            for item in current_exception_cases
            if str(item.get("resolution_state") or "") in {"detected", "searching", "confirmed", "manual_review"}
        ]
        current_exception_codes = {
            str(item.get("object_key") or "").strip()
            for item in current_active_exceptions
            if str(item.get("object_key") or "").strip()
        }
        current_isolated_missing = [
            code for code in current_missing_overdue if str(code) in current_exception_codes
        ]
        current_unresolved_missing = [
            code for code in current_missing_overdue if str(code) not in current_exception_codes
        ]
        return (
            current_summary,
            current_coverage,
            current_exception_sync,
            current_missing_overdue,
            current_active_exceptions,
            current_isolated_missing,
            current_unresolved_missing,
        )

    execute_coverage_gap_job(job["job_id"])
    final_job = get_coverage_gap_job(job["job_id"]) or job
    (
        summary,
        coverage,
        exception_sync,
        missing_overdue,
        active_exception_cases,
        isolated_missing,
        unresolved_missing,
    ) = read_financial_state(final_job)
    retry_trace = {
        "enabled": str(config.get("profile") or "").strip().lower() in AUTOMATIC_SOURCE_RETRY_PROFILES,
        "attempted": False,
        "rounds": 0,
        "before_status": final_job.get("status"),
        "after_status": final_job.get("status"),
        "job_id": final_job.get("job_id"),
        "skipped_reason": None,
    }
    missing_overdue_count = int(coverage.get("missing_overdue_count") or len(missing_overdue))
    source_failed_count = int(coverage.get("source_failed_count") or 0)
    has_unisolated_overdue = bool(unresolved_missing) or (
        missing_overdue_count > 0 and not active_exception_cases
    )
    retryable_financial_gap = bool(
        final_job.get("status") == "failed"
        or not coverage
        or source_failed_count > 0
        or has_unisolated_overdue
    )
    if (
        retry_trace["enabled"]
        and final_job.get("status") in {"partial", "failed"}
        and AUTOMATIC_SOURCE_RETRY_ROUNDS > 0
        and retryable_financial_gap
    ):
        retry_trace["attempted"] = True
        try:
            execute_coverage_gap_job(final_job["job_id"])
            retry_trace["rounds"] = AUTOMATIC_SOURCE_RETRY_ROUNDS
            final_job = get_coverage_gap_job(final_job["job_id"]) or final_job
            retry_trace["after_status"] = final_job.get("status")
            (
                summary,
                coverage,
                exception_sync,
                missing_overdue,
                active_exception_cases,
                isolated_missing,
                unresolved_missing,
            ) = read_financial_state(final_job)
        except Exception as exc:
            retry_trace["error"] = f"{exc.__class__.__name__}: {exc}"[:500]
    elif retry_trace["enabled"] and final_job.get("status") == "partial":
        retry_trace["skipped_reason"] = "known_exception_or_reported_incomplete"
    root_causes = []
    exception_codes = {
        str(item.get("object_key") or "").strip()
        for item in active_exception_cases
        if str(item.get("object_key") or "").strip()
    }
    if isolated_missing:
        root_causes.append(make_root_cause(
            "financial.known_exception",
            layer="exception_ledger",
            message=f"有 {len(isolated_missing)} 只股票的目标财务报告期未从已验收来源观测到，已隔离为待核验特殊情况，不影响其他数据域运行。",
            retryable=False,
            blocking=False,
            action_id="investigate_data_exceptions",
            details={
                "case_ids": [str(item.get("case_id")) for item in active_exception_cases if item.get("case_id")],
                "stock_codes": sorted(exception_codes),
                "isolated_missing_stock_codes": sorted({str(code) for code in isolated_missing}),
                "resolution_states": sorted({str(item.get("resolution_state")) for item in active_exception_cases}),
            },
        ))
    reported_incomplete = int(coverage.get("reported_incomplete_count") or 0)
    if unresolved_missing:
        root_causes.append(make_root_cause(
            "financial.missing_overdue",
            layer="source_fact",
            message=f"有 {len(unresolved_missing)} 只股票超过披露期限仍缺少财务记录，尚未归入已知特殊情况。",
            retryable=True,
            action_id="retry_financial_symbols",
            details={"stock_codes": unresolved_missing},
        ))
    if reported_incomplete:
        root_causes.append(make_root_cause(
            "financial.reported_incomplete",
            layer="source_fact",
            message=f"有 {reported_incomplete} 只股票已披露但必需字段不完整。",
            retryable=False,
            action_id="review_financial_fields",
            details={"reported_incomplete_count": reported_incomplete},
        ))
    quality_status = (
        "source_incomplete"
        if unresolved_missing or int(coverage.get("reported_incomplete_count") or 0) > 0 or final_job.get("status") == "failed"
        else "known_exception"
        if active_exception_cases
        else "passed"
    )
    return {
        "job_id": final_job["job_id"],
        "status": final_job["status"],
        "quality_status": quality_status,
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
        "summary": summary,
        "external_request_count": summary.get("request_count", final_job.get("total_count", 0)),
        "financial_mode": financial_mode,
        "automatic_retry": retry_trace,
        "exception_cases": exception_sync,
    }



def _run_historical_theme_v2_score_batch(config: dict[str, Any], run_id: str) -> dict[str, Any]:
    def on_progress(progress: dict[str, Any]) -> None:
        _persist_pipeline_progress(
            run_id,
            HISTORICAL_THEME_V2_BATCH_TASKS,
            {},
            status="running",
            current_task="historical_theme_v2_score_batch",
            current_started_at=None,
            details={"historical_theme_v2_score_batch": progress},
        )

    return run_historical_theme_v2_batch(
        start_date=str(config.get("start_date") or ""),
        end_date=str(config.get("end_date") or ""),
        domain_id=str(config.get("historical_theme_v2_domain_id") or ""),
        universe_snapshot_id=str(config.get("historical_theme_v2_universe_snapshot_id") or "") or None,
        lookback_sessions=int(config.get("historical_theme_v2_lookback_sessions") or 20),
        resume=bool(config.get("historical_theme_v2_resume", True)),
        progress_callback=on_progress,
    )



def _run_historical_analysis_materialization_batch(config: dict[str, Any], run_id: str) -> dict[str, Any]:
    def on_progress(progress: dict[str, Any]) -> None:
        _persist_pipeline_progress(
            run_id,
            HISTORICAL_ANALYSIS_BATCH_TASKS,
            {},
            status="running",
            current_task="historical_analysis_materialization_batch",
            current_started_at=None,
            details={"historical_analysis_materialization_batch": progress},
        )

    return run_historical_analysis_batch(
        start_date=str(config.get("start_date") or ""),
        end_date=str(config.get("end_date") or ""),
        domain_id=str(config.get("historical_analysis_domain_id") or ""),
        universe_snapshot_id=str(config.get("historical_analysis_universe_snapshot_id") or "") or None,
        lookback_sessions=int(config.get("historical_analysis_lookback_sessions") or 20),
        resume=bool(config.get("historical_analysis_resume", True)),
        progress_callback=on_progress,
    )



def _run_theme_score_history_warmup(
    config: dict[str, Any] | None = None,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Build the target's prior score window before rerunning downstream analysis."""

    config = config or {}
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10]
    try:
        warmup_start, warmup_end = _theme_score_history_warmup_window(target_date)
    except (TypeError, ValueError) as exc:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "theme_score_history_warmup_window_invalid",
            "error": str(exc),
            "trade_date": target_date or None,
        }

    domain_ids = [
        str(item).strip()
        for item in (config.get("theme_domain_ids") or [])
        if str(item).strip()
    ]
    if not domain_ids:
        domain_ids = [
            str(item.get("domain_id") or "").strip()
            for item in list_domains()
            if str(item.get("domain_id") or "").strip()
        ]
    if not domain_ids:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "theme_score_history_warmup_domain_missing",
            "error": "题材评分历史暖机没有可处理的领域。",
            "trade_date": warmup_end,
        }

    domain_results: list[dict[str, Any]] = []
    for domain_id in list(dict.fromkeys(domain_ids)):
        try:
            result = run_historical_theme_v2_batch(
                start_date=warmup_start,
                end_date=warmup_end,
                domain_id=domain_id,
                universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
                lookback_sessions=20,
                resume=True,
            )
            domain_results.append({
                "domain_id": domain_id,
                "status": str(result.get("status") or "failed"),
                "trade_date_count": int(result.get("processed_date_count") or result.get("total_dates") or 0),
                "coverage": result.get("coverage") or {},
                "excluded_before_effective_from": list(result.get("excluded_before_effective_from") or []),
                "date_results": list(result.get("date_results") or []),
                "writes_performed": bool(result.get("writes_performed")),
                "future_data_used": bool(result.get("future_data_used")),
                "blocking_reasons": list(result.get("blocking_reasons") or []),
            })
        except Exception as exc:
            domain_results.append({
                "domain_id": domain_id,
                "status": "failed",
                "error": f"{exc.__class__.__name__}: {exc}"[:300],
                "blocking_reasons": ["theme_score_history_warmup_failed"],
                "writes_performed": False,
                "future_data_used": False,
            })

    statuses = {str(item.get("status") or "failed") for item in domain_results}
    status = "succeeded" if statuses == {"succeeded"} else "failed" if statuses == {"failed"} else "partial"
    result = {
        "status": status,
        "quality_status": "passed" if status == "succeeded" else status,
        "trade_date": warmup_end,
        "warmup_start_date": warmup_start,
        "warmup_end_date": warmup_end,
        "prior_sessions": THEME_SCORE_HISTORY_WARMUP_PRIOR_SESSIONS,
        "domain_count": len(domain_results),
        "domain_results": domain_results,
        "writes_performed": any(bool(item.get("writes_performed")) for item in domain_results),
        "future_data_used": any(bool(item.get("future_data_used")) for item in domain_results),
    }
    if status != "succeeded":
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.theme_score_history_warmup_failed",
                layer="derived_snapshot",
                message="题材评分历史窗口未能完整暖机，阶段及其下游结果不会被伪造成完整。",
                retryable=True,
                action_id="materialize_theme_score_history",
                details={
                    "target_date": warmup_end,
                    "warmup_start_date": warmup_start,
                    "domain_results": domain_results,
                },
            ),
        )
    return result



MARKET_ENVIRONMENT_LOOKBACK_SESSIONS = 20



def _market_breadth_completeness(row: dict[str, Any]) -> tuple[int, int, int, str]:
    required_fields = ("amount", "up_count", "down_count", "limit_up_count", "limit_down_count")
    complete_count = sum(row.get(field) is not None for field in required_fields)
    quality_rank = int(str(row.get("quality_status") or "") in {"passed", "verified"})
    source_rank = int(str(row.get("source_id") or "") == MARKET_ENVIRONMENT_BACKFILL_SOURCE_ID)
    return complete_count, quality_rank, source_rank, str(row.get("fetched_at") or "")



def _run_market_environment_inputs_backfill(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Materialize the target's recent breadth window from stored daily facts."""

    config = config or {}
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10]
    if not target_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "market_environment_target_date_required",
            "error": "市场环境输入回填需要明确目标交易日。",
        }
    try:
        target = date.fromisoformat(target_date)
    except ValueError:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "market_environment_target_date_invalid",
            "error": f"市场环境输入回填目标日无效：{target_date}",
            "trade_date": target_date,
        }

    calendar_dates = get_open_trade_dates(
        (target - timedelta(days=90)).isoformat(),
        target_date,
        market="CN_A_SHARE",
    )
    if target_date not in calendar_dates:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "market_environment_target_date_not_open",
            "error": f"目标日 {target_date} 不在 A 股开市日历中。",
            "trade_date": target_date,
        }
    window_dates = calendar_dates[-MARKET_ENVIRONMENT_LOOKBACK_SESSIONS:]
    result = backfill_market_environment_from_stock_daily(
        start_date=window_dates[0],
        end_date=target_date,
        dry_run=False,
    )
    result.update(
        {
            "trade_date": target_date,
            "lookback_sessions": len(window_dates),
            "lookback_start_date": window_dates[0],
            "lookback_end_date": target_date,
        }
    )
    return result



def _run_market_environment_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10]
    all_rows = list_market_breadth_records(
        end_date=target_date or None,
        limit=500,
    )
    if target_date:
        target_rows = [
            row for row in all_rows
            if str(row.get("trade_date") or "").strip()[:10] == target_date
        ]
        if not target_rows:
            return {
                "status": "blocked",
                "quality_status": "blocked",
                "error_code": "market_breadth_target_date_missing",
                "error": f"市场环境需要目标日 {target_date} 的市场宽度事实，当前没有可用记录。",
                "trade_date": target_date,
            }
        selected_target = max(target_rows, key=_market_breadth_completeness)
        selected_source_id = str(selected_target.get("source_id") or "").strip()
        rows = [
            row for row in all_rows
            if not selected_source_id or str(row.get("source_id") or "").strip() == selected_source_id
        ][:MARKET_ENVIRONMENT_LOOKBACK_SESSIONS]
    else:
        latest_date = max(
            str(row.get("trade_date") or "").strip()[:10]
            for row in all_rows
            if str(row.get("trade_date") or "").strip()
        ) if all_rows else ""
        latest_rows = [
            row for row in all_rows
            if str(row.get("trade_date") or "").strip()[:10] == latest_date
        ]
        selected_target = max(latest_rows, key=_market_breadth_completeness) if latest_rows else {}
        selected_source_id = str(selected_target.get("source_id") or "").strip()
        rows = [
            row for row in all_rows
            if not selected_source_id or str(row.get("source_id") or "").strip() == selected_source_id
        ][:MARKET_ENVIRONMENT_LOOKBACK_SESSIONS]
    if not rows:
        return {
            "status": "degraded" if not target_date else "blocked",
            "quality_status": "blocked",
            "error_code": "market_breadth_history_empty",
            "error": "market environment requires stored market breadth history",
            "trade_date": target_date or None,
        }
    try:
        effective_date = target_date or str(rows[0].get("trade_date") or "").strip()[:10]
        expected_window = get_open_trade_dates(
            (date.fromisoformat(effective_date) - timedelta(days=90)).isoformat(),
            effective_date, market="CN_A_SHARE",
        )[-MARKET_ENVIRONMENT_LOOKBACK_SESSIONS:]
        missing_history_dates = []
        if expected_window:
            rows = [row for row in rows if str(row.get("trade_date") or "")[:10] in expected_window]
            observed_dates = {str(row.get("trade_date") or "")[:10] for row in rows}
            missing_history_dates = sorted(set(expected_window) - observed_dates)
        index_return, index_history = _benchmark_context(effective_date)
        score = compute_market_environment_score(
            rows,
            index_return=index_return,
            index_history=index_history,
        )
        score.setdefault("source_quality", {})["market_breadth_window"] = {
            "expected_dates": expected_window, "missing_dates": missing_history_dates,
        }
        if missing_history_dates:
            score["quality_status"] = "partial"
            score["source_quality"]["quality_status"] = "partial"
            score["missing_items"] = list(dict.fromkeys([
                *(score.get("missing_items") or []), "market_breadth_history_window",
            ]))
        from app.scoring.context import analysis_cutoff_for_date
        score["as_of"] = datetime.fromisoformat(analysis_cutoff_for_date(
            effective_date, config.get("analysis_cutoff"))).replace(microsecond=0).isoformat()
        saved = persist_market_environment_score(score)
    except (TypeError, ValueError) as exc:
        return {
            "status": "degraded",
            "quality_status": "blocked",
            "error_code": "market_environment_score_failed",
            "error": str(exc),
            "trade_date": target_date or None,
        }
    root_causes = []
    missing_items = score.get("missing_items") or []
    if missing_items:
        root_causes.append(make_root_cause(
            "market_environment.input_missing",
            layer="derived_snapshot",
            message="市场环境评分缺少部分历史输入。",
            retryable=True,
            action_id="backfill_market_environment_inputs",
            details={
                "missing_items": missing_items,
                "data_warnings": score.get("data_warnings") or [],
                "history_count": len(rows),
                "missing_history_dates": missing_history_dates,
                "source_id": selected_source_id or None,
            },
        ))
    saved_quality_status = saved.get("quality_status") or ("partial" if missing_items else "passed")
    return {
        "status": "succeeded" if score.get("quality_status") == "passed" else "partial",
        "quality_status": saved_quality_status,
        "quality_state": "passed" if not missing_items else "warmup",
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
        "snapshot_id": saved.get("snapshot_id"),
        "trade_date": saved.get("trade_date"),
        "total_score": saved.get("total_score"),
        "regime_label": saved.get("regime_label"),
        "confidence": saved.get("confidence"),
        "missing_items": score.get("missing_items") or [],
        "data_warnings": score.get("data_warnings") or [],
        "history_count": len(rows),
        "source_id": selected_source_id or None,
    }



def _bind_analysis_scope(
    config: dict[str, Any],
    market_environment_result: dict[str, Any] | None,
) -> dict[str, Any]:
    """Bind analysis materialization to one effective date and strict scope."""
    environment = market_environment_result if isinstance(market_environment_result, dict) else {}
    trade_date = str(environment.get("trade_date") or "").strip()[:10]
    requested = str(config.get("analysis_as_of_date") or config.get("universe_as_of_date") or config.get("end_date") or "")[:10]
    if requested and trade_date and requested != trade_date:
        return {"status": "blocked", "error_code": "analysis_target_date_mismatch", "trade_date": trade_date,
                "requested_date": requested, "error": "market environment must use the requested analysis date"}
    if not trade_date:
        return {
            "status": "blocked",
            "error_code": "analysis_trade_date_missing",
            "error": "market environment did not produce an effective trade date",
        }

    explicit_snapshot_id = str(config.get("analysis_universe_snapshot_id") or "").strip()
    scope = (
        resolve_universe_scope(explicit_snapshot_id)
        if explicit_snapshot_id
        else resolve_universe_scope_for_trade_date(
            trade_date,
            market=str(config.get("universe_market") or "A_SHARE").strip() or "A_SHARE",
        )
    )
    scope_date = str(
        (scope.get("snapshot") or {}).get("as_of_date")
        or scope.get("trade_date")
        or ""
    ).strip()[:10]
    if scope_date and scope_date != trade_date:
        return {
            "status": "blocked",
            "error_code": "analysis_scope_date_mismatch",
            "trade_date": trade_date,
            "scope_date": scope_date,
            "scope": scope,
            "error": "analysis universe scope date must match the effective market environment date",
        }
    if not scope.get("is_strict"):
        return {
            "status": "blocked",
            "error_code": "analysis_universe_scope_not_strict",
            "trade_date": trade_date,
            "scope": scope,
            "error": "analysis materialization requires a completed, verified universe snapshot with verified historical state",
        }

    config["analysis_as_of_date"] = trade_date
    config["analysis_universe_snapshot_id"] = scope.get("universe_snapshot_id")
    return {
        "status": "ready",
        "trade_date": trade_date,
        "universe_snapshot_id": scope.get("universe_snapshot_id"),
        "scope": scope,
    }



def _run_standard_news_daily_update(config: dict[str, Any] | None = None, *, rematch_current_graph=False, observation_batch_id=None) -> dict[str, Any]:
    """Process only durable collection manifests or explicit graph-rematch scope."""
    config = config or {}
    target_date = str(
        config.get("analysis_as_of_date") or config.get("universe_as_of_date")
        or config.get("end_date") or ""
    ).strip()[:10]
    if not target_date:
        return {"status": "blocked", "quality_status": "blocked",
                "error_code": "news.standard_target_date_required",
                "writes_performed": False, "cleanup_authorized": False}
    news_ids = None if rematch_current_graph else config.get("collected_news_ids")
    if not rematch_current_graph and news_ids is None:
        return {"status": "blocked", "quality_status": "blocked",
                "error_code": "news.collection_scope_required",
                "writes_performed": False, "cleanup_authorized": False}
    if news_ids is not None and (not isinstance(news_ids, list) or any(
        not isinstance(news_id, str) or not news_id.strip() for news_id in news_ids
    )):
        return {"status": "blocked", "quality_status": "blocked",
                "error_code": "news.collection_scope_invalid",
                "writes_performed": False, "cleanup_authorized": False}
    conn = get_conn()
    try:
        before = conn.total_changes
        result = run_configured_daily_news(
            conn, source_cutoff=_news_source_cutoff(config),
            archive_root=get_project_root() / "data" / "archive", news_ids=news_ids,
            rematch_current_graph=rematch_current_graph, observation_batch_id=observation_batch_id)
        changed = conn.total_changes != before
    finally:
        conn.close()
    state = result.get("status")
    status = ("succeeded" if state == "complete" else
              "blocked" if state == "blocked" else "partial")
    return {
        **result, "status": status, "batch_status": state,
        "quality_status": "passed" if status == "succeeded" else status,
        "target_date": target_date,
        "source_scope": "current_graph_unresolved" if rematch_current_graph else "collected_news_ids",
        "formal_score_impact": False,
        "writes_performed": bool(result.get("writes_performed") or changed),
    }



def _run_formal_market_breadth_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write one governed market-width fact after the formal universe stage.

    The task is the default writer for a full-market ``core_daily`` run. The
    explicit date and non-dry-run requirements prevent it from silently
    aggregating stale local rows after an audit-only universe run.
    """

    config = config or {}
    if not bool(config.get("enforce_source_baseline", False)):
        return {
            "status": "blocked",
            "error_code": "source_baseline_required",
            "error": "formal market breadth write requires enforce_source_baseline=true",
        }
    if bool(config.get("universe_daily_dry_run", True)):
        return {
            "status": "blocked",
            "error_code": "formal_universe_write_required",
            "error": "formal market breadth write requires universe_daily_dry_run=false",
        }
    trade_date = str(config.get("universe_as_of_date") or config.get("end_date") or "").strip()
    if not trade_date:
        return {
            "status": "blocked",
            "error_code": "trade_date_required",
            "error": "formal market breadth write requires universe_as_of_date or end_date",
        }
    try:
        return fetch_and_write_market_breadth(trade_date, enforce_baseline=True)
    except ValueError as exc:
        return {
            "status": "blocked",
            "error_code": getattr(exc, "code", "market_breadth_write_rejected"),
            "error": str(exc),
        }



def _run_stock_daily_update(config: dict[str, Any]) -> dict[str, Any]:
    job = create_stock_daily_job(
        symbols=list(config.get("symbols") or []),
        start_date=config.get("start_date"),
        end_date=config.get("end_date"),
        batch_size=int(config.get("batch_size") or 20),
        max_retries=int(config.get("max_retries") or 1),
        job_context={
            "purpose": "scheduler_stock_daily_update",
            "enforce_source_baseline": bool(config.get("enforce_source_baseline", False)),
        },
    )
    execute_stock_daily_job(job["job_id"])
    final_job = get_stock_daily_job(job["job_id"]) or job
    return {
        "job_id": final_job["job_id"],
        "status": final_job["status"],
        "summary": final_job.get("summary") or {},
    }



def _run_stock_fact_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Refresh the three source-fact layers required by V2 stock scoring."""

    config = config or {}
    start_date = str(
        config.get("start_date")
        or config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10]
    end_date = str(
        config.get("end_date")
        or config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or start_date
        or ""
    ).strip()[:10]
    if not start_date or not end_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "stock_fact_trade_date_required",
            "error": "个股评分源事实更新需要有效交易日范围。",
            "writes_performed": False,
        }
    result = refresh_stock_facts(start_date, end_date)
    if result.get("status") != "succeeded":
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.stock_fact_inputs_incomplete",
                layer="source_fact",
                message="个股评分所需的估值、复权因子或资金流源事实未完整写入。",
                retryable=True,
                action_id="retry_stock_fact",
                details={
                    "start_date": start_date,
                    "end_date": end_date,
                    "components": result.get("components") or [],
                },
            ),
        )
    return result



def _run_quality_summary() -> dict[str, Any]:
    return {
        "stock_basic_v2": get_stock_basic_quality(),
        "stock_daily_v2": get_stock_daily_quality(),
        "stock_financial_v2": {
            "coverage": get_financial_coverage(detail_limit=0),
        },
        "choice_sector_daily_canonical_v2": get_system_sector_daily_quality(
            sector_source_id=CHOICE_SECTOR_SOURCE_ID,
        ),
        "market_moneyflow_daily_v2": get_market_moneyflow_quality(),
        "market_breadth_daily_v2": get_market_breadth_quality(),
        "news_policy_raw_v2": get_news_quality(),
        "market_snapshot_daily_v2": get_market_snapshot_quality(),
        "market_environment_snapshot_v2": get_market_environment_quality(),
        "catalyst_event_v2": get_catalyst_event_quality(),
        "theme_score_snapshot_v2": get_theme_score_snapshot_quality(),
        "theme_stage_snapshot_v2": get_theme_stage_snapshot_quality(),
        "chain_opportunity_snapshot_v2": get_chain_opportunity_snapshot_quality(),
        "stock_score_snapshot_v2": get_stock_score_snapshot_quality(),
        "choice_sector_membership_v2": get_choice_full_market_sector_coverage(),
        "market_universe_daily_v2": get_daily_update_quality(),
        "backtest_universe_v2": get_universe_coverage(rule_id="BACKTEST_A", market="A_SHARE"),
    }



def _status_values(value: Any, *, depth: int = 0) -> set[str]:
    """Collect only quality/status markers from a bounded quality payload."""
    if depth > 2:
        return set()
    if isinstance(value, dict):
        result: set[str] = set()
        for key in ("status", "quality_status", "overall_status", "all_quality_domains_status"):
            marker = str(value.get(key) or "").strip().lower()
            if marker:
                result.add(marker)
        for nested in value.values():
            if isinstance(nested, (dict, list)):
                result.update(_status_values(nested, depth=depth + 1))
        return result
    if isinstance(value, list):
        result: set[str] = set()
        for nested in value[:50]:
            result.update(_status_values(nested, depth=depth + 1))
        return result
    return set()



def _classify_target_quality(table_key: str, payload: dict[str, Any]) -> str:
    """Classify only target-day operational input quality for closeout review."""
    if table_key == "market_universe_daily_v2":
        if payload.get("strict_ready") is False or payload.get("blocking_reasons"):
            return "blocked"
        return "passed"
    if table_key == "market_breadth_daily_v2":
        row_count = int(payload.get("row_count") or 0)
        if row_count <= 0:
            return "blocked"
        if int(payload.get("missing_breadth_count") or 0) > 0:
            return "blocked"
        if int(payload.get("missing_limit_count") or 0) > 0:
            return "blocked"
        # Amount and broken-board values are source-capability-dependent. They
        # remain visible as a partial result, but cannot invalidate the day.
        if int(payload.get("missing_amount_count") or 0) > 0:
            return "partial"
        if int(payload.get("missing_broken_board_count") or 0) > 0:
            return "partial"
        return "passed"
    return "passed"



def _run_domain_object_identity_initialize(config: dict[str, Any]) -> dict[str, Any]:
    from app.object_graph.creation import initialize_saved_domain_objects

    domains = config.get("theme_domain_ids") or []
    if not domains:
        raise ValueError("object_identity_domain_required")
    expected = config.get("object_identity_config_hash")
    if expected is not None and len(domains) != 1:
        raise ValueError("pinned_identity_task_requires_one_domain")
    results = [initialize_saved_domain_objects(domain_id, expected_config_hash=expected) for domain_id in domains]
    return {"status": "passed" if all(item["status"] == "passed" for item in results) else "partial",
            "domains": results, "llm_calls": sum(item["llm_calls"] for item in results)}



def _run_domain_object_profile_build(config: dict[str, Any]) -> dict[str, Any]:
    from app.object_graph.building import build_domain_profiles

    domains = config.get("theme_domain_ids") or []
    expected = config.get("object_identity_config_hash")
    if not domains or expected is not None and len(domains) != 1:
        raise ValueError("profile_build_requires_domain_and_matching_config_scope")
    results = [build_domain_profiles(domain, expected_config_hash=expected) for domain in domains]
    return {"status": "passed" if all(r["status"] == "passed" for r in results) else "partial",
            "domains": results, "llm_calls": sum(r["llm_calls"] for r in results)}



def _run_domain_object_graph_complete(config: dict[str, Any]) -> dict[str, Any]:
    from app.object_graph.workflow import complete_domain_graph
    from app.platform_data.queries.common import _resolve_store
    from app.themes.qdc_snapshot_refresh import refresh_domain_snapshots

    domains = config.get("theme_domain_ids") or []
    expected = config.get("object_identity_config_hash")
    if len(domains) != 1 or not expected:
        raise ValueError("graph_completion_requires_one_domain_and_pinned_config")
    result = complete_domain_graph(domains[0], expected_config_hash=expected)
    if isinstance(result, dict) and result.get("status") == "passed":
        try:
            store_path = _resolve_store(None)
        except Exception:
            store_path = None
        if store_path is not None and store_path.exists():
            try:
                snap = refresh_domain_snapshots(
                    domains[0],
                    lookback_days=30,
                    store_path=store_path,
                )
                result = dict(result)
                result["qdc_snapshot_refresh"] = {
                    "status": snap.get("status"),
                    "days_refreshed": len(snap.get("trade_dates") or []),
                    "theme_score_count": int(snap.get("theme_score_count") or 0),
                    "theme_stage_count": int(snap.get("theme_stage_count") or 0),
                    "chain_opportunity_count": int(snap.get("chain_opportunity_count") or 0),
                    "llm_calls": 0,
                }
            except Exception as exc:
                result = dict(result)
                result["qdc_snapshot_refresh"] = {
                    "status": "skipped",
                    "reason": f"{exc.__class__.__name__}: {exc}"[:200],
                    "llm_calls": 0,
                }
        else:
            result = dict(result)
            result["qdc_snapshot_refresh"] = {
                "status": "skipped",
                "reason": "qdc_market_store_unavailable",
                "llm_calls": 0,
            }
    return result



def _run_quality_gap_review(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Review the refreshed source/derived quality without creating new data."""
    config = config or {}
    quality = _run_quality_summary()
    target_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    if target_date:
        target_quality = {
            "market_universe_daily_v2": get_daily_update_quality(as_of_date=target_date),
            "market_breadth_daily_v2": get_market_breadth_quality(trade_date=target_date),
        }
        blocking_tables = []
        attention_tables = []
        target_statuses: dict[str, str] = {}
        for table_key, payload in target_quality.items():
            status = _classify_target_quality(table_key, payload)
            target_statuses[table_key] = status
            if status == "blocked":
                blocking_tables.append(table_key)
            elif status == "partial":
                attention_tables.append(table_key)
        return {
            "status": "blocked" if blocking_tables else "partial" if attention_tables else "succeeded",
            "reviewed_table_count": len(target_quality),
            "blocking_tables": blocking_tables,
            "attention_tables": attention_tables,
            "as_of_date": target_date,
            "quality_scope": "target_date_operational",
            "target_quality": target_quality,
            "target_statuses": target_statuses,
            "historical_quality_ignored_tables": [
                table_key for table_key in quality if table_key not in target_quality
            ],
            "quality_summary": quality,
            "writes_performed": False,
        }
    blocking_tables: list[str] = []
    attention_tables: list[str] = []
    for table_key, payload in quality.items():
        markers = _status_values(payload)
        if markers & {"failed", "blocked", "missing"}:
            blocking_tables.append(table_key)
        elif markers & {"partial", "degraded", "warning", "pending", "attention"}:
            attention_tables.append(table_key)
    return {
        "status": "blocked" if blocking_tables else "partial" if attention_tables else "succeeded",
        "reviewed_table_count": len(quality),
        "blocking_tables": blocking_tables,
        "attention_tables": attention_tables,
        "as_of_date": target_date,
        "quality_scope": "full_quality",
        "quality_summary": quality,
        "writes_performed": False,
    }



def _run_daily_brief_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build the same read-only brief used by the dashboard after analysis settles."""
    config = config or {}
    trade_date = str(
        config.get("analysis_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()[:10] or None
    domain_ids = list(dict.fromkeys(
        str(item).strip() for item in (config.get("theme_domain_ids") or []) if str(item).strip()
    ))
    targets: list[str | None] = domain_ids or [None]
    briefs: list[dict[str, Any]] = []
    input_diagnostics: list[str] = []
    for domain_id in targets:
        result = build_daily_research_brief(
            trade_date=trade_date,
            domain_id=domain_id,
            limit=8,
            as_of=config.get("analysis_cutoff"),
            text_as_of=config.get("text_observation_cutoff"),
            universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
        )
        if not result.get("ok") or not isinstance(result.get("data"), dict):
            briefs.append({
                "domain_id": domain_id,
                "status": "failed",
                "error": result.get("error") or "daily brief unavailable",
            })
            input_diagnostics.append(
                f"{domain_id or '全市场'}：简报构建失败，无法读取当日输入"
            )
            continue
        data = result["data"]
        domain = data.get("domain") or {}
        risk_flags = data.get("risk_flags") or []
        risk_flag_codes = [
            str(item.get("code") or "")
            for item in risk_flags
            if isinstance(item, dict) and str(item.get("code") or "").strip()
        ]
        market = data.get("market") or {}
        text_impact = domain.get("text_impact") or {}
        text_objects = text_impact.get("objects") or []
        text_relation_count = sum(len(item.get("items") or []) for item in text_objects)
        shared_impact_count = len((text_impact.get("shared") or {}).get("impacts") or [])
        briefs.append({
            "domain_id": domain_id,
            "trade_date": data.get("trade_date"),
            "status": data.get("status") or "blocked",
            "theme_count": domain.get("theme_count", 0),
            "opportunity_count": domain.get("opportunity_count", 0),
            "signal_count": domain.get("signal_count", 0),
            "research_event_count": domain.get("research_event_count", 0),
            "risk_flag_count": len(risk_flags) if isinstance(risk_flags, list) else 0,
            "writes_performed": bool(data.get("writes_performed", False)),
            "text_impact_status": text_impact.get("status") or "missing",
            "text_relation_count": text_relation_count,
            "shared_impact_count": shared_impact_count,
        })
        input_diagnostics.append(
            f"{domain_id or '全市场'}：{data.get('status') or 'blocked'}；"
            f"市场={market.get('quality_status') or 'missing'}；"
            f"题材={domain.get('theme_count', 0)}、产业链={domain.get('opportunity_count', 0)}、"
            f"信号={domain.get('signal_count', 0)}；"
            f"文本读取={text_impact.get('status') or 'missing'}、关联={text_relation_count}、共享影响={shared_impact_count}（不计入量化评分）；"
            f"风险标记={','.join(risk_flag_codes) if risk_flag_codes else '无'}"
        )
    statuses = {str(item.get("status") or "failed") for item in briefs}
    overall_status = (
        "failed" if statuses & {"failed"}
        else "blocked" if statuses & {"blocked"}
        else "partial" if statuses & {"partial"}
        else "succeeded"
    )
    result = {
        "status": overall_status,
        "trade_date": trade_date,
        "scope": "selected_domains" if domain_ids else "all_domains",
        "domain_count": len(briefs),
        "briefs": briefs,
        "input_diagnostics": input_diagnostics,
        "writes_performed": False,
    }
    if overall_status in {"partial", "blocked", "failed"}:
        attach_root_cause(
            result,
            make_root_cause(
                "analysis.daily_brief_input_incomplete",
                layer="derived_snapshot",
                message="每日投研简报读取到的题材、产业链或动作信号不是全量可用。",
                retryable=True,
                blocking=overall_status in {"blocked", "failed"},
                action_id="retry_daily_brief",
                details={
                    "trade_date": trade_date,
                    "domain_count": len(briefs),
                    "partial_domain_count": sum(item.get("status") == "partial" for item in briefs),
                    "blocked_domain_count": sum(item.get("status") in {"blocked", "failed"} for item in briefs),
                },
            ),
        )
    return result



def _daily_closeout_input_gate(results: dict[str, Any]) -> dict[str, Any]:
    """Require same-day universe and Choice stages before analysis can run.

    A partial Choice result is usable for analysis of the complete subset, but
    it must remain visible in the closeout status. Missing or blocked Choice
    stages must never let downstream tasks reuse an older sector slice.
    """
    universe = results.get("market_universe_daily_update")
    if isinstance(universe, dict) and universe.get("status") == "succeeded":
        gate = {
            "status": "ready",
            "target_date": str(universe.get("as_of_date") or "")[:10] or None,
            "universe_snapshot_id": universe.get("snapshot_id"),
        }
        choice_membership = results.get(CHOICE_SECTOR_TASK)
        choice_canonical = results.get(CHOICE_SECTOR_CANONICAL_TASK)
        choice_started = CHOICE_SECTOR_TASK in results or CHOICE_SECTOR_CANONICAL_TASK in results
        if choice_started and not (
            isinstance(choice_membership, dict) and isinstance(choice_canonical, dict)
        ):
            gate.update({
                "status": "blocked",
                "error_code": "choice_sector_pipeline_not_ready",
                "error": "Choice 板块成员和 canonical 更新尚未同时形成结果，暂不读取旧交易日板块结果生成分析。",
                "choice_sector": {"status": "blocked", "membership_status": "pending", "canonical_status": "pending"},
            })
        elif isinstance(choice_membership, dict) and isinstance(choice_canonical, dict):
            choice_results = [choice_membership, choice_canonical]
            choice_statuses = [str(item.get("status") or "blocked") for item in choice_results]
            choice_status = (
                "blocked"
                if any(value in {"failed", "blocked"} for value in choice_statuses)
                else "partial"
                if any(value in {"partial", "degraded"} for value in choice_statuses)
                else "ready"
            )
            gate["choice_sector"] = {
                "status": choice_status,
                "membership_status": choice_statuses[0],
                "canonical_status": choice_statuses[1],
                "as_of_date": choice_canonical.get("as_of_date") or choice_membership.get("as_of_date"),
            }
            canonical_date = str(choice_canonical.get("as_of_date") or "")[:10]
            same_day_canonical_ready = (
                canonical_date == gate["target_date"]
                and str(choice_canonical.get("status") or "") in {"succeeded", "partial"}
            )
            if choice_status == "blocked" and same_day_canonical_ready:
                # The canonical stage is explicitly materialized for the
                # current date.  A membership request timeout must not force
                # the closeout to reread an older sector slice.
                gate["choice_sector"].update({
                    "status": "partial",
                    "degradation": "membership_timeout_same_day_canonical_ready",
                })
                gate["warnings"] = ["choice_sector_pipeline_partial"]
            elif choice_status == "blocked":
                gate.update({
                    "status": "blocked",
                    "error_code": "choice_sector_pipeline_not_ready",
                    "error": "Choice 板块成员或 canonical 更新未成功，暂不读取旧交易日板块结果生成分析。",
                })
            elif choice_status == "partial":
                gate["warnings"] = ["choice_sector_pipeline_partial"]
        return gate
    if isinstance(universe, dict) and universe.get("status") == "skipped_no_trade":
        return {
            "status": "not_applicable",
            "quality_state": "not_applicable",
            "error_code": "target_date_not_open",
            "error": "目标日不是 A 股开市日，本轮每日闭环不适用。",
            "target_date": universe.get("as_of_date"),
            "universe_status": "skipped_no_trade",
        }
    universe = universe if isinstance(universe, dict) else {}
    return {
        "status": "blocked",
        "quality_state": str(universe.get("quality_state") or "blocked"),
        "error_code": "daily_closeout_core_data_not_ready",
        "error": "每日闭环的核心宇宙更新未成功，暂不读取旧交易日数据生成分析。",
        "target_date": str(universe.get("as_of_date") or "")[:10] or None,
        "universe_status": str(universe.get("status") or "missing"),
        "universe_error": universe.get("error_message") or universe.get("error"),
    }



def _closeout_stage_status(results: dict[str, Any], task_names: list[str]) -> str:
    values = [
        str((results.get(task) or {}).get("status") or "blocked")
        for task in task_names
    ]
    if any(value in {"failed", "blocked"} for value in values):
        return "blocked"
    if any(value in {"partial", "degraded", "warning"} for value in values):
        return "partial"
    return "passed"



def _build_daily_closeout_gate(results: dict[str, Any]) -> dict[str, Any]:
    data_tasks = [
        "source_audit_fast",
        "market_universe_daily_update",
        "market_universe_quality_scan",
        "market_breadth_formal_update",
        CHOICE_SECTOR_TASK,
        CHOICE_SECTOR_CANONICAL_TASK,
        DATAHUBCO_NEWS_DAILY_TASK,
        "financial_update",
        "market_snapshot_update",
    ]
    analysis_tasks = [
        "market_environment_update",
        STANDARD_NEWS_TASK,
        "theme_score_snapshot_update",
        "theme_stage_snapshot_update",
        "chain_opportunity_snapshot_update",
        "trade_signal_snapshot_update",
    ]
    non_trading_target = (results.get("market_universe_daily_update") or {}).get("status") == "skipped_no_trade"
    data_status = "not_applicable" if non_trading_target else _closeout_stage_status(results, data_tasks)
    gap_result = results.get("quality_gap_review") or {}
    gap_status = (
        "not_applicable"
        if non_trading_target
        else "blocked" if gap_result.get("status") == "blocked"
        else "partial" if gap_result.get("status") in {"partial", "degraded"}
        else "passed"
    )
    analysis_status = "not_applicable" if non_trading_target else _closeout_stage_status(results, analysis_tasks)
    brief_result = results.get("daily_brief_update") or {}
    brief_status = (
        "not_applicable"
        if non_trading_target
        else "blocked" if brief_result.get("status") in {"failed", "blocked"}
        else "partial" if brief_result.get("status") in {"partial", "degraded"}
        else "passed"
    )
    stages = {
        "data_refresh": data_status,
        "gap_review": gap_status,
        "analysis_snapshot": analysis_status,
        "daily_brief": brief_status,
    }
    blocking_reasons = [
        f"{name}_blocked"
        for name, status in stages.items()
        if status == "blocked"
    ]
    attention_items = [
        f"{name}_partial"
        for name, status in stages.items()
        if status == "partial"
    ]
    root_causes = collect_root_causes(results)
    return {
        "version": "daily_closeout_gate_v2",
        "status": (
            "not_applicable"
            if non_trading_target
            else "blocked" if blocking_reasons
            else "partial" if attention_items
            else "passed"
        ),
        "stages": stages,
        "blocking_reasons": blocking_reasons,
        "attention_items": attention_items,
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
        "root_cause_count": len(root_causes),
        "core_input": results.get("daily_closeout_input_gate") or {
            "status": "blocked",
            "error_code": "daily_closeout_input_gate_missing",
            "error": "每日闭环没有形成核心输入门禁记录。",
        },
        "gap_review": {
            "blocking_tables": gap_result.get("blocking_tables") or [],
            "attention_tables": gap_result.get("attention_tables") or [],
        },
        "acceptance": {
            "data_refresh_completed": data_status == "passed",
            "gap_review_completed": gap_status in {"passed", "partial"},
            "analysis_snapshot_completed": analysis_status == "passed",
            "daily_brief_built": brief_status in {"passed", "partial"},
        },
    }



def _run_historical_signal_replay(config: dict[str, Any] | None = None, *, run_id: str) -> dict[str, Any]:
    config = config or {}
    return run_historical_signal_replay(
        run_id=run_id,
        start_date=str(config.get("start_date") or ""),
        end_date=str(config.get("end_date") or ""),
        domain_ids=list(config.get("theme_domain_ids") or []),
        mode=str(config.get("replay_mode") or "strict"),
        horizons=list(config.get("replay_horizons") or [5, 10, 20]),
        universe_snapshot_id=config.get("analysis_universe_snapshot_id"),
    )



def _run_market_universe_daily_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    requested_date = str(
        config.get("universe_as_of_date") or config.get("end_date") or ""
    ).strip()[:10] or None
    job = create_daily_update_job(
        as_of_date=requested_date,
        market=config.get("universe_market") or "A_SHARE",
        dry_run=bool(config.get("universe_daily_dry_run", True)),
    )
    execute_daily_update_job(job["job_id"])
    final_job = get_daily_update_job(job["job_id"]) or job
    status_before_retry = str(final_job.get("status") or "failed")
    error_before_retry = str(final_job.get("error_message") or "").lower()
    target_before_retry = str(
        final_job.get("as_of_date") or requested_date or ""
    ).strip()[:10]
    historical_no_observation = (
        status_before_retry == "failed"
        and bool(target_before_retry)
        and target_before_retry < datetime.now().date().isoformat()
        and any(marker in error_before_retry for marker in ("no rows", "no records", "no data"))
    )
    retry_trace = {
        "enabled": str(config.get("profile") or "").strip().lower() in AUTOMATIC_SOURCE_RETRY_PROFILES,
        "attempted": False,
        "rounds": 0,
        "before_status": status_before_retry,
        "after_status": status_before_retry,
        "job_id": final_job.get("job_id"),
        "skipped_reason": (
            "historical_source_no_observation"
            if historical_no_observation
            else None
        ),
    }
    if (
        retry_trace["enabled"]
        and status_before_retry in {"partial", "failed"}
        and not historical_no_observation
        and AUTOMATIC_SOURCE_RETRY_ROUNDS > 0
    ):
        retry_trace["attempted"] = True
        try:
            execute_daily_update_job(final_job["job_id"])
            retry_trace["rounds"] = AUTOMATIC_SOURCE_RETRY_ROUNDS
            final_job = get_daily_update_job(final_job["job_id"]) or final_job
            retry_trace["after_status"] = final_job.get("status")
        except Exception as exc:
            retry_trace["error"] = f"{exc.__class__.__name__}: {exc}"[:500]
    summary = final_job.get("summary") or {}
    target_resolution = summary.get("target_resolution") or {}
    target_date = str(
        final_job.get("as_of_date")
        or summary.get("target_date")
        or target_resolution.get("calendar_date")
        or requested_date
        or ""
    ).strip()[:10] or None
    if target_date:
        for key in ("universe_as_of_date", "choice_sector_as_of_date", "analysis_as_of_date", "end_date"):
            if not str(config.get(key) or "").strip():
                config[key] = target_date
    status = str(final_job.get("status") or "failed")
    quality_state = "passed" if status == "succeeded" else "source_incomplete"
    root_causes: list[dict[str, Any]] = []
    if status == "skipped_no_trade":
        quality_state = "not_applicable"
        root_causes.append(make_root_cause(
            "universe.target_date_not_open",
            layer="date_scope",
            message=f"目标日 {target_date or requested_date or '-'} 不是 A 股开市日，本轮宇宙更新不适用。",
            retryable=False,
            blocking=False,
            details={
                "target_date": target_date or requested_date,
                "calendar_status": target_resolution.get("calendar_status"),
            },
        ))
    elif status == "failed":
        error_message = str(final_job.get("error_message") or summary.get("error") or "").strip()
        observation = classify_source_attempts([
            {
                "status": "degraded" if any(marker in error_message.lower() for marker in ("no rows", "no records", "no data")) else "failed",
                "error": "empty_result" if any(marker in error_message.lower() for marker in ("no rows", "no records", "no data")) else error_message,
            }
        ])
        historical_target = bool(target_date and target_date < datetime.now().date().isoformat())
        if observation == "source_no_observation" and historical_target:
            quality_state = "source_incomplete"
            root_code = "universe.source_no_observation"
            message = f"目标日 {target_date} 的宇宙来源未返回可用记录，历史缺口不会反复重试。"
            retryable = False
            action_id = None
        elif observation == "source_no_observation":
            quality_state = "source_not_ready"
            root_code = "universe.source_not_ready"
            message = f"目标日 {target_date or '-'} 的宇宙来源尚未返回可用记录，可能尚未发布。"
            retryable = True
            action_id = "retry_market_universe"
        else:
            quality_state = "source_incomplete"
            root_code = "universe.source_read_failed"
            message = "核心宇宙来源读取失败，无法生成当日严格作用域。"
            retryable = True
            action_id = "retry_market_universe"
        root_causes.append(make_root_cause(
            root_code,
            layer="source_fact",
            message=f"{message}{(' ' + error_message) if error_message else ''}"[:500],
            retryable=retryable,
            blocking=True,
            action_id=action_id,
            details={
                "target_date": target_date,
                "source_classification": observation,
                "error": error_message,
            },
        ))
    elif status == "partial":
        history_state = summary.get("stages", {}).get("history_state") or {}
        quality_state = "source_incomplete"
        root_causes.append(make_root_cause(
            "universe.historical_state_incomplete",
            layer="historical_state",
            message="历史名称、ST 或停牌状态未完整验证，当前宇宙只能作为部分结果。",
            retryable=True,
            blocking=True,
            action_id="retry_market_universe",
            details={
                "target_date": target_date,
                "history_state_status": history_state.get("status"),
                "history_state_quality": history_state.get("quality_status"),
                "failed_dates": history_state.get("failed_dates") or [],
            },
        ))
    return {
        "job_id": final_job["job_id"],
        "status": status,
        "quality_state": quality_state,
        "as_of_date": final_job.get("as_of_date") or target_date,
        "snapshot_id": final_job.get("snapshot_id"),
        "summary": summary,
        "error_message": final_job.get("error_message"),
        "automatic_retry": retry_trace,
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
    }



def _run_choice_sector_membership_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    target_date = str(
        config.get("choice_sector_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()
    if not target_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "choice_sector_target_date_required",
            "error": "Choice 板块成员更新需要明确目标交易日。",
            "root_causes": [{
                "code": "choice_sector.target_date_required",
                "layer": "date_scope",
                "message": "Choice 板块成员更新没有绑定目标交易日。",
                "retryable": False,
                "blocking": True,
            }],
        }
    return run_choice_sector_daily_update(
        as_of_date=target_date,
        write=not bool(config.get("choice_sector_dry_run", False)),
        max_retries=int(config.get("choice_sector_max_retries") or 2),
    )



def _run_choice_sector_canonical_update(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    target_date = str(
        config.get("choice_sector_as_of_date")
        or config.get("universe_as_of_date")
        or config.get("end_date")
        or ""
    ).strip()
    if not target_date:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "error_code": "choice_sector_target_date_required",
            "error": "Choice 板块指标更新需要明确目标交易日。",
            "root_causes": [{
                "code": "choice_sector.target_date_required",
                "layer": "date_scope",
                "message": "Choice 板块指标更新没有绑定目标交易日。",
                "retryable": False,
                "blocking": True,
            }],
        }
    return run_choice_sector_canonical_daily_update(
        as_of_date=target_date,
        write=not bool(config.get("choice_sector_dry_run", False)),
    )



def _run_market_universe_quality_scan(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    scan_scope = str(
        config.get("universe_scan_scope")
        or ("target_day" if config.get("profile") == "core_daily" else "rolling_window")
    ).strip().lower()
    if scan_scope == "target_day":
        target_date = str(
            config.get("universe_as_of_date")
            or config.get("universe_scan_end_date")
            or config.get("end_date")
            or ""
        ).strip()
        if not target_date:
            return {
                "status": "blocked",
                "error_code": "target_date_required",
                "error": "target-day quality gate requires a resolved universe_as_of_date or end_date",
                "scan_scope": scan_scope,
            }
        scan_start_date = target_date
        scan_end_date = target_date
        scan_max_dates = 1
    else:
        target_date = None
        scan_start_date = config.get("universe_scan_start_date")
        scan_end_date = config.get("universe_scan_end_date") or config.get("end_date")
        scan_max_dates = int(config.get("universe_scan_max_dates") or 31)
    scan = create_daily_quality_scan_job(
        start_date=scan_start_date,
        end_date=scan_end_date,
        market=config.get("universe_market") or "A_SHARE",
        max_dates=scan_max_dates,
    )
    execute_daily_quality_scan_job(scan["job_id"])
    final_scan = get_daily_quality_scan_job(scan["job_id"]) or scan
    retry_summary: dict[str, Any] = {}
    if bool(config.get("universe_auto_retry", False)) and final_scan.get("status") == "succeeded":
        retried = create_retry_jobs_from_daily_quality_scan(
            final_scan["job_id"],
            dry_run=bool(config.get("universe_retry_dry_run", True)),
        )
        created_jobs = list(retried.get("retry_jobs_created") or [])
        refreshed_scan = execute_retry_jobs_and_refresh_scan(
            final_scan["job_id"],
            created_jobs,
        )
        retry_summary = {
            "created_count": len(created_jobs),
            "job_ids": [job["job_id"] for job in created_jobs],
            "skipped_active_dates": retried.get("retry_skipped_active_dates") or [],
            "dry_run": bool(config.get("universe_retry_dry_run", True)),
            "refresh_applied": bool(
                ((refreshed_scan or {}).get("summary") or {})
                .get("retry_execution", {})
                .get("refresh_applied")
            ),
        }
        final_scan = refreshed_scan or get_daily_quality_scan_job(scan["job_id"]) or retried
    summary = final_scan.get("summary") or {}
    date_results = list(summary.get("date_results") or [])
    target_result = next(
        (item for item in date_results if target_date and str(item.get("as_of_date"))[:10] == target_date[:10]),
        None,
    )
    summary = dict(summary)
    summary["scan_scope"] = scan_scope
    if target_date:
        summary["target_date"] = target_date[:10]
        summary["target_gate"] = {
            "target_date": target_date[:10],
            "quality_status": (target_result or {}).get("quality_status"),
            "strict_ready": bool((target_result or {}).get("strict_ready")),
            "passed": (target_result or {}).get("quality_status") == "passed",
            "blocking_reasons": list((target_result or {}).get("blocking_reasons") or []),
        }
    if scan_scope == "target_day":
        target_passed = bool((summary.get("target_gate") or {}).get("passed"))
        overall_status = "succeeded" if target_passed else "partial"
    else:
        overall_status = "succeeded" if summary.get("overall_quality_status") == "passed" else "partial"
    return {
        "job_id": final_scan["job_id"],
        "status": overall_status if final_scan.get("status") == "succeeded" else final_scan.get("status"),
        "scan_status": final_scan.get("status"),
        "summary": summary,
        "retry": retry_summary,
        "error_message": final_scan.get("error_message"),
    }

