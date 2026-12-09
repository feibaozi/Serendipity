"""主力行为追踪 —— 龙虎榜+北向+机构调研+筹码 聚合评分"""
import pandas as pd
from datetime import date, timedelta

def score_capital_behavior(stock_code: str, lhb_net_buy_30d: float = 0, lhb_institution_count: int = 0, north_flow_30d: float = 0, institution_visit_count: int = 0, shareholder_count_change_pct: float = 0) -> dict:
    """综合评估主力行为(0-20分)"""
    score = 0.0
    if lhb_net_buy_30d > 5000: score += 5
    elif lhb_net_buy_30d > 1000: score += 3
    score += min(lhb_institution_count * 3, 6)
    if north_flow_30d > 10000: score += 4
    elif north_flow_30d > 1000: score += 2
    score += min(institution_visit_count / 5 * 3, 3)
    if shareholder_count_change_pct < -10: score += 2
    elif shareholder_count_change_pct < 0: score += 1
    score = min(score, 20)
    signal = 'accumulating' if score >= 14 else ('neutral' if score >= 7 else 'distributing')
    return {'stock_code': stock_code, 'capital_score': round(score, 1), 'signal': signal, 'lhb_net_buy': lhb_net_buy_30d, 'north_flow': north_flow_30d, 'visit_count': institution_visit_count, 'shareholder_change': shareholder_count_change_pct}
