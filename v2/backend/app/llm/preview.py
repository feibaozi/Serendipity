from __future__ import annotations

from typing import Any

from app.themes.service import get_theme_detail, list_domain_themes
from app.llm.runtime import friendly_error, load_shared_router

MAX_HISTORY_MESSAGES = 30
MAX_MESSAGE_CHARS = 32000


def _normalize_history(history: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for message in (history or [])[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip().lower()
        content = str(message.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            normalized.append({"role": role, "content": content[:MAX_MESSAGE_CHARS]})
    return normalized


def _score_text(score: Any) -> str:
    if not isinstance(score, dict):
        return "暂无"
    value = score.get("total_score")
    return f"{float(value):.1f}" if isinstance(value, (int, float)) else "暂无"


def _value_text(value: Any, suffix: str = "") -> str:
    if isinstance(value, (int, float)):
        return f"{float(value):.1f}{suffix}"
    return "暂无"


def _review_context_text(context: dict[str, Any] | None) -> str:
    if not isinstance(context, dict) or not context:
        return "历史研究反馈：暂无已保存的同题材研究事件，不据此推断方向。"
    lines = [
        "历史研究反馈（只读参考，不改变当前评分）：",
        f"状态：{context.get('label') or context.get('status') or '未标注'}；",
        f"截至：{context.get('before_trade_date') or '未标注'}；",
        f"历史事件数：{context.get('event_count', 0)}；",
        f"说明：{context.get('reason') or '暂无'}",
    ]
    source_event_ids = context.get("source_event_ids") or []
    if isinstance(source_event_ids, list) and source_event_ids:
        lines.append("来源事件：" + "、".join(str(item) for item in source_event_ids[:12]))
    lines.append(f"反馈规则版本：{context.get('version') or '未标注'}")
    horizons = context.get("horizons") or {}
    for horizon in (5, 10, 20):
        row = horizons.get(str(horizon)) or {}
        lines.append(
            f"T+{horizon}：状态 {row.get('status') or '未记录'}，"
            f"已结算 {row.get('settled_event_count', 0)}/{row.get('event_count', context.get('event_count', 0))}，"
            f"平均超额 {_value_text(row.get('average_excess_return_pct'), '%')}，"
            f"基准胜率 {_value_text(row.get('benchmark_win_rate_pct'), '%')}。"
        )
    lines.append("历史反馈严格按截止日前的已保存事件和收益事实生成，不使用未来数据；样本不足时不得形成方向性结论。")
    return "\n".join(lines)


def _theme_context(
    theme: dict[str, Any],
    parent_path: list[dict[str, Any]],
    review_context: dict[str, Any] | None = None,
) -> str:
    lines = [
        f"题材名称：{theme.get('theme_name') or '未命名题材'}",
        f"题材说明：{theme.get('description') or '暂无'}",
        f"主线评分：{_score_text(theme.get('mainline_score'))}",
        f"瓶颈评分：{_score_text(theme.get('bottleneck_score'))}",
        "产业链路径：" + " / ".join(str(item.get("name") or "") for item in parent_path if item.get("name")),
    ]
    stocks = theme.get("stocks") or []
    if stocks:
        lines.append("映射个股：" + "、".join(
            f"{item.get('stock_code', '')} {item.get('stock_name', '')}" for item in stocks[:12]
        ))
    lines.append(_review_context_text(review_context))
    return "\n".join(lines)


def _other_themes_context(themes: list[dict[str, Any]], current_id: str) -> str:
    rows = []
    for theme in themes:
        if str(theme.get("theme_id") or "") == current_id:
            continue
        rows.append(f"- {theme.get('theme_name') or '未命名题材'}：主线 {_score_text(theme.get('mainline_score'))}")
        if len(rows) >= 5:
            break
    return "\n".join(rows) or "暂无同领域题材可比较。"


def build_theme_preview_messages(
    user_message: str,
    theme: dict[str, Any],
    parent_path: list[dict[str, Any]],
    other_themes: list[dict[str, Any]],
    review_context: dict[str, Any] | None = None,
    conversation_history: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    score = theme.get("mainline_score") or {}
    has_score = isinstance(score, dict) and isinstance(score.get("total_score"), (int, float))
    system = f"""你是 Serendipity V2 的题材事实解读助手。

当前题材数据：
{_theme_context(theme, parent_path, review_context)}

同领域题材参考：
{_other_themes_context(other_themes, str(theme.get('theme_id') or ''))}

数据状态：{'当前题材存在有效评分，可以基于页面事实解释。' if has_score else '当前题材评分不完整，必须明确说明数据限制。'}

回答要求：
- 只解释当前页面提供的事实、评分、产业链路径、个股映射和数据缺口。
- 用户要求比较时，明确指出比较依据和差异。
- 不编造页面没有的新闻、价格、资金或公司事实。
- 只提供事实解释、风险边界和后续观察点，不提供买入、卖出、仓位或交易指令。
- 默认控制在 150-300 字，结论先行。"""
    messages = [{"role": "system", "content": system}]
    messages.extend(_normalize_history(conversation_history))
    messages.append({"role": "user", "content": str(user_message or "").strip()[:32000]})
    return messages


def run_theme_preview_chat(
    domain_id: str,
    theme_id: str,
    user_message: str,
    conversation_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    detail_result = get_theme_detail(domain_id, theme_id, stock_limit=12, include_stock_scores=False)
    if not detail_result.get("ok"):
        return {"ok": False, "data": None, "error": detail_result.get("error") or "当前题材不存在。"}

    detail = detail_result.get("data") or {}
    theme = detail.get("theme") or {}
    themes_result = list_domain_themes(domain_id, stock_limit=0)
    other_themes = (themes_result.get("data") or {}).get("themes") or [] if themes_result.get("ok") else []
    messages = build_theme_preview_messages(
        user_message=user_message,
        theme=theme,
        parent_path=detail.get("parent_path") or [],
        other_themes=other_themes,
        review_context=detail.get("review_context"),
        conversation_history=conversation_history,
    )
    try:
        LLMTask, build_router, llm_error_label = load_shared_router()
    except Exception:
        category = "provider_error"
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": friendly_error(category),
                "caption": "LLM 状态：其他",
            },
            "error": friendly_error(category),
        }
    result = build_router().run_task(
        LLMTask(
            task_type="L0b_preview_chat",
            domain_id=domain_id,
            messages=messages,
            max_tokens=16384,
            metadata={"surface": "v2_theme_preview", "theme_id": theme_id},
        )
    )
    if result.get("status") != "success":
        category = str(result.get("error_category") or "provider_error")
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": friendly_error(category),
                "caption": f"LLM 状态：{llm_error_label(category)}",
            },
            "error": friendly_error(category),
        }
    slot = str(result.get("key_slot") or "unknown")
    caption = f"LLM 来源：{slot}"
    if result.get("model"):
        caption += f" | 模型：{result.get('model')}"
    if result.get("selection_reason"):
        caption += f" | 命中策略：{result.get('selection_reason')}"
    if result.get("fallback_used"):
        caption += " | 状态：备用网关"
    return {
        "ok": True,
        "data": {
            "status": "success",
            "content": str(result.get("content") or ""),
            "caption": caption,
            "model": str(result.get("model") or ""),
            "key_slot": slot,
            "selection_reason": str(result.get("selection_reason") or ""),
            "fallback_used": bool(result.get("fallback_used")),
        },
        "error": None,
    }
