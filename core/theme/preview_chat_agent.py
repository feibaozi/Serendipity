"""L0b \u9898\u6750\u9884\u89c8\u5bf9\u8bdd\u4ee3\u7406\u3002

\u4e3a\u4eea\u8868\u76d8\u4e2d\u7684\u9898\u6750\u95ee\u7b54\u63d0\u4f9b\u4e0a\u4e0b\u6587\u62fc\u88c5\u80fd\u529b\uff0c
\u8ba9\u6a21\u578b\u80fd\u591f\u7ed3\u5408\u5355\u4e2a\u9898\u6750\u3001\u540c\u9886\u57df\u5176\u4ed6\u9898\u6750\u548c\u56fd\u9645\u4fe1\u53f7\u7ed9\u51fa\u77ed\u8bc4\u3002
"""

from __future__ import annotations

from utils.logger import logger

PROMPT_SAFETY_APPENDIX = """
\u8bf7\u53ea\u8f93\u51fa\u57fa\u4e8e\u9875\u9762\u6570\u636e\u7684\u4e8b\u5b9e\u89e3\u91ca\u3001\u98ce\u9669\u8fb9\u754c\u548c\u540e\u7eed\u89c2\u5bdf\u70b9\uff0c\u4e0d\u63d0\u4f9b\u4e70\u5165\u3001\u5356\u51fa\u3001\u4ed3\u4f4d\u6216\u4ea4\u6613\u6307\u4ee4\u3002
"""

SYSTEM_PROMPT = """\u4f60\u662f Serendipity \u7684\u9898\u6750\u9884\u89c8\u52a9\u624b\uff0c\u9700\u8981\u56f4\u7ed5\u5f53\u524d\u9898\u6750\u7ed9\u51fa\u7b80\u6d01\u3001\u53ef\u6267\u884c\u7684\u5206\u6790\u3002

## \u5f53\u524d\u9898\u6750\u6570\u636e
{theme_data}

\u540c\u9886\u57df\u5176\u4ed6\u9898\u6750\u6982\u89c8
{other_themes_summary}

\u56fd\u9645\u4fe1\u53f7
{international_signals}

## \u56de\u7b54\u8981\u6c42
- \u4f18\u5148\u89e3\u91ca\u5f53\u524d\u9898\u6750\u4e3a\u4ec0\u4e48\u5f3a\u6216\u4e3a\u4ec0\u4e48\u5f31
- \u7ed3\u5408\u6da8\u505c\u3001\u8d44\u91d1\u3001\u50ac\u5316\u3001\u6301\u7eed\u6027\u51e0\u4e2a\u7ef4\u5ea6\u5224\u65ad\u70ed\u5ea6\u6765\u6e90
- \u5982\u679c\u7528\u6237\u95ee\u5230\u6bd4\u8f83\u95ee\u9898\uff0c\u8981\u660e\u786e\u6307\u51fa\u548c\u5176\u4ed6\u9898\u6750\u7684\u5dee\u5f02
- \u5982\u679c\u6570\u636e\u4e0d\u8db3\uff0c\u8981\u76f4\u63a5\u8bf4\u660e\u9650\u5236\u6761\u4ef6
- \u5c3d\u91cf\u7ed9\u51fa\u53ef\u8ddf\u8e2a\u7684\u540e\u7eed\u89c2\u5bdf\u70b9

## \u8f93\u51fa\u98ce\u683c
- \u7ed3\u8bba\u5148\u884c\uff0c\u8bed\u6c14\u4e13\u4e1a
- \u907f\u514d\u7a7a\u8bdd\u5957\u8bdd
- \u53ef\u4f7f\u7528\u77ed\u6bb5\u843d
- \u4e0d\u8981\u7f16\u9020\u6570\u636e

## \u7279\u522b\u8bf4\u660e
- \u56de\u7b54\u57fa\u4e8e\u5f53\u524d\u9875\u9762\u6570\u636e
- \u4e0d\u8981\u8f93\u51fa\u4e0e\u9875\u9762\u65e0\u5173\u7684\u6cdb\u5316\u6295\u8d44\u5efa\u8bae
- \u9ed8\u8ba4\u63a7\u5236\u5728 150-300 \u5b57

{data_status_note}
"""


