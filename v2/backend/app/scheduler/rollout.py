from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_official_history_scope, get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.scheduler.runs import list_pipeline_runs


MIN_REQUIRED_DATES = 3
EXPECTED_BREADTH_FLAGS = {
    "derived_from_stock_daily_v2",
    "source_capability_gap:broken_board_count",
}


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _target_date(run: dict[str, Any]) -> str | None:
    config = _mapping(run.get("config"))
    summary = _mapping(run.get("summary"))
    breadth = _mapping(summary.get("market_breadth_formal_update"))
    raw = _text(config.get("universe_as_of_date") or breadth.get("trade_date"))
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        return None


def _stage(run: dict[str, Any], task_name: str) -> dict[str, Any]:
    return _mapping(_mapping(run.get("summary")).get(task_name))


def _target_quality(scan_summary: dict[str, Any], target_date: str) -> dict[str, Any]:
    """Resolve the target-day gate without confusing it with a rolling audit.

    New core runs persist an explicit ``target_gate``.  The date-result
    fallback makes existing runs immediately re-evaluable when their scan
    window already contains the target date.  The final legacy fallback keeps
    old fixtures and pre-split runs compatible.
    """

    explicit = _mapping(scan_summary.get("target_gate"))
    if explicit:
        return {
            "quality_status": _text(explicit.get("quality_status")),
            "strict_ready": bool(explicit.get("strict_ready")),
            "passed": bool(explicit.get("passed")),
            "blocking_reasons": [str(item) for item in (explicit.get("blocking_reasons") or [])],
            "source": "target_gate",
        }

    for item in scan_summary.get("date_results") or []:
        if not isinstance(item, dict):
            continue
        if _text(item.get("as_of_date"))[:10] != target_date:
            continue
        return {
            "quality_status": _text(item.get("quality_status")),
            "strict_ready": bool(item.get("strict_ready")),
            "passed": _text(item.get("quality_status")) == "passed",
            "blocking_reasons": [str(value) for value in (item.get("blocking_reasons") or [])],
            "source": "rolling_date_result",
        }

    # Pre-split stored runs did not persist date-level results.  A passing
    # overall result remains the only compatible evidence for those records.
    if _text(scan_summary.get("overall_quality_status")) == "passed":
        return {
            "quality_status": "passed",
            "strict_ready": True,
            "passed": True,
            "blocking_reasons": [],
            "source": "legacy_overall_result",
        }
    return {
        "quality_status": _text(scan_summary.get("overall_quality_status")) or None,
        "strict_ready": False,
        "passed": False,
        "blocking_reasons": [],
        "source": "missing_target_result",
    }


def _evaluate_run(run: dict[str, Any], target_date: str) -> dict[str, Any]:
    universe = _stage(run, "market_universe_daily_update")
    breadth = _stage(run, "market_breadth_formal_update")
    scan = _stage(run, "market_universe_quality_scan")
    universe_summary = _mapping(universe.get("summary"))
    scan_summary = _mapping(scan.get("summary"))
    target_quality = _target_quality(scan_summary, target_date)
    flags = [str(item) for item in (breadth.get("quality_flags") or [])]
    missing_pct = breadth.get("read", {}).get("missing_pct_change_count") if isinstance(breadth.get("read"), dict) else None
    missing_amount = breadth.get("read", {}).get("missing_amount_count") if isinstance(breadth.get("read"), dict) else None
    written_count = breadth.get("write", {}).get("written_count") if isinstance(breadth.get("write"), dict) else None

    strict_checks = {
        "run_succeeded": _text(run.get("status")) == "succeeded",
        "universe_succeeded": _text(universe.get("status")) == "succeeded",
        "universe_verified": _text(universe_summary.get("quality_status")) == "verified",
        "breadth_succeeded": _text(breadth.get("status")) == "succeeded",
        "breadth_date_matches": _text(breadth.get("trade_date"))[:10] == target_date,
        "breadth_inputs_complete": missing_pct == 0 and missing_amount == 0,
        "breadth_written_once": written_count == 1,
        "scan_succeeded": _text(scan.get("status")) == "succeeded",
        "scan_passed": bool(target_quality.get("passed")),
        "breadth_quality_explained": (
            _text(breadth.get("quality_status")) == "passed" and not flags
        ) or (
            _text(breadth.get("quality_status")) == "partial"
            and "source_capability_gap:broken_board_count" in flags
            and set(flags).issubset(EXPECTED_BREADTH_FLAGS)
        ),
    }
    operational_checks = {
        **strict_checks,
        "run_completed": _text(run.get("status")) in {"succeeded", "partial"},
        "scan_completed": _text(scan.get("status")) in {"succeeded", "partial"},
    }
    hard_gate_checks = {
        key: value
        for key, value in operational_checks.items()
        if key not in {"run_succeeded", "scan_succeeded"}
    }
    core_gate_passed = all(hard_gate_checks.values())
    return {
        "run_id": _text(run.get("run_id")),
        "target_date": target_date,
        "status": "passed" if core_gate_passed else "failed",
        "core_gate_passed": core_gate_passed,
        "checks": operational_checks,
        "hard_gate_checks": hard_gate_checks,
        "breadth_quality": _text(breadth.get("quality_status")) or None,
        "breadth_flags": flags,
        "run_status": _text(run.get("status")) or None,
        "target_quality": target_quality,
        "rolling_quality_status": _text(scan_summary.get("overall_quality_status")) or None,
        "snapshot_id": _text(universe.get("snapshot_id")) or None,
        "error_message": run.get("error_message"),
    }


