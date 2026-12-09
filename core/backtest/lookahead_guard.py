"""前视偏差审计 — 验证 publish_date 约束是否正确执行"""

import pandas as pd
from datetime import date


def audit_lookahead(
    scores_df: pd.DataFrame,      # columns: date, stock_code, publish_date_used
    verbose: bool = True,
) -> dict:
    """
    检查评分中是否存在前视偏差: publish_date_used 必须 <= 评分日期。

    Returns dict with:
      - violations: 违规行数
      - violation_rate: 违规率
      - verdict: PASS/FAIL
      - details: 违规明细(前10行)
    """
    violations = scores_df[
        pd.to_datetime(scores_df['publish_date_used']) > pd.to_datetime(scores_df['date'])
    ]

    n_violations = len(violations)
    n_total = len(scores_df)
    rate = n_violations / max(n_total, 1)

    result = {
        'violations': n_violations,
        'violation_rate': round(rate, 4),
        'verdict': 'FAIL' if rate > 0.01 else 'PASS',
        'details': [],
    }

    if n_violations > 0 and verbose:
        result['details'] = violations.head(10)[['date', 'stock_code', 'publish_date_used']].to_dict('records')

    return result


def check_publish_date_column(scores_df: pd.DataFrame) -> dict:
    """检查是否存在 publish_date_used 列及其完整性"""
    if 'publish_date_used' not in scores_df.columns:
        return {'has_column': False, 'verdict': 'FAIL - publish_date_used column missing'}

    missing = scores_df['publish_date_used'].isna().sum()
    total = len(scores_df)
    return {
        'has_column': True,
        'missing_count': int(missing),
        'missing_rate': round(missing / max(total, 1), 4),
        'verdict': 'PASS' if missing / max(total, 1) < 0.1 else 'WARN',
    }


if __name__ == '__main__':
    # Test: should flag violation
    test_df = pd.DataFrame([
        {'date': '2026-04-15', 'stock_code': '000001', 'publish_date_used': '2026-04-28'},  # VIOLATION!
        {'date': '2026-04-15', 'stock_code': '000002', 'publish_date_used': '2026-03-20'},  # OK
        {'date': '2026-06-01', 'stock_code': '000003', 'publish_date_used': '2026-05-30'},  # OK
    ])

    result = audit_lookahead(test_df)
    print(f"Violations: {result['violations']}/{len(test_df)} => {result['verdict']}")
    col_check = check_publish_date_column(test_df)
    print(f"Column check: {col_check['verdict']}")