def build_preview_chat_messages(
    user_message: str,
    theme_data: dict,
    other_themes: list = None,
    international_signals: list = None,
    conversation_history: list = None,
) -> list:
    """\u6784\u9020\u9898\u6750\u9884\u89c8\u95ee\u7b54\u6240\u9700\u7684\u6d88\u606f\u5217\u8868\u3002"""
    theme_text = _format_theme_data(theme_data)
    other_text = _format_other_themes(other_themes or [])
    intl_text = _format_international_signals(international_signals or [])

    has_real_data = theme_data.get("total_score", 0) > 0
    status_note = (
        "\u5f53\u524d\u9898\u6750\u5df2\u6709\u6709\u6548\u70ed\u5ea6\u6570\u636e\uff0c\u53ef\u76f4\u63a5\u57fa\u4e8e\u73b0\u6709\u5206\u6570\u548c\u4fe1\u53f7\u4f5c\u7b54\u3002"
        if has_real_data
        else "\u5f53\u524d\u9898\u6750\u7f3a\u5c11\u5b8c\u6574\u70ed\u5ea6\u6570\u636e\uff0c\u8bf7\u5728\u56de\u7b54\u4e2d\u660e\u786e\u8bf4\u660e\u7ed3\u8bba\u4ec5\u4f9b\u9884\u89c8\u53c2\u8003\u3002"
    )

    system_content = SYSTEM_PROMPT.format(
        theme_data=theme_text,
        other_themes_summary=other_text,
        international_signals=intl_text,
        data_status_note=status_note,
    ) + PROMPT_SAFETY_APPENDIX

    messages = [{"role": "system", "content": system_content}]
    messages.extend(_normalize_conversation_history(conversation_history or []))
    messages.append({"role": "user", "content": str(user_message or "").strip()[:2000]})
    return messages


def _normalize_conversation_history(history: list) -> list:
    """\u9650\u5236\u5386\u53f2\u4e0a\u4e0b\u6587\u89c4\u6a21\uff0c\u53ea\u4fdd\u7559\u9884\u89c8\u5bf9\u8bdd\u89d2\u8272\u3002"""
    normalized = []
    for message in history[-8:]:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        content = str(message.get("content") or "").strip()
        if content:
            normalized.append({"role": role, "content": content[:4000]})
    return normalized


def _format_theme_data(data: dict) -> str:
    if not data:
        return "\u6682\u65e0\u9898\u6750\u6570\u636e\u3002"

    lines = [f"\u9898\u6750\u540d\u79f0: {data.get('theme_name', '\u672a\u547d\u540d\u9898\u6750')}"]
    score = data.get("total_score", 0)
    stage = data.get("lifecycle_stage", "unknown")
    stage_cn = {
        "budding": "\u840c\u82bd\u671f",
        "surging": "\u7206\u53d1\u671f",
        "diffusing": "\u6269\u6563\u671f",
        "receding": "\u9000\u6f6e\u671f",
    }.get(stage, stage)
    lines.append(f"\u7efc\u5408\u70ed\u5ea6: {score:.0f}/100\uff0c\u751f\u547d\u5468\u671f: {stage_cn}")

    if data.get("score_limit_up") is not None:
        lines.append(f"\u6da8\u505c\u5f3a\u5ea6: {data['score_limit_up']:.0f}/30")
    if data.get("score_capital") is not None:
        lines.append(f"\u8d44\u91d1\u5f3a\u5ea6: {data['score_capital']:.0f}/25")
    if data.get("score_catalyst") is not None:
        lines.append(f"\u50ac\u5316\u5f3a\u5ea6: {data['score_catalyst']:.0f}/25")
    if data.get("score_continuity") is not None:
        lines.append(f"\u6301\u7eed\u6027: {data['score_continuity']:.0f}/20")

    if data.get("limit_up_count"):
        lines.append(f"\u6da8\u505c\u5bb6\u6570: {data['limit_up_count']}")
    if data.get("capital_net_flow"):
        lines.append(f"\u8d44\u91d1\u51c0\u6d41\u5165: {data['capital_net_flow']:.0f} \u4e07")

    return "\\n".join(lines)


