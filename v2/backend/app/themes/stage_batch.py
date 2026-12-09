from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.domains.catalog import list_domains
from app.themes.service import list_domain_themes
from app.themes.snapshots import list_theme_score_history_as_of
from app.themes.stages import compute_theme_stage, persist_theme_stage_snapshot


def _as_of_date(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value)[:10]
    date.fromisoformat(text)
    return text


def run_theme_stage_snapshot_batch(
    *,
    domain_ids: list[str] | None = None,
    themes_per_domain: int = 20,
    universe_snapshot_id: str | None = None,
    as_of: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    from app.scheduler.quality_contract import collect_repair_actions, dedupe_root_causes

    requested_domains = domain_ids or [
        str(row.get("domain_id")) for row in list_domains() if row.get("domain_id")
    ]
    safe_limit = max(1, min(int(themes_per_domain), 100))
    effective_as_of = _as_of_date(as_of)
    if analysis_cutoff:
        from app.scoring.context import analysis_cutoff_for_date
        analysis_cutoff = analysis_cutoff_for_date(effective_as_of, analysis_cutoff)
    results: list[dict[str, Any]] = []
    for domain_id in requested_domains:
        try:
            theme_result = list_domain_themes(domain_id, stock_limit=1)
            themes = [
                theme
                for theme in ((theme_result.get("data") or {}).get("themes") or [])
                if int(theme.get("stock_count") or 0) > 0
            ][:safe_limit]
        except Exception as exc:
            results.append({"domain_id": domain_id, "status": "failed", "error": str(exc)[:300]})
            continue
        for theme in themes:
            theme_id = str(theme.get("theme_id") or "").strip()
            if not theme_id:
                continue
            try:
                history_result = list_theme_score_history_as_of(
                    domain_id,
                    theme_id,
                    limit=365,
                    as_of=effective_as_of,
                    score_version="theme_mainline_dynamic_v3",
                    target_universe_snapshot_id=universe_snapshot_id,
                    analysis_cutoff=analysis_cutoff,
                )
                history = history_result.get("snapshots") or []
                if not history:
                    results.append({
                        "domain_id": domain_id,
                        "theme_id": theme_id,
                        "status": "skipped",
                        "reason": "theme_score_history_empty",
                        "root_causes": [{
                            "code": "theme_score.history_empty",
                            "layer": "historical_derived",
                            "message": "题材没有可用的历史评分，无法计算阶段。",
                            "retryable": True,
                            "blocking": False,
                            "action_id": "materialize_theme_score_history",
                        }],
                    })
                    continue
                if effective_as_of and not any(
                    str(row.get("snapshot_date") or "")[:10] == effective_as_of
                    for row in history
                ):
                    results.append({
                        "domain_id": domain_id,
                        "theme_id": theme_id,
                        "status": "skipped",
                        "reason": "theme_score_target_date_missing",
                        "root_causes": [{
                            "code": "analysis.theme_score_target_date_missing",
                            "layer": "derived_snapshot",
                            "message": "目标日没有同日题材评分，不能用较早评分冒充目标日阶段。",
                            "retryable": True,
                            "blocking": True,
                            "action_id": "retry_theme_score_snapshot",
                        }],
                    })
                    continue
                if effective_as_of and universe_snapshot_id and not history_result.get("target_scope_match"):
                    results.append({
                        "domain_id": domain_id,
                        "theme_id": theme_id,
                        "status": "skipped",
                        "reason": "theme_score_target_scope_mismatch",
                        "root_causes": [{
                            "code": "analysis.theme_score_target_scope_mismatch",
                            "layer": "derived_snapshot",
                            "message": "目标日题材评分的宇宙作用域不匹配，不能跨作用域生成阶段。",
                            "retryable": True,
                            "blocking": True,
                            "action_id": "retry_theme_score_snapshot",
                        }],
                    })
                    continue
                latest_date = str(history[-1].get("snapshot_date") or "")[:10]
                stage = compute_theme_stage(history, as_of=latest_date)
                saved = persist_theme_stage_snapshot(
                    domain_id,
                    theme_id,
                    str(theme.get("theme_name") or theme_id),
                    stage,
                    score_version=str(history[-1].get("score_version") or "unknown_score"),
                    universe_snapshot_id=universe_snapshot_id,
                )
                results.append({
                    "domain_id": domain_id,
                    "theme_id": theme_id,
                    "theme_name": theme.get("theme_name") or theme_id,
                    "status": "partial" if stage.get("quality_status") != "passed" else "succeeded",
                    "stage_label": saved.get("stage_label"),
                    "snapshot_date": saved.get("snapshot_date"),
                    "stage_snapshot_id": saved.get("stage_snapshot_id"),
                    "quality_status": stage.get("quality_status"),
                    "quality_state": (stage.get("source_quality") or {}).get("quality_state"),
                    "root_causes": [
                        {
                            "code": "theme_score.history_warmup",
                            "layer": "historical_derived",
                            "message": "题材阶段需要至少一个更早的题材评分窗口，当前历史评分不足。",
                            "retryable": True,
                            "blocking": False,
                            "action_id": "materialize_theme_score_history",
                            "details": {"missing_items": (stage.get("source_quality") or {}).get("missing_items") or []},
                        }
                    ] if (stage.get("source_quality") or {}).get("quality_state") == "warmup" else [],
                })
            except Exception as exc:
                results.append({"domain_id": domain_id, "theme_id": theme_id, "status": "failed", "error": f"{exc.__class__.__name__}: {exc}"[:300]})
    status = "succeeded"
    if any(item.get("status") == "failed" for item in results):
        status = "partial" if any(item.get("status") in {"succeeded", "partial"} for item in results) else "failed"
    elif any(item.get("status") in {"partial", "skipped"} for item in results):
        status = "partial"
    root_causes = []
    for item in results:
        for cause in item.get("root_causes") or []:
            enriched = dict(cause)
            affected_tasks = list(enriched.get("affected_tasks") or [])
            if "theme_stage_snapshot_update" not in affected_tasks:
                affected_tasks.append("theme_stage_snapshot_update")
            enriched["affected_tasks"] = affected_tasks
            root_causes.append(enriched)
    root_causes = dedupe_root_causes(root_causes)
    return {
        "status": status,
        "as_of": effective_as_of,
        "domain_count": len(requested_domains),
        "candidate_count": len(results),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "partial_count": sum(item.get("status") == "partial" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "skipped_count": sum(item.get("status") == "skipped" for item in results),
        "root_causes": root_causes,
        "repair_actions": collect_repair_actions(root_causes),
        "results": results,
    }


__all__ = ["run_theme_stage_snapshot_batch"]
