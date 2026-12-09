"""L2 异动叙事 Prompt 模板 — 从多信号聚合生成自然语言解释"""

def build_anomaly_narrative_prompt(anomaly_events: list, theme_top5: list = None) -> str:
    """构建异动叙事的 LLM prompt。

    Args:
        anomaly_events: list of dicts from anomaly_events table
        theme_top5: top themes for context
    """
    anomaly_text = "\n".join(
        f"- [{a.get('severity','?')}] {a.get('event_type','?')} "
        f"主题={a.get('theme_name','?')} 描述={a.get('description','?')}"
        for a in anomaly_events[:10]
    ) if anomaly_events else "(无)"

    theme_context = ""
    if theme_top5:
        theme_context = "当前最强题材：\n" + "\n".join(
            f"  {i+1}. {t.get('theme_name','?')} 热度{t.get('total_score',0):.0f}"
            for i, t in enumerate(theme_top5[:5])
        )

    return f"""你是A股题材研究助手。请根据以下异动信号生成简洁的分析叙事（每条50-80字）。

{theme_context}

## 今日异动信号
{anomaly_text}

对于每条异动，输出：
- 信号解释（为什么发生）
- 是否值得关注（是/否）
- 与当前热点题材的关联

输出Markdown格式。保持简洁，不要猜测具体个股走势。"""
