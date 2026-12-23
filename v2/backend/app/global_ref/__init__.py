"""06 External Reference read-only query, 0-LLM rule interpretation, and gated AI brief (Package E5)."""
from app.global_ref.ai_brief import run_global_ref_ai_brief
from app.global_ref.impact_rules import evaluate_rule_reading, search_related_local_news
from app.global_ref.queries import (
    CATEGORIES,
    CATEGORY_LABELS,
    get_item_detail,
    get_item_snapshot,
    search_catalog,
)

__all__ = [
    "CATEGORIES",
    "CATEGORY_LABELS",
    "evaluate_rule_reading",
    "get_item_detail",
    "get_item_snapshot",
    "run_global_ref_ai_brief",
    "search_catalog",
    "search_related_local_news",
]
