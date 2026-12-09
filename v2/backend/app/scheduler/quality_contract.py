"""Shared quality and repair metadata for scheduled pipeline results.

The scheduler historically exposed one ``partial`` status for several
different situations.  This module keeps the execution result small while
giving the closeout gate a stable, deduplicated root-cause vocabulary.
"""

from __future__ import annotations

from typing import Any


QUALITY_STATES = {
    "passed",
    "usable_with_proxy",
    "warmup",
    "source_incomplete",
    "source_not_ready",
    "known_exception",
    "blocked",
    "not_applicable",
}


def make_root_cause(
    code: str,
    *,
    layer: str,
    message: str,
    retryable: bool = False,
    blocking: bool = False,
    action_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a serializable root-cause record for a task result."""

    return {
        "code": str(code).strip(),
        "layer": str(layer).strip(),
        "message": str(message).strip(),
        "retryable": bool(retryable),
        "blocking": bool(blocking),
        "action_id": str(action_id).strip() if action_id else None,
        "details": dict(details or {}),
    }


def dedupe_root_causes(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Keep the first explanation for each code and merge affected tasks."""

    merged: dict[str, dict[str, Any]] = {}
    for item in items or []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        if not code:
            continue
        current = merged.setdefault(code, {**item, "affected_tasks": []})
        for task in item.get("affected_tasks") or []:
            task_text = str(task).strip()
            if task_text and task_text not in current["affected_tasks"]:
                current["affected_tasks"].append(task_text)
        if item.get("action_id") and not current.get("action_id"):
            current["action_id"] = item["action_id"]
    return list(merged.values())


def collect_root_causes(results: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect task-level causes and annotate the task that raised them."""

    causes: list[dict[str, Any]] = []
    for task_name, payload in (results or {}).items():
        if not isinstance(payload, dict):
            continue
        for item in payload.get("root_causes") or []:
            if not isinstance(item, dict):
                continue
            enriched = dict(item)
            affected = list(enriched.get("affected_tasks") or [])
            if task_name not in affected:
                affected.append(task_name)
            enriched["affected_tasks"] = affected
            causes.append(enriched)
    return dedupe_root_causes(causes)


def collect_repair_actions(root_causes: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Turn root causes into stable, user-visible repair actions."""

    actions: dict[str, dict[str, Any]] = {}
    for cause in root_causes or []:
        action_id = str(cause.get("action_id") or "").strip()
        if not action_id:
            continue
        action = actions.setdefault(
            action_id,
            {
                "action_id": action_id,
                "retryable": bool(cause.get("retryable")),
                "blocking": bool(cause.get("blocking")),
                "root_cause_codes": [],
                "affected_tasks": [],
                "details": {},
            },
        )
        code = str(cause.get("code") or "").strip()
        if code and code not in action["root_cause_codes"]:
            action["root_cause_codes"].append(code)
        for task in cause.get("affected_tasks") or []:
            if task not in action["affected_tasks"]:
                action["affected_tasks"].append(task)
        action["retryable"] = action["retryable"] or bool(cause.get("retryable"))
        action["blocking"] = action["blocking"] or bool(cause.get("blocking"))
        action["details"].update(cause.get("details") or {})
    return list(actions.values())


def classify_source_attempts(attempted_sources: list[dict[str, Any]] | None) -> str:
    """Classify an exhausted routed read without treating an empty result as an exception."""

    attempts = [item for item in attempted_sources or [] if isinstance(item, dict)]
    if any(str(item.get("status") or "").strip().lower() == "failed" for item in attempts):
        return "source_read_failed"
    if any(
        str(item.get("status") or "").strip().lower() == "degraded"
        and str(item.get("error") or "").strip().lower() == "empty_result"
        for item in attempts
    ):
        return "source_no_observation"
    if attempts and all(str(item.get("status") or "").strip().lower() == "skipped" for item in attempts):
        return "source_not_implemented"
    return "source_read_failed"


def attach_root_cause(
    result: dict[str, Any],
    cause: dict[str, Any],
) -> dict[str, Any]:
    """Attach one deduplicated cause to a task result and rebuild its actions."""

    causes = dedupe_root_causes([*(result.get("root_causes") or []), cause])
    result["root_causes"] = causes
    result["repair_actions"] = collect_repair_actions(causes)
    return result


__all__ = [
    "QUALITY_STATES",
    "attach_root_cause",
    "classify_source_attempts",
    "collect_repair_actions",
    "collect_root_causes",
    "dedupe_root_causes",
    "make_root_cause",
]
