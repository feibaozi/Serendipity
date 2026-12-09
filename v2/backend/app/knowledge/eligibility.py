"""Knowledge references are broader than score-bearing evidence."""

from typing import Any


def is_knowledge_eligible(relation: dict[str, Any]) -> bool:
    relevance = relation.get("relevance") or {}
    return relation.get("review_status") == "confirmed" and (
        bool(relation.get("formal_eligible"))
        or relevance.get("relevance_class") == "background"
    )
