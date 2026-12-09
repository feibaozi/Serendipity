"""参数敏感性分析 —— 热力图 + 过拟合检测"""
import pandas as pd
import numpy as np
from itertools import product

def parameter_grid_search(param_ranges: dict, eval_fn, scores_df: pd.DataFrame, returns_df: pd.DataFrame) -> pd.DataFrame:
    """参数网格搜索。
    param_ranges: {'threshold': [60, 65, 70, 75, 80], 'hold_days': [5, 10, 20, 60]}
    eval_fn: function(threshold, hold_days, scores_df, returns_df) -> dict with 'annual_return' key
    Returns DataFrame with all combinations and their results.
    """
    keys = list(param_ranges.keys())
    results = []
    for values in product(*param_ranges.values()):
        params = dict(zip(keys, values))
        try:
            result = eval_fn(**params, scores_df=scores_df, returns_df=returns_df)
            results.append({**params, 'annual_return': result.get('annual_return', 0)})
        except Exception:
            results.append({**params, 'annual_return': np.nan})
    return pd.DataFrame(results)

def check_overfitting(grid_results: pd.DataFrame, param_cols: list, metric_col: str = 'annual_return') -> dict:
    """过拟合检测：参数面是高原还是尖峰？
    Returns dict with 'plateau_ratio' (>0.5=鲁棒), 'is_overfit_warning'.
    """
    if grid_results.empty or len(grid_results) < 4: return {'plateau_ratio': 0, 'is_overfit_warning': True, 'note': 'Insufficient data'}
    best = grid_results[metric_col].max()
    near_best = grid_results[grid_results[metric_col] >= best * 0.9]
    plateau_ratio = len(near_best) / len(grid_results)
    return {
        'plateau_ratio': round(plateau_ratio, 3),
        'is_overfit_warning': plateau_ratio < 0.15,
        'best_params': grid_results.loc[grid_results[metric_col].idxmax()].to_dict() if not grid_results[metric_col].isna().all() else {},
        'best_value': best,
        'nearby_combinations': len(near_best),
        'total_combinations': len(grid_results),
    }
