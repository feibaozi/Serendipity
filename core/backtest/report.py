"""回测报告生成器。"""

from __future__ import annotations

from typing import Dict

import pandas as pd


def generate_report(result: dict, ic_df: pd.DataFrame | None = None) -> dict:
    """生成结构化回测解读报告。"""
    strat = result.get("strategy", {})
    qr = result.get("quantile_result", {})
    benchmark = result.get("benchmark", 0)
    strategy_return = strat.get("annual_return", 0)

    sections = []
    sections.append(("总览评估", _overall_assessment(result)))
    sections.append(("收益归因", _return_attribution(strategy_return, benchmark, strat)))
    sections.append(("分层分析", _quantile_analysis(qr)))
    if ic_df is not None and not ic_df.empty:
        sections.append(("维度有效性", _ic_interpretation(ic_df)))
    sections.append(("风险提示", _risk_analysis(strat, qr)))
    sections.append(("操作建议", _action_suggestions(result)))

    return {title: content for title, content in sections}


def _overall_assessment(result: dict) -> str:
    """输出整体结论。"""
    strat = result.get("strategy", {})
    qr = result.get("quantile_result", {})
    benchmark = result.get("benchmark", 0)
    strategy_return = strat.get("annual_return", 0)
    excess = strategy_return - benchmark
    sharpe = strat.get("sharpe", 0)
    win_rate = strat.get("monthly_win_rate", 0)
    max_dd = abs(strat.get("max_drawdown", 0))

    lines = []

    if excess > 0.05 and sharpe > 0.5:
        lines.append(f"策略整体有效：年化超额收益 {excess:.1%}，Sharpe {sharpe:.2f}，说明评分体系在回测期内具有较明显的正向预测力。")
    elif excess > 0 and sharpe > 0:
        lines.append(f"策略略有优势：年化超额收益 {excess:.1%}，但 Sharpe 仅 {sharpe:.2f}，收益稳定性仍需继续观察。")
    else:
        lines.append(f"策略暂未体现优势：年化超额收益 {excess:.1%}，Sharpe {sharpe:.2f}。建议优先检查评分引擎、样本覆盖与持有参数。")

    if win_rate > 0.6:
        lines.append(f"月度胜率为 {win_rate:.0%}，在 {strat.get('n_periods', 0)} 个持有周期中表现较稳。")
    elif win_rate > 0.5:
        lines.append(f"月度胜率为 {win_rate:.0%}，略高于 50%，一致性一般。")
    else:
        lines.append(f"月度胜率仅 {win_rate:.0%}，说明策略的月度表现波动较大。")

    if max_dd < 0.15:
        lines.append(f"最大回撤为 {max_dd:.1%}，风险控制较好。")
    elif max_dd < 0.30:
        lines.append(f"最大回撤为 {max_dd:.1%}，处于中等风险区间，建议结合仓位管理。")
    else:
        lines.append(f"最大回撤达到 {max_dd:.1%}，单策略运行风险偏高，建议配合止损或择时。")

    monotonic = qr.get("monotonic", False)
    rho = qr.get("spearman_r", 0)
    if monotonic and rho > 0.1:
        lines.append(f"评分分层呈现较好的单调性，Spearman rho={rho:.3f}，高分组显著跑赢低分组。")
    elif rho > 0.05:
        lines.append(f"评分分层存在一定区分度，Spearman rho={rho:.3f}，但排序稳定性仍有提升空间。")
    else:
        lines.append(f"评分分层区分度较弱，Spearman rho={rho:.3f}，建议重新校准权重或补充样本。")

    return "\n\n".join(lines)


def _return_attribution(strategy_return: float, benchmark: float, strat: dict) -> str:
    """输出收益归因解释。"""
    excess = strategy_return - benchmark
    sharpe = strat.get("sharpe", 0)
    lines = [
        f"策略年化收益 {strategy_return:.1%}，等权基准 {benchmark:.1%}，超额收益 {excess:+.1%}。"
    ]

    if excess > 0 and strat.get("n_periods"):
        lines.append(
            f"在 {strat['n_periods']} 个持有周期里，策略主要通过筛选高分标的（阈值 {strat.get('score_threshold', '>75')}）获得了正向超额。"
        )
    elif excess > 0:
        lines.append("策略通过评分筛选取得了正向超额收益，但还需要更长周期验证其稳定性。")
    elif excess < 0:
        lines.append("策略跑输基准，常见原因包括阈值过高导致样本过少，或评分体系在该阶段失效。")
    else:
        lines.append("策略与基准表现持平，当前筛选过程尚未体现额外价值。")

    if sharpe > 1.5:
        lines.append(f"Sharpe {sharpe:.2f} 属于优秀水平，单位风险获取的回报较高。")
    elif sharpe > 0.8:
        lines.append(f"Sharpe {sharpe:.2f} 处于良好水平，风险调整后收益合理。")
    elif sharpe > 0:
        lines.append(f"Sharpe {sharpe:.2f} 偏低，说明收益波动较大。")
    else:
        lines.append("Sharpe 为负，说明策略的风险回报比不理想。")

    return "\n\n".join(lines)


