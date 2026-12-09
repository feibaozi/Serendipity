"""L5 每日速报 Prompt 模板"""

def build_daily_brief_prompt(
    theme_top10: list,
    anomaly_alerts: list,
    international_signals: list,
    catalyst_today: list,
    tracking_themes: list,
) -> str:
    """构建每日速报的 LLM prompt"""

    theme_text = "\n".join(
        f"{i+1}. {t.get('theme_name','?')} 热度{t.get('total_score',0):.0f} ({t.get('lifecycle_stage','?')})"
        for i, t in enumerate(theme_top10[:10])
    )

    anomaly_text = "\n".join(
        f"- [{a.get('severity','?')}] {a.get('description','?')}"
        for a in anomaly_alerts[:5]
    ) if anomaly_alerts else "(无)"

    intl_text = "\n".join(
        f"- {s.get('source_ticker','?')} {s.get('change_pct',0):+.1f}%"
        for s in international_signals[:5]
    ) if international_signals else "(无)"

    catalyst_text = "\n".join(f"- {c}" for c in catalyst_today) if catalyst_today else "(无)"

    tracking_text = "\n".join(
        f"- {t.get('theme_name','?')}: {t.get('lifecycle_stage','?')} | 建议: {t.get('suggestion','?')}"
        for t in tracking_themes[:5]
    ) if tracking_themes else "(无)"

    return f"""你是一位A股市场信息整理助手。请根据以下数据生成一份简洁的每日题材速报（Markdown格式，300-500字）。

## 今日最强题材（热度TOP10）
{theme_text}

## 异动预警
{anomaly_text}

## 国际信号
{intl_text}

## 今日催化事件
{catalyst_text}

## 持续跟踪题材
{tracking_text}

请按以下结构输出：
1. 🔥 今日最强题材（3行概述）
2. ⚡ 异动观察（2-3条，说明触发事实和后续观察点）
3. 🌍 隔夜外盘影响（1-2条）
4. 📈 持续跟踪建议（1-2条）

保持简洁。只做事实整理和风险边界说明，不提供买入、卖出、仓位、止盈止损或交易指令。"""
