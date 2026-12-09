"""L3 国际信号映射 Prompt 模板 — 美股龙头异动→A股影响"""

def build_international_mapping_prompt(
    international_signals: list,
    chain_context: dict = None,
) -> str:
    """构建国际市场→A股影响的 LLM prompt。

    Args:
        international_signals: list of dicts from international_signal table
        chain_context: {chain_id: {nodes, tickers}} for mapping
    """
    signal_text = "\n".join(
        f"- [{s.get('severity','?')}] {s.get('signal_type','?')} "
        f"标的={s.get('source_ticker','?')} 变化={s.get('change_pct',0):+.1f}% "
        f"叙事={s.get('narrative','?')}"
        for s in international_signals[:10]
    ) if international_signals else "(无)"

    chain_hint = ""
    if chain_context:
        chain_hint = "\n已知产业链映射：\n"
        for cid, ctx in list(chain_context.items())[:3]:
            nodes = ctx.get('nodes', [])[:5]
            tickers = ctx.get('tickers', [])[:5]
            chain_hint += f"\n{cid}: {', '.join(nodes)} → A股: {', '.join(tickers)}"

    return f"""你是A股投研助手。请将以下国际信号映射到A股影响。

## 国际信号
{signal_text}
{chain_hint}

请输出：
1. 每个国际信号对应的A股受益/受损方向（板块+逻辑链，1-2句话）
2. 影响程度评估（强/中/弱）
3. 建议关注的A股标的（基于产业链映射，最多3个）

输出Markdown格式。"""