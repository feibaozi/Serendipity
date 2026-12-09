from __future__ import annotations

from typing import Optional

REPORT_STATUSES = {"pending", "reviewed", "applied"}

SECTION_LABELS = {
    "themes": "🎯 题材治理",
    "chains": "🧩 链节点候选",
    "stocks": "📈 个股候选",
    "followups": "⏳ 回填任务",
}

SECTION_LABELS_WITH_REPORTS = {
    **SECTION_LABELS,
    "reports": "📝 变更报告",
}

STATUS_LABELS = {
    "pending": "待处理",
    "in_progress": "处理中",
    "cleared": "已清空",
    "applied": "已落库",
    "reviewed": "已审阅",
}

ADMIN_VIEW_LABEL = "领域治理"
DEFAULT_FOCUS_SECTION = SECTION_LABELS["themes"]


def get_status_label(status: Optional[str], default: str = "未知") -> str:
    return STATUS_LABELS.get(str(status or ""), default)
