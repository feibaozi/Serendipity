from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EvidenceRef:
    evidence_type: str
    source_id: str | None
    source_label: str
    latest_date: str | None = None
    quality_flags: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_type": self.evidence_type,
            "source_id": self.source_id,
            "source_label": self.source_label,
            "latest_date": self.latest_date,
            "quality_flags": self.quality_flags,
            "detail": self.detail,
        }


def evidence_from_source_summary(source_summary: list[dict[str, Any]], labels: list[str] | None = None) -> list[dict[str, Any]]:
    wanted = set(labels or [])
    refs = []
    for item in source_summary or []:
        label = str(item.get("label") or "")
        if wanted and label not in wanted:
            continue
        refs.append(
            EvidenceRef(
                evidence_type="routed_data_source",
                source_id=item.get("source_id"),
                source_label=label,
                latest_date=item.get("latest_date"),
                quality_flags=list(item.get("quality_flags") or []),
                detail={
                    "ok": bool(item.get("ok")),
                    "source_score": item.get("source_score"),
                    "is_fallback": bool(item.get("is_fallback")),
                    "error": item.get("error"),
                },
            ).to_dict()
        )
    return refs
