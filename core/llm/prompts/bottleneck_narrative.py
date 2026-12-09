"""L6 瓶颈叙事 Prompt 模板 — 产业链瓶颈节点→逻辑链解释"""

def build_bottleneck_narrative_prompt(
    bottleneck_scores: list,
    domain_id: Optional[str] = None,
) -> str:
    """构建瓶颈叙事的 LLM prompt。

    Args:
        bottleneck_scores: list of BottleneckScore objects or dicts
        domain_id: domain identifier
    """
    domain_id = resolve_domain_id(domain_id)
    node_text = "\n".join(
        f"  {i+1}. {b.get('node_name', b.node_name if hasattr(b, 'node_name') else '?')} "
        f"总分={b.get('total_score', b.total_score if hasattr(b, 'total_score') else 0):.1f} "
        f"供需缺口={b.get('supply_gap_pct', b.supply_gap_pct if hasattr(b, 'supply_gap_pct') else 0):.0f}% "
        f"排名=#{b.get('rank_position', b.rank_position if hasattr(b, 'rank_position') else 0)}"
        for i, b in enumerate(bottleneck_scores[:8])
    ) if bottleneck_scores else "(无)"

    return f"""你是A股产业链研究助手。请根据以下瓶颈评分生成逻辑链解释（100-150字/节点）。

领域: {domain_id}

## 瓶颈排名TOP8
{node_text}

对于每个瓶颈节点，输出：
1. 为什么形成瓶颈（供需逻辑，1-2句话）
2. 影响传导路径（上游→中游→下游）
3. 优先级建议（立即关注 / 持续跟踪 / 降低优先级）

输出Markdown格式。保持逻辑严密，不做股价预测。"""
