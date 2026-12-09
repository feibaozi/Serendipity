"""Primary-source governance for formal V2 market-context writes."""

from __future__ import annotations

from typing import Any, Iterable

from app.data_history.source_baselines import BASELINE_VERSION, get_source_baseline


class SourceBaselineGateError(ValueError):
    """A formal write cannot proceed with the requested source."""

    def __init__(self, code: str, message: str, *, category: str, source_id: str | None = None):
        super().__init__(message)
        self.code = code
        self.category = category
        self.source_id = source_id


def require_approved_baseline(
    category: str,
    source_id: str,
    *,
    baseline_version: str = BASELINE_VERSION,
) -> dict[str, Any]:
    """Return the approved baseline or raise a structured gate error."""

    normalized_category = str(category or "").strip()
    normalized_source = str(source_id or "").strip()
    if not normalized_category:
        raise SourceBaselineGateError(
            "category_missing",
            "Source baseline category is required",
            category=normalized_category,
            source_id=normalized_source or None,
        )
    if not normalized_source:
        raise SourceBaselineGateError(
            "source_missing",
            f"Source id is required for category: {normalized_category}",
            category=normalized_category,
        )

    baseline = get_source_baseline(normalized_category, baseline_version=baseline_version)
    if baseline is None:
        raise SourceBaselineGateError(
            "baseline_missing",
            f"No approved primary source baseline for category: {normalized_category}",
            category=normalized_category,
            source_id=normalized_source,
        )

    if str(baseline.get("operational_status") or "") not in {"ready", "ready_with_warnings"}:
        raise SourceBaselineGateError(
            "baseline_not_ready",
            f"Approved baseline is not operationally ready: {normalized_category}",
            category=normalized_category,
            source_id=normalized_source,
        )

    approved_source = str(baseline.get("primary_source_id") or "")
    if approved_source != normalized_source:
        raise SourceBaselineGateError(
            "source_not_approved",
            f"Source {normalized_source} is not the approved primary source for {normalized_category}; "
            f"expected {approved_source or 'none'}",
            category=normalized_category,
            source_id=normalized_source,
        )

    return {
        "baseline_id": str(baseline.get("baseline_id") or ""),
        "source_probe_job_id": str(baseline.get("source_probe_job_id") or ""),
        "baseline_version": str(baseline.get("baseline_version") or baseline_version),
        "category": normalized_category,
        "primary_source_id": approved_source,
        "operational_status": str(baseline.get("operational_status") or ""),
        "warnings": list(baseline.get("warnings") or []),
    }


def require_approved_baselines(
    selections: Iterable[tuple[str, str]],
    *,
    baseline_version: str = BASELINE_VERSION,
) -> list[dict[str, Any]]:
    """Validate a multi-fact write and return all governance contexts."""

    return [
        require_approved_baseline(category, source_id, baseline_version=baseline_version)
        for category, source_id in selections
    ]

