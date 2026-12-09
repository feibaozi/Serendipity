"""估值区间测算引擎 — 纯函数"""

from typing import Optional
from datetime import date
import numpy as np


def pe_percentile_valuation(
    current_pe: float,
    historical_pe_series: list,  # sorted list of historical PEs
) -> dict:
    """PE历史分位法：计算当前PE在历史中的分位数"""
    if not historical_pe_series:
        return {'percentile': 50, 'zone': 'fair', 'fair_low': current_pe * 0.8, 'fair_high': current_pe * 1.2}

    percentile = sum(1 for pe in historical_pe_series if pe <= current_pe) / len(historical_pe_series) * 100
    pe_20 = np.percentile(historical_pe_series, 20)
    pe_40 = np.percentile(historical_pe_series, 40)
    pe_60 = np.percentile(historical_pe_series, 60)
    pe_80 = np.percentile(historical_pe_series, 80)

    if percentile < 20:
        zone = 'undervalued'
    elif percentile < 40:
        zone = 'fair_low'
    elif percentile < 60:
        zone = 'fair'
    elif percentile < 80:
        zone = 'fair_high'
    else:
        zone = 'overvalued'

    return {
        'percentile': round(percentile, 1),
        'zone': zone,
        'fair_low': round(pe_40, 1),
        'fair_high': round(pe_60, 1),
        'pe_20': round(pe_20, 1),
        'pe_80': round(pe_80, 1),
    }


def peg_valuation(current_pe: float, revenue_growth: float) -> dict:
    """PEG估值法"""
    if revenue_growth <= 0:
        return {'peg': None, 'zone': 'overvalued', 'note': '负增长，PEG不适用'}
    peg = current_pe / revenue_growth
    if peg < 0.5:
        zone = 'undervalued'
    elif peg < 1.0:
        zone = 'fair_low'
    elif peg < 1.5:
        zone = 'fair'
    elif peg < 2.0:
        zone = 'fair_high'
    else:
        zone = 'overvalued'
    return {'peg': round(peg, 2), 'zone': zone}


def peer_valuation(current_pe: float, peer_pe_median: float, peer_pe_25: float = None, peer_pe_75: float = None) -> dict:
    """国际同业对标估值"""
    if peer_pe_median <= 0:
        return {'ratio': None, 'zone': 'fair', 'note': '同业数据不可用'}
    ratio = current_pe / peer_pe_median
    if ratio < 0.7:
        zone = 'undervalued'
    elif ratio < 0.9:
        zone = 'fair_low'
    elif ratio < 1.2:
        zone = 'fair'
    elif ratio < 1.5:
        zone = 'fair_high'
    else:
        zone = 'overvalued'
    result = {'ratio': round(ratio, 2), 'zone': zone, 'peer_median_pe': peer_pe_median}
    if peer_pe_25 and peer_pe_75:
        result['peer_range'] = f'{peer_pe_25}-{peer_pe_75}'
    return result


def profit_elasticity_scenario(
    current_price: float,
    current_pe: float,
    commodity_revenue_pct: float,    # 该商品收入占比
    current_net_margin: float,        # 当前净利率
    price_changes: list = None,       # 商品价格变动情景
) -> dict:
    """利润弹性情景分析"""
    if price_changes is None:
        price_changes = [-0.20, 0.0, 0.30, 0.50]

    scenarios = []
    for pct_change in price_changes:
        # 简化的弹性模型：涨价→收入增加→净利润弹性
        profit_elasticity = pct_change * commodity_revenue_pct * (1 / max(current_net_margin, 0.01))
        implied_pe = current_pe / (1 + profit_elasticity) if profit_elasticity > -1 else float('inf')

        label = '悲观' if pct_change < 0 else ('基准' if pct_change == 0 else ('乐观' if pct_change <= 0.3 else '极度乐观'))
        prob = 0.15 if pct_change < 0 else (0.35 if pct_change == 0 else 0.35)

        scenarios.append({
            'label': label,
            'price_change_pct': round(pct_change * 100, 0),
            'profit_elasticity_pct': round(profit_elasticity * 100, 0),
            'implied_pe': round(implied_pe, 1) if implied_pe != float('inf') else 999,
            'probability': prob,
        })

    return {
        'scenarios': scenarios,
        'current_price': current_price,
        'current_pe': current_pe,
        'commodity_revenue_pct': commodity_revenue_pct,
        'net_margin': current_net_margin,
    }


def comprehensive_valuation(
    current_pe: float,
    historical_pe_series: list,
    revenue_growth: float,
    peer_pe_median: float,
    commodity_revenue_pct: float = 0,
    current_net_margin: float = 0.10,
    current_price: float = 0,
) -> dict:
    """综合估值：聚合多种方法给出最终判断"""
    pe_result = pe_percentile_valuation(current_pe, historical_pe_series)
    peg_result = peg_valuation(current_pe, revenue_growth)
    peer_result = peer_valuation(current_pe, peer_pe_median)

    # 加权投票
    zone_votes = {'undervalued': 0, 'fair_low': 0, 'fair': 0, 'fair_high': 0, 'overvalued': 0}
    for result in [pe_result, peg_result, peer_result]:
        z = result.get('zone', 'fair')
        if z in zone_votes:
            zone_votes[z] += 1

    # 多数投票
    final_zone = max(zone_votes, key=zone_votes.get)

    # 利润弹性（如果有商品相关收入）
    elasticity = None
    if commodity_revenue_pct > 0.05:
        elasticity = profit_elasticity_scenario(current_price, current_pe, commodity_revenue_pct, current_net_margin)

    return {
        'pe_percentile': pe_result,
        'peg': peg_result,
        'peer': peer_result,
        'final_zone': final_zone,
        'zone_votes': zone_votes,
        'elasticity': elasticity,
    }


if __name__ == '__main__':
    hist_pe = [20, 22, 25, 28, 30, 32, 35, 38, 40, 42, 45, 48, 50]
    result = comprehensive_valuation(
        current_pe=32, historical_pe_series=hist_pe,
        revenue_growth=150, peer_pe_median=25,
        commodity_revenue_pct=0, current_net_margin=0.15,
    )
    print(f"Zone: {result['final_zone']}")
    print(f"PE %ile: {result['pe_percentile']['percentile']}%")
    print(f"PEG: {result['peg']['peg']}")
    print('ValuationEngine OK')
