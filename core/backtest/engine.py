"""回测引擎 —— 统一入口，协调分层回测 + 归因 + 报告"""

import pandas as pd
import numpy as np
from datetime import date, timedelta
from typing import Optional
from core.backtest.cross_sectional import quantile_backtest_minimal
from core.backtest.ic_analysis import compute_ic_decay, ic_summary_report
from core.backtest.lookahead_guard import audit_lookahead
from core.pipeline import resolve_domain_id


def run_full_backtest(
    scores_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    domain_id: Optional[str] = None,
    user_profile: str = "following",
    start_date: str = "2024-01-01",
    end_date: Optional[str] = None,
    score_threshold: float = 75,
    holding_days: int = 20,
) -> dict:
    """
    运行完整回测，返回所有核心指标。

    Args:
        scores_df: 评分数据 (date, stock_code, total_score, score_purity, ...)
        returns_df: 收益数据 (date, stock_code, forward_return_20d)
        domain_id: 领域ID
        user_profile: 用户画像 (conservative/following/aggressive)
        start_date: 回测起始日
        end_date: 回测结束日
        score_threshold: 建仓阈值
        holding_days: 持有天数

    Returns:
        完整回测结果字典
    """
    domain_id = resolve_domain_id(domain_id)
    if end_date is None:
        end_date = date.today().isoformat()

    # 1. 分层回测
    quantile_result = quantile_backtest_minimal(scores_df, returns_df, n_quantiles=5, hold_days=holding_days)

    # 2. 筛选高分标的 → 模拟策略
    strategy_result = _simulate_strategy(scores_df, returns_df, score_threshold, holding_days)

    # 3. IC 分析
    ic_df = None
    ic_report = ""
    dim_cols = [c for c in ['score_purity', 'score_financial', 'score_capital', 'score_technical', 'score_risk'] if c in scores_df.columns]
    if dim_cols:
        # Use whatever forward return column exists in returns_df
        ret_col = 'forward_return_20d' if 'forward_return_20d' in returns_df.columns else returns_df.columns[-1]
        horizon_label = ret_col.replace('forward_return_', '').replace('d', 'd')
        horizons = {horizon_label: ret_col}
        ic_df = compute_ic_decay(scores_df, returns_df, dimensions=dim_cols, horizons=horizons)
        if ic_df is not None and not ic_df.empty:
            ic_report = ic_summary_report(ic_df)

    # 4. 绩效指标
    benchmark_return = _calc_benchmark(returns_df, holding_days)

    return {
        "domain": domain_id,
        "profile": user_profile,
        "start_date": start_date,
        "end_date": end_date,
        "threshold": score_threshold,
        "holding_days": holding_days,
        # 分层
        "quantile_result": quantile_result,
        # 策略
        "strategy": strategy_result,
        "benchmark": benchmark_return,
        "excess_return": round(strategy_result.get("annual_return", 0) - benchmark_return, 4) if strategy_result else 0,
        # IC
        "ic_analysis": ic_report,
        "ic_dataframe": ic_df.to_dict('records') if ic_df is not None else [],
        # 诚实性
        "lookahead": audit_lookahead(scores_df, verbose=False) if 'publish_date_used' in scores_df.columns else {"verdict": "N/A"},
    }


def _simulate_strategy(scores_df: pd.DataFrame, returns_df: pd.DataFrame, threshold: float = 75, hold_days: int = 20) -> dict:
    """模拟策略: 每期选评分>threshold的标的等权持有"""
    merged = scores_df.merge(returns_df, on=['date', 'stock_code'], how='inner')
    if merged.empty:
        return {}

    ret_col = 'forward_return_20d' if 'forward_return_20d' in returns_df.columns else returns_df.columns[-1]

    # 每期筛选
    high_score = merged[merged['total_score'] >= threshold]
    if high_score.empty:
        return {"annual_return": 0, "monthly_win_rate": 0, "sharpe": 0, "max_drawdown": 0}

    dates = sorted(high_score['date'].unique())
    period_returns = []

    for d in dates:
        period = high_score[high_score['date'] == d]
        avg_ret = period[ret_col].mean()
        period_returns.append({'date': d, 'return': avg_ret})

    if not period_returns:
        return {}

    ret_series = pd.Series([r['return'] for r in period_returns])
    n_periods = len(ret_series)

    # 年化收益
    periods_per_year = 252 / hold_days
    cumulative = (1 + ret_series).prod()
    annual_return = cumulative ** (periods_per_year / max(n_periods, 1)) - 1

    # 月胜率
    monthly_win_rate = (ret_series > 0).sum() / max(n_periods, 1)

    # 夏普
    excess = ret_series - 0.02 / periods_per_year  # 无风险利率
    sharpe = (ret_series.mean() / max(ret_series.std(), 1e-10)) * np.sqrt(periods_per_year) if n_periods > 1 else 0

    # 最大回撤
    cumulative_returns = (1 + ret_series).cumprod()
    running_max = cumulative_returns.cummax()
    drawdown = (cumulative_returns - running_max) / running_max
    max_drawdown = drawdown.min() if len(drawdown) > 0 else 0

    return {
        "annual_return": round(annual_return, 4),
        "monthly_win_rate": round(monthly_win_rate, 4),
        "sharpe": round(sharpe, 2),
        "max_drawdown": round(max_drawdown, 4),
        "n_periods": n_periods,
        "period_returns": [{"date": r['date'], "return": round(r['return'], 4)} for r in period_returns],
    }


def _calc_benchmark(returns_df: pd.DataFrame, hold_days: int = 20) -> float:
    """计算等权基准年化收益"""
    ret_col = 'forward_return_20d' if 'forward_return_20d' in returns_df.columns else returns_df.columns[-1]
    all_returns = returns_df.groupby('date')[ret_col].mean()
    n = len(all_returns)
    if n == 0:
        return 0
    cumulative = (1 + all_returns).prod()
    periods_per_year = 252 / hold_days
    return round(cumulative ** (periods_per_year / n) - 1, 4)
