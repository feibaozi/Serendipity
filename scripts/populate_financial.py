"""
Populate financial_data table using akshare (THS financial abstracts).
Targets chain-relevant tickers + sample stocks.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from datetime import date, timedelta
from db.connection import get_conn
from core.scheduler.jobs import _get_chain_tickers
from utils.logger import logger
import akshare as ak
import pandas as pd


def parse_value(val) -> float:
    """Parse THS-style values like '57.35亿', '30.74%', '194.96亿' to float."""
    if val is None or pd.isna(val):
        return 0.0
    s = str(val).strip()
    if s in ('', '--', 'False', 'True'):
        return 0.0
    try:
        if s.endswith('亿'):
            return float(s[:-1]) * 1e8
        elif s.endswith('万'):
            return float(s[:-1]) * 1e4
        elif s.endswith('%'):
            return float(s[:-1])
        else:
            return float(s)
    except (ValueError, TypeError):
        return 0.0


COLUMN_MAP = {
    '报告期': 'report_period',
    '净利润': 'net_profit',
    '净利润同比增长率': 'net_profit_yoy',
    '营业总收入': 'revenue',
    '营业总收入同比增长率': 'revenue_yoy',
    '销售毛利率': 'gross_margin',
    '销售净利率': 'net_margin',
    '净资产收益率': 'roe',
    '资产负债率': 'debt_ratio',
}


def populate():
    chain_tickers = _get_chain_tickers()
    # Also add representative large caps
    sample = ['000001', '600519', '600036', '601318', '000858',
              '300750', '002594', '600900', '000333', '600276']
    all_codes = list(dict.fromkeys(chain_tickers + sample))  # deduplicate ordered

    conn = get_conn()
    synced = 0
    failed = 0

    for code in all_codes:
        try:
            df = ak.stock_financial_abstract_ths(symbol=code, indicator='按报告期')
            if df is None or df.empty:
                failed += 1
                continue

            for _, row in df.iterrows():
                report_period = str(row.get('报告期', ''))
                if not report_period:
                    continue

                vals = {}
                for ths_col, db_col in COLUMN_MAP.items():
                    if ths_col in df.columns:
                        vals[db_col] = parse_value(row.get(ths_col))

                conn.execute("""INSERT OR REPLACE INTO financial_data
                    (stock_code, stock_name, report_period, publish_date,
                     revenue, revenue_yoy, net_profit, net_profit_yoy,
                     gross_margin, net_margin, roe, debt_ratio,
                     operating_cf, goodwill_ratio, pledge_ratio, source)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (code, '', report_period, report_period,
                     vals.get('revenue', 0), vals.get('revenue_yoy', 0),
                     vals.get('net_profit', 0), vals.get('net_profit_yoy', 0),
                     vals.get('gross_margin', 0), vals.get('net_margin', 0),
                     vals.get('roe', 0), vals.get('debt_ratio', 0),
                     0, 0, 0, 'akshare'))
            synced += 1
        except Exception as e:
            failed += 1
            if failed <= 3:
                logger.debug(f"[Populate] {code} failed: {e}")

    conn.commit()
    conn.close()
    logger.info(f"[Populate] Financial data: {synced} stocks synced, {failed} failed")
    return synced, failed, len(all_codes)


if __name__ == '__main__':
    s, f, t = populate()
    print(f'Done: {s}/{t} synced, {f} failed')

    # Verify
    conn = get_conn()
    cnt = conn.execute('SELECT COUNT(*) FROM financial_data').fetchone()[0]
    codes = conn.execute('SELECT DISTINCT stock_code FROM financial_data').fetchall()
    print(f'Total rows: {cnt}, unique stocks: {len(codes)}')
    conn.close()