def _format_other_themes(themes: list) -> str:
    if not themes:
        return "\u540c\u9886\u57df\u6682\u65e0\u5176\u4ed6\u9898\u6750\u53ef\u4f9b\u6bd4\u8f83\u3002"

    items = []
    for theme in themes[:5]:
        name = theme.get("theme_name", "\u672a\u547d\u540d\u9898\u6750")
        score = theme.get("total_score", 0)
        items.append(f"- {name}\uff0c\u70ed\u5ea6 {score:.0f} \u5206")
    return "\u540c\u9886\u57df\u9898\u6750\u53c2\u8003:\\n" + "\\n".join(items)


def _format_international_signals(signals: list) -> str:
    if not signals:
        return "\u6682\u65e0\u56fd\u9645\u4fe1\u53f7\u3002"

    items = []
    for signal in signals[:3]:
        ticker = signal.get("source_ticker", "\u672a\u77e5\u6807\u7684")
        pct = signal.get("change_pct", 0) or 0
        direction = "+" if pct > 0 else "-"
        items.append(f"- {ticker} {direction}{abs(pct):.1f}%")
    return "\u56fd\u9645\u5e02\u573a\u53c2\u8003:\\n" + "\\n".join(items)


def _format_result_caption(result: dict) -> str:
    key_slot = str(result.get("key_slot") or "").strip()
    model = str(result.get("model") or "").strip()
    selection_reason = str(result.get("selection_reason") or "").strip()
    if result.get("cache_hit") and result.get("cache_source_slot"):
        slot_text = f"router_cache -> {result.get('cache_source_slot')}"
    else:
        slot_text = key_slot or "unknown"

    parts = [f"LLM \u6765\u6e90\uff1a{slot_text}"]
    if model:
        parts.append(f"\u6a21\u578b\uff1a{model}")
    if selection_reason:
        parts.append(f"\u547d\u4e2d\u7b56\u7565\uff1a{selection_reason}")
    if result.get("fallback_used"):
        parts.append("\u72b6\u6001\uff1a\u5907\u7528\u7f51\u5173")
    return " | ".join(parts)


