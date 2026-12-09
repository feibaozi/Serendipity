"""五维评分引擎 — 纯函数，权重从 DomainConfig 读取"""

from typing import Optional
from datetime import date
import pandas as pd
from data.models import FiveDimScore
from core.domain.domain_loader import DomainConfig


def score_stock(
    stock_code: str,
    stock_name: str,
    theme_name: str,
    domain_id: str,
    d: date,
    # 维度一数据: 题材纯度
    theme_revenue_pct: float,       # 题材相关业务收入占比(%)
    has_core_customer_cert: bool,   # 是否有核心客户认证
    has_expansion_plan: bool,       # 是否有扩产计划
    is_top3_in_sector: bool,        # 是否行业前3
    # 维度二数据: 财务质地
    revenue_yoy: float,             # 营收同比(%)
    net_profit_yoy: float,          # 扣非净利润同比(%)
    gross_margin: float,            # 毛利率(%)
    roe: float,                     # ROE(%)
    operating_cf_ratio: float,      # 经营现金流/净利润
    debt_ratio: float,              # 资产负债率(%)
    goodwill_ratio: float,          # 商誉/净资产(%)
    pledge_ratio: float,            # 大股东质押率(%)
    # 维度三数据: 主力行为
    lhb_net_buy_30d: float,         # 近30天龙虎榜净买入(万)
    lhb_institution_count: int,     # 龙虎榜机构上榜次数
    north_flow_30d: float,          # 北向30日净买入(万)
    institution_visit_count: int,   # 近90天机构调研次数
    shareholder_count_change: float, # 股东人数环比变化(%)
    # 维度四数据: 技术位置
    pct_from_ma20: float,           # 距20日均线偏离(%)
    volume_trend: float,            # 成交量趋势(5日/20日均量)
    # 维度五数据: 风险控制
    monthly_return: float,          # 近1月涨幅(%)
    has_violation_record: bool,     # 是否有违规记录
    # 权重
    config: DomainConfig,
    # 前视偏差防护
    publish_date_used: Optional[date] = None,
) -> FiveDimScore:
    """五维综合评分"""
    w = config.stock_five_dim_weights

    # 维度一: 题材纯度 (0-25)
    score_purity = 0.0
    score_purity += min(theme_revenue_pct / 80 * 15, 15)  # 收入占比: 80%=满分
    if is_top3_in_sector: score_purity += 5
    if has_core_customer_cert: score_purity += 3
    if has_expansion_plan: score_purity += 2
    score_purity = min(score_purity, 25)

    # 维度二: 财务质地 (0-20)
    score_financial = 0.0
    score_financial += min(max(revenue_yoy, 0) / 100 * 5, 5)  # 营收增速
    score_financial += min(max(net_profit_yoy, 0) / 200 * 5, 5)  # 利润增速
    if gross_margin > 40: score_financial += 3
    elif gross_margin > 25: score_financial += 2
    if roe > 15: score_financial += 3
    elif roe > 10: score_financial += 2
    if operating_cf_ratio > 0.8: score_financial += 2
    # 安全扣分
    if debt_ratio > 70: score_financial -= 2
    if goodwill_ratio > 30: score_financial -= 2
    if pledge_ratio > 50: score_financial -= 2
    score_financial = max(0, min(score_financial, 20))

    # 维度三: 主力行为 (0-20)
    score_capital = 0.0
    if lhb_net_buy_30d > 5000: score_capital += 5
    elif lhb_net_buy_30d > 1000: score_capital += 3
    score_capital += min(lhb_institution_count * 3, 6)
    if north_flow_30d > 10000: score_capital += 4
    elif north_flow_30d > 1000: score_capital += 2
    score_capital += min(institution_visit_count / 5 * 3, 3)
    if shareholder_count_change < -10: score_capital += 2
    elif shareholder_count_change < 0: score_capital += 1
    score_capital = min(score_capital, 20)

    # 维度四: 技术位置 (0-20)
    score_technical = 0.0
    if -3 <= pct_from_ma20 <= 3: score_technical = 12  # 均线附近
    elif -10 <= pct_from_ma20 < -3: score_technical = 8  # 回调中
    elif 3 < pct_from_ma20 <= 10: score_technical = 6  # 略偏高
    elif pct_from_ma20 > 10: score_technical = 3  # 追高
    else: score_technical = 4
    # volume_trend: 数值=量比(>1.5放量), 字符串="rising"/"falling"/"flat"
    if isinstance(volume_trend, str):
        if volume_trend.lower() in ("rising", "up"):
            score_technical += 3
        elif volume_trend.lower() in ("falling", "down"):
            score_technical += 1
    else:
        try:
            trend_val = float(volume_trend)
            if trend_val > 1.5: score_technical += 3
            elif trend_val > 1.0: score_technical += 2
        except (TypeError, ValueError):
            pass
    score_technical = min(score_technical + 5, 20)  # 基础分 5

    # 维度五: 风险控制 (0-15)
    score_risk = 10.0
    if monthly_return > 50: score_risk -= 5
    elif monthly_return > 30: score_risk -= 3
    elif monthly_return > 100: score_risk -= 8  # 月涨幅>100%严重警告
    if has_violation_record: score_risk -= 5
    if pledge_ratio > 70: score_risk -= 3
    score_risk = max(0, min(score_risk, 15))

    # 加权总分
    total = (
        score_purity * w.weight_purity / 0.25 +
        score_financial * w.weight_financial / 0.20 +
        score_capital * w.weight_capital / 0.20 +
        score_technical * w.weight_technical / 0.20 +
        score_risk * w.weight_risk / 0.15
    )
    total = round(min(total, 100), 1)

    # 纯度评级
    if total >= 85: grade = 'S'
    elif total >= 70: grade = 'A'
    elif total >= 55: grade = 'B'
    else: grade = 'C'

    # 一票否决
    if pledge_ratio > 80 or goodwill_ratio > 50 or monthly_return > 100:
        total = min(total, 30)
        grade = 'C'

    return FiveDimScore(
        date=d, domain_id=domain_id, stock_code=stock_code, stock_name=stock_name,
        theme_name=theme_name, total_score=total,
        score_purity=round(score_purity, 1), score_financial=round(score_financial, 1),
        score_capital=round(score_capital, 1), score_technical=round(score_technical, 1),
        score_risk=round(score_risk, 1), purity_grade=grade,
        publish_date_used=publish_date_used,
    )


if __name__ == '__main__':
    from core.domain.domain_loader import load_domain
    from core.pipeline import resolve_domain_id
    resolved_domain = resolve_domain_id(None)
    config = load_domain(resolved_domain)
    score = score_stock(
        stock_code='300308', stock_name='中际旭创', theme_name='CPO光互联',
        domain_id=resolved_domain, d=date.today(),
        theme_revenue_pct=82, has_core_customer_cert=True,
        has_expansion_plan=True, is_top3_in_sector=True,
        revenue_yoy=150, net_profit_yoy=200, gross_margin=45, roe=25,
        operating_cf_ratio=1.2, debt_ratio=35, goodwill_ratio=5, pledge_ratio=8,
        lhb_net_buy_30d=12000, lhb_institution_count=3,
        north_flow_30d=38000, institution_visit_count=8,
        shareholder_count_change=-35,
        pct_from_ma20=8, volume_trend=1.8,
        monthly_return=15, has_violation_record=False,
        config=config,
    )
    print(f'{score.stock_name}: {score.total_score} ({score.purity_grade})')
    print(f'  P={score.score_purity} F={score.score_financial} C={score.score_capital} T={score.score_technical} R={score.score_risk}')
    print('FiveDimScorer OK')
