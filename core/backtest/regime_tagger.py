"""市场状态标签引擎 —— 为每个月打上状态标签"""
import pandas as pd
import numpy as np
from datetime import date

def tag_regime(monthly_market_data: pd.DataFrame) -> pd.DataFrame:
    """为每个月打上市场状态标签。
    monthly_market_data: columns=[date, market_return, ai_sector_return, vix, shibor]
    Returns same df with 'regime' column added.
    """
    df = monthly_market_data.copy()
    regimes = []
    for _, row in df.iterrows():
        mr = row.get('market_return', 0) or 0
        ai_ret = row.get('ai_sector_return', 0) or 0
        vix = row.get('vix', 20) or 20
        if vix > 25: regimes.append('crash')
        elif mr < -0.05: regimes.append('bear')
        elif ai_ret > 0.10 and ai_ret > mr * 2: regimes.append('ai_bull')
        elif -0.05 <= mr <= 0.05: regimes.append('sideways')
        elif mr > 0.05: regimes.append('bull')
        else: regimes.append('sideways')
    df['regime'] = regimes
    return df

def analyze_by_regime(strategy_returns: pd.DataFrame, regimes_df: pd.DataFrame, return_col: str = 'monthly_return') -> dict:
    """按市场状态分析策略表现。
    strategy_returns: columns=[date, monthly_return]
    regimes_df: output of tag_regime() with columns=[date, regime]
    """
    # Only merge on date+regime columns from regimes_df to avoid column duplication
    cols_to_merge = ['date', 'regime'] if 'regime' in regimes_df.columns else ['date']
    merged = strategy_returns.merge(regimes_df[cols_to_merge], on='date', how='inner')
    if merged.empty: return {}
    result = {}
    for regime in merged['regime'].unique():
        subset = merged[merged['regime'] == regime]
        n = len(subset)
        avg = subset[return_col].mean()
        win_rate = (subset[return_col] > 0).sum() / max(n, 1)
        result[regime] = {
            'months': n, 'avg_monthly_return': round(avg, 4),
            'annualized': round((1 + avg) ** 12 - 1, 4) if avg > -1 else -1,
            'win_rate': round(win_rate, 3), 'pct_of_total': round(n / max(len(merged), 1), 3)
        }
    return result