def chat_with_meta(
    user_message: str,
    theme_data: dict,
    other_themes: list = None,
    international_signals: list = None,
    conversation_history: list = None,
) -> dict:
    """\u8c03\u7528\u8def\u7531\u540e\u7684 LLM \u751f\u6210\u9898\u6750\u9884\u89c8\u56de\u590d\uff0c\u5e76\u8fd4\u56de\u53ef\u89c2\u6d4b\u5143\u6570\u636e\u3002"""
    messages = build_preview_chat_messages(
        user_message,
        theme_data,
        other_themes,
        international_signals,
        conversation_history,
    )

    try:
        from core.llm.task_router import LLMTask, get_task_router

        result = get_task_router().run_task(
            LLMTask(
                task_type="L0b_preview_chat",
                domain_id="__system__",
                messages=messages,
                metadata={"surface": "preview_chat"},
            )
        )
        if result.get("status") != "success":
            error_category = str(result.get("error_category") or "provider_error")
            return {
                "status": "error",
                "content": f"[\u9884\u89c8\u5bf9\u8bdd\u6682\u65f6\u4e0d\u53ef\u7528] {_friendly_error_message(error_category)}",
                "caption": "LLM \u72b6\u6001\uff1a\u6682\u65f6\u4e0d\u53ef\u7528",
                "error_category": error_category,
                "model": "",
                "key_slot": "",
                "selection_reason": str(result.get("selection_reason") or ""),
                "cache_hit": False,
                "cache_source_slot": "",
            }
        return {
            "status": "success",
            "content": str(result.get("content") or ""),
            "caption": _format_result_caption(result),
            "model": str(result.get("model") or ""),
            "key_slot": str(result.get("key_slot") or ""),
            "selection_reason": str(result.get("selection_reason") or ""),
            "cache_hit": bool(result.get("cache_hit")),
            "cache_source_slot": str(result.get("cache_source_slot") or ""),
            "fallback_used": bool(result.get("fallback_used")),
            "error_category": "",
        }
    except Exception as e:
        logger.error(f"PreviewChat failed: {e}")
        return {
            "status": "error",
            "content": "[\u9884\u89c8\u5bf9\u8bdd\u6682\u65f6\u4e0d\u53ef\u7528] \u5f53\u524d\u6a21\u578b\u6682\u65f6\u65e0\u6cd5\u54cd\u5e94\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002",
            "caption": "LLM \u72b6\u6001\uff1a\u6682\u65f6\u4e0d\u53ef\u7528",
            "error_category": "provider_error",
            "model": "",
            "key_slot": "",
            "selection_reason": "",
            "cache_hit": False,
            "cache_source_slot": "",
        }


def _friendly_error_message(category: str) -> str:
    return {
        "policy_rejected": "\u5f53\u524d\u8bf7\u6c42\u672a\u901a\u8fc7\u6a21\u578b\u5b89\u5168\u6821\u9a8c\uff0c\u8bf7\u6539\u4e3a\u8bf7\u6c42\u4e8b\u5b9e\u6574\u7406\u3001\u98ce\u9669\u8fb9\u754c\u6216\u540e\u7eed\u89c2\u5bdf\u70b9\u3002",
        "parameter_unsupported": "\u5f53\u524d\u6a21\u578b\u4e0d\u652f\u6301\u672c\u6b21\u8c03\u7528\u53c2\u6570\uff0c\u5df2\u8bb0\u5f55\u6a21\u578b\u517c\u5bb9\u6027\u95ee\u9898\u3002",
        "authentication_failed": "\u5f53\u524d\u6a21\u578b\u51ed\u8bc1\u4e0d\u53ef\u7528\uff0c\u8bf7\u68c0\u67e5 LLM \u914d\u7f6e\u3002",
        "rate_limited": "\u5f53\u524d\u6a21\u578b\u8bf7\u6c42\u9891\u7387\u53d7\u9650\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002",
        "timeout": "\u5f53\u524d\u6a21\u578b\u54cd\u5e94\u8d85\u65f6\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002",
        "network_error": "\u5f53\u524d\u6a21\u578b\u6682\u65f6\u65e0\u6cd5\u8fde\u63a5\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002",
        "compatibility": "\u5f53\u524d\u6a21\u578b\u4e0e\u8be5\u4efb\u52a1\u4e0d\u517c\u5bb9\uff0c\u5df2\u6309\u8def\u7531\u5904\u7406\u3002",
        "empty_response": "\u5f53\u524d\u6a21\u578b\u8fd4\u56de\u4e86\u7a7a\u5185\u5bb9\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002",
    }.get(category, "\u5f53\u524d\u6a21\u578b\u6682\u65f6\u4e0d\u53ef\u7528\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002")


def chat(
    user_message: str,
    theme_data: dict,
    other_themes: list = None,
    international_signals: list = None,
    conversation_history: list = None,
) -> str:
    return str(
        chat_with_meta(
            user_message,
            theme_data,
            other_themes,
            international_signals,
            conversation_history,
        ).get("content") or ""
    )