def _quantile_analysis(qr: dict) -> str:
    """输出分层收益解读。"""
    returns = qr.get("quantile_returns", {})
    if not returns:
        return "分层数据不足，暂时无法进行解读。"

    q1_ret = returns.get("Q1", 0)
    q5_ret = returns.get("Q5", 0)
    spread = q1_ret - q5_ret
    lines = [
        f"Q1（最高分组）平均收益 {q1_ret:.4f}，Q5（最低分组）平均收益 {q5_ret:.4f}，Q1-Q5 利差 {spread:.4f}。"
    ]

    if spread > 0.02:
        lines.append(f"高分组每期平均跑赢低分组 {spread:.2%}，说明横截面选股能力较明显。")
    elif spread > 0:
        lines.append(f"高分组略微跑赢低分组（{spread:.2%}），说明评分体系有一定效果，但优势不够强。")
    else:
        lines.append("高分组未能跑赢低分组，评分体系的区分能力值得重点复查。")

    expected_order = ["Q1", "Q2", "Q3", "Q4", "Q5"]
    ret_vals = [returns.get(q, 0) for q in expected_order]
    breaks = sum(1 for idx in range(len(ret_vals) - 1) if ret_vals[idx] < ret_vals[idx + 1])
    if breaks == 0:
        lines.append("分层收益呈严格单调递减，说明评分排序能力较强。")
    elif breaks <= 1:
        lines.append(f"分层收益基本单调，仅有 {breaks} 处异常，整体排序能力仍然可用。")
    else:
        lines.append(f"分层收益存在 {breaks} 处排序异常，说明排序稳定性不足。")

    return "\n\n".join(lines)


def _ic_interpretation(ic_df: pd.DataFrame) -> str:
    """输出 IC 维度解读。"""
    if "20d" not in ic_df.columns or "dimension" not in ic_df.columns:
        return "IC 数据结构不足，暂时无法分析。"

    ic_20d: Dict[str, float] = ic_df.set_index("dimension")["20d"].to_dict()
    if not ic_20d:
        return "IC 数据不足，暂时无法分析。"

    lines = ["各维度 20 日预测力（IC）排序："]
    sorted_dims = sorted(ic_20d.items(), key=lambda item: item[1] or 0, reverse=True)
    for dim, ic_val in sorted_dims:
        if ic_val is None:
            ic_val = 0.0
        if ic_val > 0.15:
            strength = "强"
            icon = "★"
        elif ic_val > 0.05:
            strength = "中"
            icon = "✓"
        elif ic_val > 0:
            strength = "弱"
            icon = "•"
        else:
            strength = "无效"
            icon = "×"
        lines.append(f"{icon} {dim}: IC={ic_val:.4f}（{strength}）")

    if len(sorted_dims) >= 2:
        best_dim, best_ic = sorted_dims[0]
        worst_dim, worst_ic = sorted_dims[-1]
        lines.append(f"\n{best_dim} 是当前最强预测维度（IC={best_ic:.4f}），可考虑适度提高权重。")
        if worst_ic is not None and worst_ic <= 0.02:
            lines.append(f"{worst_dim} 的预测力较弱（IC={worst_ic:.4f}），可考虑降权或替换。")

    positive_count = sum(1 for value in ic_20d.values() if value and value > 0)
    total = len(ic_20d)
    if positive_count == total:
        lines.append(f"\n全部 {total} 个维度均为正向预测信号，维度设计较完整。")
    else:
        lines.append(f"\n{positive_count}/{total} 个维度为正向信号，其余维度需要继续检查。")

    return "\n".join(lines)


def _risk_analysis(strat: dict, qr: dict) -> str:
    """输出主要风险提示。"""
    max_dd = abs(strat.get("max_drawdown", 0))
    sharpe = strat.get("sharpe", 0)
    win_rate = strat.get("monthly_win_rate", 0)
    risks = []

    if max_dd > 0.25:
        risks.append(f"最大回撤 {max_dd:.1%} 偏大，满仓运行时可能承受较明显的阶段性亏损。")
    elif max_dd > 0.15:
        risks.append(f"最大回撤 {max_dd:.1%} 处于中等区间，需要关注极端市场环境下的表现。")

    if 0 < sharpe < 0.5:
        risks.append(f"Sharpe 仅 {sharpe:.2f}，收益稳定性不足，可能依赖少数大赚周期。")
    elif sharpe <= 0:
        risks.append("Sharpe 为负，说明策略的风险调整后收益不理想。")

    if win_rate < 0.55:
        risks.append(f"月度胜率仅 {win_rate:.0%}，需要较强的持有纪律和心理承受能力。")

    if not risks:
        risks.append("当前回测暂未发现特别突出的风险信号，主要风险指标仍在可接受区间内。")

    return "\n".join(risks)


def _action_suggestions(result: dict) -> str:
    """给出后续操作建议。"""
    strat = result.get("strategy", {})
    excess = result.get("excess_return", 0)
    lines = []

    if excess > 0.1:
        lines.append("策略表现较强，可以先用模拟盘或小仓位做贴近实盘的验证。")
        lines.append("1. 先以 10%-20% 试运行 1-2 个月。")
        lines.append("2. 对比实盘与回测差异，再决定是否逐步加仓。")
        lines.append("3. 配合回撤上限或止损规则使用。")
    elif excess > 0:
        lines.append("策略已有一定效果，但优势还不够稳。")
        lines.append("1. 继续测试不同评分阈值。")
        lines.append("2. 结合市场状态标签做条件过滤。")
        lines.append("3. 在情景假设页继续尝试不同参数组合。")
    else:
        lines.append("策略仍需要调整后再考虑投入使用。")
        lines.append("1. 优先检查各维度 IC，剔除无效维度。")
        lines.append("2. 尝试不同持有周期。")
        lines.append("3. 扩大样本池，避免因样本过少导致结论失真。")
        lines.append("4. 视情况加入市场择时信号。")

    hint = "回测期内策略超额较明显" if excess > 0.05 else "回测期内策略超额有限"
    lines.append(f"\n提示：本报告基于历史数据生成，{hint}。历史表现不代表未来收益，请结合你的风险偏好与市场判断使用。")

    return "\n".join(lines)
