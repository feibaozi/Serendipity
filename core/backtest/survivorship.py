"""幸存者偏差处理器 —— 回测时补全退市/ST标的"""
import pandas as pd
import numpy as np
from datetime import date, timedelta
from typing import List

def load_delisted_stocks() -> pd.DataFrame:
    """加载退市股票清单。生产环境从 AkShare/Tushare 获取，此处返回空 DataFrame 作为占位。"""
    try:
        import akshare as ak
        df = ak.stock_info_a_delist()
        return df[['stock_code', 'delist_date']] if not df.empty else pd.DataFrame(columns=['stock_code', 'delist_date'])
    except Exception:
        return pd.DataFrame(columns=['stock_code', 'delist_date'])

def adjust_for_survivorship(scores_df: pd.DataFrame, returns_df: pd.DataFrame, delisted_stocks: pd.DataFrame = None) -> dict:
    """估算幸存者偏差对回测收益的影响。
    将退市标的在退市前的评分和收益也纳入计算，并估算如果不补全会高估多少收益。
    """
    if delisted_stocks is None or delisted_stocks.empty:
        return {'delisted_count': 0, 'estimated_bias_pct': 0, 'note': 'No delisted stock data available'}
    # Simple estimate: delisted stocks typically have negative returns before delisting
    merged = returns_df.merge(delisted_stocks, on='stock_code', how='inner')
    if merged.empty:
        return {'delisted_count': len(delisted_stocks), 'estimated_bias_pct': 0, 'note': 'No overlap in date range'}
    avg_return = merged['forward_return_20d'].mean() if 'forward_return_20d' in merged.columns else 0
    return {
        'delisted_count': len(delisted_stocks),
        'estimated_bias_pct': round(abs(avg_return) * 100, 2) if avg_return < 0 else 0,
        'note': f'Average return of delisted stocks: {avg_return:.4f}'
    }

def liquidity_filter(scores_df: pd.DataFrame, min_daily_volume: float = 2000.0) -> pd.DataFrame:
    """过滤日成交额不足的标的"""
    if 'amount' in scores_df.columns:
        return scores_df[scores_df['amount'] >= min_daily_volume * 10000]
    return scores_df
