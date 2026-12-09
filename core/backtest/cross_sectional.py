"""截面分层回测 — Step 4.x 最小核心: Q1-Q5 单调性检验"""

import pandas as pd
import numpy as np
from scipy.stats import spearmanr


def quantile_backtest_minimal(
    scores_df: pd.DataFrame,       # columns: date, stock_code, total_score
    returns_df: pd.DataFrame,       # columns: date, stock_code, forward_return
    n_quantiles: int = 5,
    hold_days: int = 20,
) -> dict:
    """
    分层回测——按评分分五层, 计算各层未来收益。

    Returns:
        dict with:
          - q1_annual_return, q5_annual_return
          - monotonic: True if Q1>Q2>Q3>Q4>Q5
          - q1_q5_spread: Q1-Q5年化差
          - spearman_r: 评分与收益的秩相关
          - verdict: 'PASS' or 'FAIL'
          - quantile_returns: each quantile's mean forward return
    """
    required = ['date', 'stock_code', 'total_score']
    for c in required:
        if c not in scores_df.columns:
            raise ValueError(f"Missing column: {c}")

    # 按评分分五层 (Q1=最高分, Q5=最低分)
    scores_df = scores_df.copy()
    labels = ['Q5', 'Q4', 'Q3', 'Q2', 'Q1']
    try:
        scores_df['quantile'] = scores_df.groupby('date')['total_score'].transform(
            lambda x: pd.qcut(x, n_quantiles, labels=labels, duplicates='drop')
        )
    except Exception:
        scores_df['quantile'] = scores_df.groupby('date')['total_score'].transform(
            lambda x: pd.cut(x, n_quantiles, labels=labels)
        )

    # 合并收益
    merged = scores_df.merge(returns_df, on=['date', 'stock_code'], how='inner')
    if merged.empty:
        return {'verdict': 'FAIL - No matching data', 'error': 'Empty merge'}

    # 各层平均收益
    ret_col = 'forward_return_20d' if 'forward_return_20d' in returns_df.columns else returns_df.columns[-1]
    quantile_returns = merged.groupby('quantile', observed=True)[ret_col].mean()

    # 单调性判定
    expected_order = ['Q1', 'Q2', 'Q3', 'Q4', 'Q5']
    returns_in_order = [quantile_returns.get(q, 0) for q in expected_order]
    monotonic = all(
        returns_in_order[i] >= returns_in_order[i+1]
        for i in range(len(returns_in_order) - 1)
    )

    # 年化
    q1_annual = (1 + quantile_returns.get('Q1', 0)) ** (252 / hold_days) - 1
    q5_annual = (1 + quantile_returns.get('Q5', 0)) ** (252 / hold_days) - 1

    # Spearman
    try:
        rho, pval = spearmanr(merged['total_score'], merged[ret_col])
    except Exception:
        rho, pval = 0, 1.0

    is_pass = monotonic and rho > 0.05
    return {
        'q1_annual_return': round(q1_annual, 4),
        'q5_annual_return': round(q5_annual, 4),
        'monotonic': monotonic,
        'q1_q5_spread': round(q1_annual - q5_annual, 4),
        'spearman_r': round(rho, 4),
        'spearman_p': round(pval, 4),
        'verdict': 'PASS' if is_pass else 'FAIL - STOP AND FIX ENGINES',
        'quantile_returns': {k: round(v, 6) for k, v in quantile_returns.items()},
    }


if __name__ == '__main__':
    np.random.seed(42)
    dates = pd.date_range('2024-01-01', '2024-12-31', freq='BM')
    stocks = [f'{i:06d}' for i in range(100000, 100050)]

    rows = []
    for d in dates:
        for s in stocks:
            rows.append({'date': d.strftime('%Y-%m-%d'), 'stock_code': s, 'total_score': np.random.uniform(30, 95)})
    scores = pd.DataFrame(rows)

    returns = []
    for d in dates:
        for s in stocks:
            # Simulate: higher score -> higher return
            score_row = scores[(scores['date'] == d.strftime('%Y-%m-%d')) & (scores['stock_code'] == s)]
            base_score = score_row['total_score'].values[0] if len(score_row) > 0 else 50
            forward_ret = (base_score - 50) / 500 + np.random.normal(0, 0.05)
            returns.append({'date': d.strftime('%Y-%m-%d'), 'stock_code': s, 'forward_return_20d': forward_ret})
    ret_df = pd.DataFrame(returns)

    result = quantile_backtest_minimal(scores, ret_df)
    print(f"结论: {result['verdict']}")
    print(f"Q1 annual: {result['q1_annual_return']:.1%}  Q5 annual: {result['q5_annual_return']:.1%}")
    print(f"Spread: {result['q1_q5_spread']:.1%}  Spearman r: {result['spearman_r']:.3f}")
    for q, ret in result['quantile_returns'].items():
        print(f"  {q}: {ret:.4f}")
