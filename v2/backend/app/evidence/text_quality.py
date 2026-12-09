from __future__ import annotations

from collections import Counter
from typing import Any


TEXT_QUALITY_LEVELS = {
    "full_text",
    "summary_only",
    "metadata_only",
    "not_applicable",
}

TEXT_EVIDENCE_TYPES = {
    "news",
    "news_article",
    "news_policy",
    "news_policy_article",
    "announcement",
    "policy",
    "research_report",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def assess_text_quality(
    evidence_type: str | None,
    *,
    evidence_summary: str | None = None,
    source_article: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify text availability without treating missing body as a system error."""

    article = source_article or {}
    is_text = bool(source_article) or _text(evidence_type).lower() in TEXT_EVIDENCE_TYPES
    if not is_text:
        return {
            "level": "not_applicable",
            "label": "非文本证据",
            "body_available": False,
            "citation_ready": False,
            "reason": "该证据类型不提供原文正文。",
        }

    if _text(article.get("content")):
        return {
            "level": "full_text",
            "label": "完整正文",
            "body_available": True,
            "citation_ready": True,
            "reason": "来源提供了可读取的正文。",
        }
    if _text(article.get("summary")) or _text(evidence_summary):
        return {
            "level": "summary_only",
            "label": "仅有摘要",
            "body_available": False,
            "citation_ready": False,
            "reason": "已关联来源记录，但来源未提供独立正文。",
        }
    return {
        "level": "metadata_only",
        "label": "仅有元数据",
        "body_available": False,
        "citation_ready": False,
        "reason": "来源仅提供标题、日期或来源等元数据。",
    }


def summarize_text_quality(items: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(str(item.get("level") or "metadata_only") for item in items)
    return {
        "total_count": len(items),
        "counts": {level: int(counts.get(level, 0)) for level in sorted(TEXT_QUALITY_LEVELS)},
        "citation_ready_count": sum(1 for item in items if bool(item.get("citation_ready"))),
    }


__all__ = ["TEXT_QUALITY_LEVELS", "assess_text_quality", "summarize_text_quality"]
