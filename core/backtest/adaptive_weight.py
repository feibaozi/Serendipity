"""自适应权重优化器 —— 基于IC分析建议权重调整"""
import numpy as np

def suggest_weight_adjustments(current_weights: dict, ic_values: dict, max_adjustment: float = 0.10) -> dict:
    """根据IC值建议权重调整。只建议不自动执行。
    current_weights: {'purity': 0.25, 'financial': 0.20, ...}
    ic_values: {'purity': 0.18, 'financial': 0.14, ...} (20日IC)
    """
    total_ic = sum(max(0, v) for v in ic_values.values())
    if total_ic <= 0: return {'suggested': current_weights, 'changes': {}, 'warning': 'IC all non-positive, no suggestion'}
    suggested = {}
    for dim in current_weights:
        ic = ic_values.get(dim, 0)
        optimal = max(0, ic) / total_ic if total_ic > 0 else current_weights[dim]
        clamped = max(current_weights[dim] - max_adjustment, min(current_weights[dim] + max_adjustment, optimal))
        suggested[dim] = round(clamped, 3)
    total = sum(suggested.values())
    suggested = {k: round(v / total, 3) for k, v in suggested.items()} if total > 0 else suggested
    changes = {k: round(suggested[k] - current_weights.get(k, 0), 3) for k in suggested if abs(suggested[k] - current_weights.get(k, 0)) > 0.005}
    warning = None
    for dim, change in changes.items():
        if abs(change) > max_adjustment: warning = f'Large adjustment for {dim}: {change:+.3f}'
    return {'suggested': suggested, 'changes': changes, 'warning': warning, 'ic_values': ic_values}