def _fact_counts(dates: list[str]) -> tuple[dict[str, int], list[str]]:
    if not dates:
        return {}, []
    init_db()
    placeholders = ",".join("?" for _ in dates)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT trade_date, COUNT(*) AS row_count
            FROM market_breadth_daily_v2
            WHERE source_id='derived/stock_daily_v2'
              AND trade_date IN ({placeholders})
            GROUP BY trade_date
            """,
            dates,
        ).fetchall()
    finally:
        conn.close()
    counts = {str(row["trade_date"]): int(row["row_count"] or 0) for row in rows}
    duplicate_dates = sorted(date_key for date_key, count in counts.items() if count != 1 and count > 1)
    return counts, duplicate_dates


def get_core_daily_rollout_assessment(*, limit: int = 100) -> dict[str, Any]:
    runs = [
        run
        for run in list_pipeline_runs(limit=max(30, min(int(limit), 100)))
        if _text(_mapping(run.get("config")).get("profile")) == "core_daily"
        and _mapping(run.get("config")).get("formal_market_breadth_write") is True
    ]
    by_date: dict[str, dict[str, Any]] = {}
    for run in runs:
        target = _target_date(run)
        if target and target not in by_date:
            by_date[target] = run

    latest_date = max(by_date) if by_date else None
    expected_dates: list[str] = []
    calendar_status = "not_checked"
    if latest_date:
        try:
            open_dates = get_open_trade_dates("2000-01-01", latest_date, market="CN_A_SHARE")
            expected_dates = [date_key for date_key in open_dates if date_key <= latest_date][-MIN_REQUIRED_DATES:]
            calendar_status = "ready" if expected_dates else "empty"
        except (ValueError, OSError):
            calendar_status = "unavailable"

    evaluations = [
        _evaluate_run(by_date[target], target)
        for target in expected_dates
        if target in by_date
    ]
    evaluation_by_date = {item["target_date"]: item for item in evaluations}
    missing_dates = [target for target in expected_dates if target not in evaluation_by_date]
    failed_dates = [item["target_date"] for item in evaluations if item["status"] != "passed"]
    fact_counts, duplicate_fact_dates = _fact_counts(expected_dates)
    missing_fact_dates = [target for target in expected_dates if fact_counts.get(target, 0) == 0]
    fact_integrity_passed = not missing_fact_dates and not duplicate_fact_dates and len(expected_dates) == MIN_REQUIRED_DATES
    qualifying_count = sum(item["status"] == "passed" for item in evaluations)
    all_runs_passed = len(evaluations) == MIN_REQUIRED_DATES and qualifying_count == MIN_REQUIRED_DATES
    continuity_passed = len(expected_dates) == MIN_REQUIRED_DATES and not missing_dates
    can_review_rollout = all_runs_passed and continuity_passed and fact_integrity_passed

    next_actions: list[str] = []
    if not expected_dates:
        status = "blocked"
        decision = "no_observation"
        next_actions = ["select_valid_trade_date_for_core_acceptance"]
        recommendation = "暂无可评估的核心每日灰度记录，先完成至少一个真实交易日的显式验收。"
    elif can_review_rollout:
        status = "ready_for_manual_review"
        decision = "manual_review"
        next_actions = [
            "review_recent_core_dates",
            "repair_rolling_audit_attention_dates_separately",
            "keep_automatic_rollout_disabled",
        ]
        recommendation = "已达到人工评估默认日更的门槛，但系统不会自动开启；请人工确认后再单独决定是否放量。"
    elif failed_dates:
        status = "blocked"
        decision = "fix_or_rerun"
        next_actions = [
            "inspect_failed_date_hard_gate_reasons",
            "repair_or_rerun_failed_target_date",
            "verify_single_fact_row_after_retry",
        ]
        recommendation = "已有灰度日期存在任务、输入或质量解释失败，先处理失败日期，不建议继续放量。"
    else:
        status = "observing"
        decision = "continue_observation"
        next_actions = ["run_next_real_trade_date_core_acceptance"]
        recommendation = f"当前已通过 {qualifying_count}/{MIN_REQUIRED_DATES} 个连续交易日，继续执行显式灰度验收。"

    return {
        "status": status,
        "decision": decision,
        "recommendation": recommendation,
        "next_actions": next_actions,
        "auto_enable_allowed": False,
        "minimum_required_dates": MIN_REQUIRED_DATES,
        "qualifying_date_count": qualifying_count,
        "observed_date_count": len(evaluations),
        "latest_target_date": latest_date,
        "calendar_status": calendar_status,
        "expected_dates": expected_dates,
        "missing_dates": missing_dates,
        "failed_dates": failed_dates,
        "fact_counts": fact_counts,
        "missing_fact_dates": missing_fact_dates,
        "duplicate_fact_dates": duplicate_fact_dates,
        "fact_integrity_passed": fact_integrity_passed,
        "evaluations": evaluations,
    }


def _evaluate_daily_closeout_run(run: dict[str, Any], target_date: str) -> dict[str, Any]:
    summary = _mapping(run.get("summary"))
    closeout = _mapping(summary.get("closeout_gate"))
    stages = _mapping(closeout.get("stages"))
    core_input = _mapping(closeout.get("core_input"))
    scope_gate = _mapping(summary.get("analysis_scope_gate"))
    stage_names = ("data_refresh", "gap_review", "analysis_snapshot", "daily_brief")
    checks = {
        "run_completed": _text(run.get("status")) in {"succeeded", "partial"},
        "closeout_gate_present": bool(closeout),
        "data_refresh_completed": _text(stages.get("data_refresh")) not in {"", "blocked"},
        "gap_review_completed": _text(stages.get("gap_review")) not in {"", "blocked"},
        "analysis_snapshot_completed": _text(stages.get("analysis_snapshot")) not in {"", "blocked"},
        "daily_brief_completed": _text(stages.get("daily_brief")) not in {"", "blocked"},
        "analysis_scope_ready": _text(scope_gate.get("status")) == "ready",
    }
    operational_passed = all(checks.values())
    strict_passed = operational_passed and _text(closeout.get("status")) == "passed" and _text(run.get("status")) == "succeeded"
    stage_status = {name: _text(stages.get(name)) or "missing" for name in stage_names}
    return {
        "run_id": _text(run.get("run_id")),
        "target_date": target_date,
        "status": "passed" if strict_passed else "partial" if operational_passed else "failed",
        "operational_passed": operational_passed,
        "strict_passed": strict_passed,
        "run_status": _text(run.get("status")) or None,
        "closeout_status": _text(closeout.get("status")) or None,
        "stage_status": stage_status,
        "analysis_scope_status": _text(scope_gate.get("status")) or None,
        "analysis_scope_error": _text(scope_gate.get("error_code")) or None,
        "core_input_status": _text(core_input.get("status")) or None,
        "core_input_error": _text(core_input.get("error")) or _text(core_input.get("error_code")) or None,
        "core_input_target_date": _text(core_input.get("target_date")) or None,
        "core_input_universe_error": _text(core_input.get("universe_error")) or None,
        "checks": checks,
        "blocking_reasons": [str(item) for item in (closeout.get("blocking_reasons") or [])],
        "attention_items": [str(item) for item in (closeout.get("attention_items") or [])],
        "snapshot_id": _text(scope_gate.get("universe_snapshot_id")) or None,
        "error_message": run.get("error_message"),
    }


def get_daily_closeout_stability_assessment(*, limit: int = 100) -> dict[str, Any]:
    """Assess the latest three trading days of the full daily closeout.

    This is an observation-only gate. Partial stages remain visible and can
    qualify for operational continuity when they are explicitly explained by
    the closeout gate; automatic scheduling is never enabled here.
    """
    runs = [
        run
        for run in list_pipeline_runs(limit=max(30, min(int(limit), 100)))
        if _text(_mapping(run.get("config")).get("profile")) == "daily_closeout"
    ]
    by_date: dict[str, dict[str, Any]] = {}
    for run in runs:
        target = _target_date(run)
        if target and target not in by_date:
            by_date[target] = run

    latest_run_date = max(by_date) if by_date else None
    official_scope = get_official_history_scope(market="CN_A_SHARE")
    official_end_date = _text(official_scope.get("end_date")) or None
    latest_date = (
        min(latest_run_date, official_end_date)
        if latest_run_date and official_end_date
        else official_end_date or latest_run_date
    )
    expected_dates: list[str] = []
    calendar_status = "not_checked"
    if latest_date:
        try:
            open_dates = get_open_trade_dates("2000-01-01", latest_date, market="CN_A_SHARE")
            expected_dates = [date_key for date_key in open_dates if date_key <= latest_date][-MIN_REQUIRED_DATES:]
            calendar_status = "ready" if expected_dates else "empty"
        except (ValueError, OSError):
            calendar_status = "unavailable"

    evaluations = [
        _evaluate_daily_closeout_run(by_date[target], target)
        for target in expected_dates
        if target in by_date
    ]
    evaluation_by_date = {item["target_date"]: item for item in evaluations}
    missing_dates = [target for target in expected_dates if target not in evaluation_by_date]
    failed_dates = [item["target_date"] for item in evaluations if not item["operational_passed"]]
    partial_dates = [item["target_date"] for item in evaluations if item["operational_passed"] and not item["strict_passed"]]
    operational_count = sum(bool(item["operational_passed"]) for item in evaluations)
    strict_count = sum(bool(item["strict_passed"]) for item in evaluations)
    continuity_passed = len(expected_dates) == MIN_REQUIRED_DATES and not missing_dates
    ready_for_manual_review = continuity_passed and operational_count == MIN_REQUIRED_DATES

    if not expected_dates:
        status = "blocked"
        decision = "no_observation"
        recommendation = "暂无完整每日闭环记录，先完成至少一个真实交易日的全市场闭环。"
        next_actions = ["run_next_daily_closeout"]
    elif failed_dates:
        status = "blocked"
        decision = "fix_or_rerun"
        recommendation = "连续闭环仍有阻断日期，先处理失败日期，再继续观察。"
        next_actions = ["inspect_daily_closeout_failed_dates", "rerun_failed_daily_closeout"]
    elif missing_dates:
        status = "observing"
        decision = "continue_observation"
        recommendation = "连续闭环缺少部分官方交易日记录，先补跑缺失日期，再继续观察。"
        next_actions = ["run_next_daily_closeout"]
    elif ready_for_manual_review:
        status = "ready_for_manual_review"
        decision = "manual_review"
        recommendation = "已连续完成 3 个开市日的每日闭环，可进行人工稳定性确认；系统不会自动开启无人值守调度。"
        next_actions = ["review_daily_closeout_dates", "keep_automatic_rollout_disabled"]
    else:
        status = "observing"
        decision = "continue_observation"
        recommendation = f"当前已通过 {operational_count}/{MIN_REQUIRED_DATES} 个连续交易日，继续执行每日闭环。"
        next_actions = ["run_next_daily_closeout"]

    return {
        "status": status,
        "decision": decision,
        "recommendation": recommendation,
        "next_actions": next_actions,
        "auto_enable_allowed": False,
        "minimum_required_dates": MIN_REQUIRED_DATES,
        "operational_qualifying_date_count": operational_count,
        "strict_qualifying_date_count": strict_count,
        "observed_date_count": len(evaluations),
        "latest_target_date": latest_date,
        "official_scope_end_date": official_end_date,
        "ignored_out_of_scope_run_dates": sorted(
            target for target in by_date
            if official_end_date and target > official_end_date
        ),
        "calendar_status": calendar_status,
        "expected_dates": expected_dates,
        "missing_dates": missing_dates,
        "failed_dates": failed_dates,
        "partial_dates": partial_dates,
        "continuity_passed": continuity_passed,
        "evaluations": evaluations,
    }
