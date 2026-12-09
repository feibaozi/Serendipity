"""IC分析 — 各维度预测力的时间衰减"""

import pandas as pd
import numpy as np
from scipy.stats import spearmanr


def compute_ic(
    factor_values: pd.Series,
    forward_returns: pd.Series,
) -> dict:
    """计算单个因子与未来收益的IC(秩相关系数)"""
    mask = factor_values.notna() & forward_returns.notna()
    if mask.sum() < 20:
        return {'ic': 0, 'p_value': 1.0, 'sample_size': int(mask.sum())}
    rho, pval = spearmanr(factor_values[mask], forward_returns[mask])
    return {'ic': round(rho, 4), 'p_value': round(pval, 4), 'sample_size': int(mask.sum())}


def compute_ic_decay(
    scores_df: pd.DataFrame,      # columns: date, stock_code, score_purity, score_financial, score_capital, score_technical, score_risk
    returns_df: pd.DataFrame,     # columns: date, stock_code, ret_1d, ret_5d, ret_20d, ret_60d
    dimensions: list = None,
    horizons: dict = None,
) -> pd.DataFrame:
    """
    计算各维度在不同持有期的IC衰减。

    Returns DataFrame: rows=dimension, columns=horizon labels
    """
    if dimensions is None:
        dimensions = ['score_purity', 'score_financial', 'score_capital', 'score_technical', 'score_risk']
    if horizons is None:
        horizons = {'1d': 'ret_1d', '5d': 'ret_5d', '20d': 'ret_20d', '60d': 'ret_60d'}

    merged = scores_df.merge(returns_df, on=['date', 'stock_code'], how='inner')

    results = []
    for dim in dimensions:
        if dim not in merged.columns:
            continue
        row = {'dimension': dim}
        for horizon_label, ret_col in horizons.items():
            if ret_col not in merged.columns:
                row[horizon_label] = None
                continue
            ic_result = compute_ic(merged[dim], merged[ret_col])
            row[horizon_label] = ic_result['ic']
        results.append(row)

    return pd.DataFrame(results)


def ic_summary_report(ic_df: pd.DataFrame) -> str:
    """生成IC分析的可读摘要"""
    lines = ["IC Analysis Summary", "=" * 40]

    # Use whatever horizon column is available (not just '20d')
    horizon_cols = [c for c in ic_df.columns if c != 'dimension']
    primary_col = '20d' if '20d' in horizon_cols else (horizon_cols[0] if horizon_cols else None)

    if primary_col is None:
        lines.append("  No IC data available")
        return '\n'.join(lines)

    for _, row in ic_df.iterrows():
        dim = row['dimension']
        ic_val = row.get(primary_col, 0)
        ic_val = ic_val if ic_val is not None else 0
        status = 'PASS' if ic_val > 0.02 else 'WEAK' if ic_val > 0 else 'FAIL'
        lines.append(f"  {dim}: {primary_col} IC={ic_val:.4f} [{status}]")

    weak_dims = [row['dimension'] for _, row in ic_df.iterrows()
                 if (row.get(primary_col) or 0) <= 0.02]
    if weak_dims:
        lines.append(f"\n  WARNING: Weak dimensions ({primary_col} IC <= 0.02): {', '.join(weak_dims)}")
        lines.append("  Suggestion: Consider reducing weight in DomainConfig")

    return '\n'.join(lines)


if __name__ == '__main__':
    np.random.seed(42)
    dates = pd.date_range('2024-01-01', '2024-06-30', freq='W')
    stocks = [f'{i:06d}' for i in range(100000, 100030)]
    base_date = dates[0].strftime('%Y-%m-%d')

    rows = []
    return_rows = []
    for d in dates:
        for s in stocks:
            d_str = d.strftime('%Y-%m-%d')
            rows.append({
                'date': d_str, 'stock_code': s,
                'score_purity': np.random.uniform(10, 25),
                'score_financial': np.random.uniform(5, 20),
                'score_capital': np.random.uniform(5, 20),
                'score_technical': np.random.uniform(5, 20),
                'score_risk': np.random.uniform(5, 15),
            })
            return_rows.append({
                'date': d_str, 'stock_code': s,
                'ret_1d': np.random.normal(0.001, 0.02),
                'ret_5d': np.random.normal(0.005, 0.04),
                'ret_20d': np.random.normal(0.02, 0.08),
                'ret_60d': np.random.normal(0.06, 0.15),
            })

    scores = pd.DataFrame(rows)
    returns = pd.DataFrame(return_rows)

    ic_df = compute_ic_decay(scores, returns)
    print(ic_df.to_string(index=False))
    print()
    print(ic_summary_report(ic_df))
