"""Narrow confirmation policy over validated object decisions."""
from typing import Any

MIN_CONFIRMATION_CONFIDENCE = 0.85
IMPACT_RELATIONS = {"affected", "catalyst", "supply", "demand", "risk", "company_exposure"}


def confirmation_reason(decision: dict[str, Any], target: dict[str, Any], *, text_level: str,
                        truncated: bool, published_at: str | None) -> str | None:
    if decision["result"] not in {"direct", "indirect"}:
        return None
    if truncated or text_level == "title" or not published_at:
        return None
    if decision["confidence"] < MIN_CONFIRMATION_CONFIDENCE or decision["relation_type"] not in IMPACT_RELATIONS:
        return None
    # A validated source quote must name this registered object. Unnamed
    # transmission stays a human candidate rather than a confidence-only pass.
    terms = {str(target.get("name") or "").strip()}
    if target["target_type"] == "stock":
        terms.add(target["target_id"])
    if not any(len(term) >= 2 and term in decision["quote"] for term in terms):
        return None
    return f"object_match_v1:{decision['result']}:quoted_registered_object"
