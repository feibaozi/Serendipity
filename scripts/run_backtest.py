"""
Real-data backtest: reads stock_five_dim_score + stock_daily from DB,
computes forward returns, runs engine, persists results.
"""
import sys, os, json, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv; load_dotenv()
import pandas as pd
import numpy as np
from datetime import date, timedelta

from db.connection import get_conn
from core.backtest.engine import run_full_backtest
from core.backtest.report import generate_report
from utils.logger import logger


def build_backtest_data(domain_id: str = "ai_hardware", forward_days: int = 5):
    """
    Build scores_df and returns_df from DB.

    scores_df columns: date, stock_code, total_score, score_purity,
                       score_financial, score_capital, score_technical,
                       score_risk, publish_date_used
    returns_df columns: date, stock_code, forward_return_Nd
    """
    conn = get_conn()

    # ── Load scores ──
    scores_raw = conn.execute("""
        SELECT date, stock_code, total_score, score_purity, score_financial,
               score_capital, score_technical, score_risk, publish_date_used
        FROM stock_five_dim_score
        WHERE domain_id = ?
        ORDER BY date, stock_code
    """, (domain_id,)).fetchall()

    scores_df = pd.DataFrame([dict(r) for r in scores_raw])
    if scores_df.empty:
        logger.error(f"No scores for domain {domain_id}")
        conn.close()
        return None, None

    # ── Load stock_daily → compute forward returns ──
    daily_raw = conn.execute("""
        SELECT date, stock_code, close
        FROM stock_daily
        ORDER BY stock_code, date
    """).fetchall()
    conn.close()

    daily_df = pd.DataFrame([dict(r) for r in daily_raw])
    daily_df['date'] = pd.to_datetime(daily_df['date'])
    daily_df = daily_df.sort_values(['stock_code', 'date'])

    # Compute forward returns using TRADING-DAY-SHIFT (not calendar-day pivot)
    # For each stock, shift by N rows (trading days) not N calendar days
    ret_col = f'forward_return_{forward_days}d'
    returns_list = []

    for stock, grp in daily_df.groupby('stock_code'):
        grp = grp.sort_values('date')
        closes = grp['close'].values
        dates = grp['date'].values
        n = len(closes)
        for i in range(n - forward_days):
            t_date = pd.Timestamp(dates[i]).strftime('%Y-%m-%d')
            ret = (closes[i + forward_days] / closes[i] - 1)  # decimal, not percent
            returns_list.append({
                'date': t_date,
                'stock_code': stock,
                ret_col: round(float(ret), 6),
            })

    returns_df = pd.DataFrame(returns_list)

    if returns_df.empty:
        logger.error("No forward returns computed — need more stock_daily data")
        return scores_df, None

    # ── Align dates ──
    scores_df['date'] = pd.to_datetime(scores_df['date']).dt.strftime('%Y-%m-%d')

    # Count overlap
    score_dates = set(scores_df['date'].unique())
    return_dates = set(returns_df['date'].unique())
    overlap = score_dates & return_dates

    logger.info(f"Backtest data: {len(scores_df)} scores across {len(score_dates)} dates, "
                f"{len(returns_df)} forward returns across {len(return_dates)} dates, "
                f"overlap={len(overlap)} dates")

    # Keep only overlapping dates
    scores_df = scores_df[scores_df['date'].isin(overlap)]
    returns_df = returns_df[returns_df['date'].isin(overlap)]

    return scores_df, returns_df


