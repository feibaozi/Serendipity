"""主力信号领先滞后分析 —— 回测龙虎榜/北向/调研等信号的超额收益"""
import pandas as pd
import numpy as np
from scipy.stats import ttest_1samp

def analyze_signal(signal_dates: pd.Series, forward_returns: pd.DataFrame, horizons: list = None) -> dict:
    """分析主力信号出现后的超额收益。
    signal_dates: 信号触发日期(boolean Series, index=date)
    forward_returns: columns=[stock_code, date, ret_1d, ret_5d, ret_10d, ret_20d]
    """
    if horizons is None: horizons = [1, 5, 10, 20]
    result = {}
    for h in horizons:
        col = f'ret_{h}d' if f'ret_{h}d' in forward_returns.columns else None
        if col is None: continue
        signal_returns = forward_returns[forward_returns['date'].isin(signal_dates[signal_dates].index)][col] if isinstance(signal_dates, pd.Series) else []
        if len(signal_returns) < 5:
            result[f'{h}d'] = {'mean_excess': 0, 'win_rate': 0, 'significant': False, 'n': len(signal_returns)}
            continue
        mean_excess = signal_returns.mean()
        win_rate = (signal_returns > 0).sum() / len(signal_returns)
        _, pval = ttest_1samp(signal_returns, 0) if len(signal_returns) > 1 else (0, 1.0)
        result[f'{h}d'] = {
            'mean_excess': round(mean_excess, 4), 'win_rate': round(win_rate, 3),
            'significant': pval < 0.05, 'n': len(signal_returns), 'p_value': round(pval, 4)
        }
    return result

def compare_signals(signals: dict, forward_returns: pd.DataFrame) -> pd.DataFrame:
    """对比多个主力信号的领先滞后效果。
    signals: {'lhb_institution': date_series, 'north_flow': date_series, ...}
    """
    rows = []
    for name, dates in signals.items():
        r = analyze_signal(dates, forward_returns)
        row = {'signal': name}
        for h, v in r.items():
            row[f'{h}_excess'] = v['mean_excess']
            row[f'{h}_winrate'] = v['win_rate']
        rows.append(row)
    return pd.DataFrame(rows)