def run_and_persist(domain_id="ai_hardware", user_profile="following",
                    start_date="2026-06-17", end_date=None,
                    score_threshold=70, holding_days=5):
    """Run full backtest and persist to backtest_run table."""

    logger.info(f"Running backtest: domain={domain_id}, threshold={score_threshold}, "
                f"hold={holding_days}d, profile={user_profile}")

    scores_df, returns_df = build_backtest_data(domain_id, forward_days=holding_days)

    if scores_df is None or returns_df is None or returns_df.empty:
        logger.error("Insufficient data for backtest")
        return None

    # Run engine
    result = run_full_backtest(
        scores_df=scores_df,
        returns_df=returns_df,
        domain_id=domain_id,
        user_profile=user_profile,
        start_date=start_date,
        end_date=end_date,
        score_threshold=score_threshold,
        holding_days=holding_days,
    )

    # Generate report
    ic_df = None
    if result.get('ic_dataframe'):
        ic_df = pd.DataFrame(result['ic_dataframe'])
    report = generate_report(result, ic_df)

    # Persist to DB
    run_id = str(uuid.uuid4())[:8]
    try:
        conn = get_conn()
        conn.execute("""INSERT OR REPLACE INTO backtest_run
            (run_id, run_timestamp, domain_id, user_profile, start_date, end_date,
             holding_period_days, score_threshold, annual_return, benchmark_return,
             excess_return, sharpe_ratio, max_drawdown, monthly_win_rate, params_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, pd.Timestamp.now().isoformat(), domain_id, user_profile,
             start_date, end_date or str(date.today()),
             holding_days, score_threshold,
             result.get('strategy', {}).get('annual_return', 0),
             result.get('benchmark', 0),
             result.get('excess_return', 0),
             result.get('strategy', {}).get('sharpe', 0),
             result.get('strategy', {}).get('max_drawdown', 0),
             result.get('strategy', {}).get('monthly_win_rate', 0),
             json.dumps({
                 'quantile': result.get('quantile_result', {}),
                 'lookahead': result.get('lookahead', {}),
                 'ic_analysis': str(result.get('ic_analysis', '')),
             }, ensure_ascii=False, default=str)))
        conn.commit()
        conn.close()
        logger.info(f"Backtest persisted: run_id={run_id}")
    except Exception as e:
        logger.warning(f"Failed to persist backtest: {e}")
        # Try creating the table if it doesn't exist
        try:
            import sqlite3
            db_path = Path("data_cache/sqlite/serendipity.db")
            tmp_conn = sqlite3.connect(str(db_path))
            tmp_conn.execute("""
                CREATE TABLE IF NOT EXISTS backtest_run (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id VARCHAR(36) UNIQUE NOT NULL,
                    run_timestamp TIMESTAMP NOT NULL,
                    domain_id VARCHAR(30),
                    user_profile VARCHAR(30),
                    start_date DATE,
                    end_date DATE,
                    rebalance_freq VARCHAR(10),
                    holding_period_days INT,
                    score_threshold REAL,
                    annual_return REAL,
                    benchmark_return REAL,
                    excess_return REAL,
                    sharpe_ratio REAL,
                    max_drawdown REAL,
                    monthly_win_rate REAL,
                    params_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            tmp_conn.commit()
            tmp_conn.close()
            # Retry insert once
            conn2 = get_conn()
            conn2.execute("""INSERT OR REPLACE INTO backtest_run
                (run_id, run_timestamp, domain_id, user_profile, start_date, end_date,
                 holding_period_days, score_threshold, annual_return, benchmark_return,
                 excess_return, sharpe_ratio, max_drawdown, monthly_win_rate, params_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (run_id, pd.Timestamp.now().isoformat(), domain_id, user_profile,
                 start_date, end_date or str(date.today()),
                 holding_days, score_threshold,
                 result.get('strategy', {}).get('annual_return', 0),
                 result.get('benchmark', 0),
                 result.get('excess_return', 0),
                 result.get('strategy', {}).get('sharpe', 0),
                 result.get('strategy', {}).get('max_drawdown', 0),
                 result.get('strategy', {}).get('monthly_win_rate', 0),
                 json.dumps({
                     'quantile': result.get('quantile_result', {}),
                     'lookahead': result.get('lookahead', {}),
                     'ic_analysis': str(result.get('ic_analysis', '')),
                 }, ensure_ascii=False, default=str)))
            conn2.commit(); conn2.close()
            logger.info(f"Backtest persisted (retry): run_id={run_id}")
        except Exception as e2:
            logger.warning(f"Backtest persist also failed on retry: {e2}")

    return result, report


def print_results(result, report):
    """Print readable backtest summary."""
    strat = result.get('strategy', {})
    qt = result.get('quantile_result', {})
    la = result.get('lookahead', {})

    # Convert decimal returns to percentages for display
    def pct(val):
        try:
            v = float(val)
            if abs(v) > 100:  # already in percentage
                return v
            return v * 100
        except (ValueError, TypeError):
            return 0

    print()
    print("=" * 70)
    print("BACKTEST RESULTS")
    print("=" * 70)
    print()

    print("--- Strategy ---")
    print(f"  Annual Return:  {pct(strat.get('annual_return', 0)):+.2f}%")
    print(f"  Benchmark:      {pct(result.get('benchmark', 0)):+.2f}%")
    print(f"  Excess Return:  {pct(result.get('excess_return', 0)):+.2f}%")
    print(f"  Sharpe Ratio:   {strat.get('sharpe', 0):.2f}")
    print(f"  Max Drawdown:   {pct(strat.get('max_drawdown', 0)):.2f}%")
    print(f"  Monthly Win %:  {pct(strat.get('monthly_win_rate', 0)):.1f}%")
    print(f"  Periods:        {strat.get('n_periods', 0)}")
    print()

    print("--- Quantile ---")
    print(f"  Q1 (top):     {pct(qt.get('q1_annual_return', 0)):+.2f}%")
    print(f"  Q5 (bottom):  {pct(qt.get('q5_annual_return', 0)):+.2f}%")
    print(f"  Q1-Q5 spread: {pct(qt.get('q1_q5_spread', 0)):+.2f}%")
    print(f"  Monotonic:    {qt.get('monotonic', False)}")
    print(f"  Spearman r:   {qt.get('spearman_r', 0):.4f} (p={qt.get('spearman_p', 1):.4f})")
    print(f"  Verdict:      {qt.get('verdict', '?')}")
    print()

    print("--- Lookahead ---")
    print(f"  Verdict:  {la.get('verdict', 'N/A')}")
    violations = la.get('violations', 0)
    rate = la.get('violation_rate', 0)
    print(f"  Violations: {violations} ({rate*100 if rate else 0:.2f}%)")
    print()

    print("--- IC Analysis ---")
    print(result.get('ic_analysis', 'N/A'))
    print()

    # Print report sections
    if report:
        print("─── Generated Report ───")
        for section_name, content in report.items():
            safe_name = section_name.encode('ascii','replace').decode('ascii')
            safe_content = content[:200].encode('ascii','replace').decode('ascii')
            print(f"\n  ## {safe_name}")
            print(f"  {safe_content}..." if len(content) > 200 else f"  {safe_content}")


if __name__ == '__main__':
    for hold_days, threshold in [(5, 60), (5, 70), (10, 65), (20, 60)]:
        print(f"\n{'='*70}")
        print(f"HOLD={hold_days}d  THRESHOLD={threshold}")
        print(f"{'='*70}")

        result, report = run_and_persist(
            domain_id="ai_hardware",
            user_profile="following",
            start_date="2026-04-28",
            holding_days=hold_days,
            score_threshold=threshold,
        )

        if result:
            print_results(result, report)
        else:
            print("  SKIP: insufficient data for %dd horizon" % hold_days)
