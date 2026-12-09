"""题材热度评分引擎 — 纯函数，领域权重可配置"""

from typing import List, Dict, Optional
from datetime import date
import pandas as pd
import numpy as np
from data.models import ThemeScore
from core.domain.domain_loader import DomainConfig
from utils.logger import logger


def score_theme(
    theme_name: str,
    sector_data: pd.DataFrame,       # sector_daily rows for this theme
    anomaly_events: pd.DataFrame,    # anomaly_events rows for this theme
    capital_flow: pd.DataFrame,      # capital_net_flow data
    config: DomainConfig,
) -> ThemeScore:
    """
    对单个题材进行热度评分。

    Args:
        theme_name: 题材名称
        sector_data: 板块日度数据(最近N天)
        anomaly_events: 异动事件列表
        capital_flow: 资金流向数据
        config: 领域配置(含评分权重)

    Returns:
        ThemeScore with total score and breakdown
    """
    w = config.theme_hot_weights

    # 1. 涨停维度 (0-30分)
    limit_up_count = sector_data['limit_up_count'].iloc[-1] if len(sector_data) > 0 else 0
    score_limit_up = min(limit_up_count / 10 * 30, 30)  # 10只涨停=满分

    # 涨停梯队加分: 检查最近3天是否有多日连续涨停
    recent = sector_data.tail(3) if len(sector_data) >= 3 else sector_data
    consecutive = 0
    for i in range(len(recent) - 1, 0, -1):
        if recent.iloc[i]['limit_up_count'] >= recent.iloc[i-1]['limit_up_count']:
            consecutive += 1
    if consecutive >= 2:
        score_limit_up = min(score_limit_up + 5, 30)  # 梯队加分

    # 2. 资金维度 (0-25分)
    sector_volume = sector_data['volume'].iloc[-1] if len(sector_data) > 0 else 0
    volume_ratio = sector_data['volume_ratio'].iloc[-1] if 'volume_ratio' in sector_data.columns and len(sector_data) > 0 else 0
    # 成交占比: >8%→15分, >5%→10分, >3%→5分
    if volume_ratio > 8:
        vol_score = 15
    elif volume_ratio > 5:
        vol_score = 10
    elif volume_ratio > 3:
        vol_score = 5
    else:
        vol_score = 2

    # 主力资金净流入
    net_flow = capital_flow['capital_net_flow'].sum() if 'capital_net_flow' in capital_flow.columns else 0
    if net_flow > 50:
        flow_score = 10
    elif net_flow > 20:
        flow_score = 7
    elif net_flow > 5:
        flow_score = 4
    else:
        flow_score = 1

    score_capital = min(vol_score + flow_score, 25)

    # 3. 催化维度 (0-25分)
    # 基于异动事件类型的加权计数
    catalyst_map = {
        'limit_up_anomaly': 8, 'price_jump': 10, 'capital_flow': 7,
        'research_surge': 6, 'news_surge': 5, 'north_flow_anomaly': 4,
    }
    score_catalyst = 5  # 基础分
    for _, event in anomaly_events.iterrows():
        score_catalyst += catalyst_map.get(event.get('event_type', ''), 3)
    score_catalyst = min(score_catalyst, 25)

    # 4. 持续性维度 (0-20分)
    days = len(sector_data)
    score_continuity = min(days / 30 * 20, 20)  # 30天=满分

    # 综合分
    total = (
        score_limit_up * w.weight_limit_up / 0.30 +
        score_capital * w.weight_capital / 0.25 +
        score_catalyst * w.weight_catalyst / 0.25 +
        score_continuity * w.weight_continuity / 0.20
    )
    total = min(total, 100)

    # 生命周期判定
    if days <= 3 and total < 60:
        stage = "budding"
    elif total >= 80:
        stage = "surging"
    elif total >= 50:
        stage = "diffusing"
    else:
        stage = "receding"

    return ThemeScore(
        date=date.today(),
        domain_id=config.id,
        theme_name=theme_name,
        total_score=round(total, 1),
        score_limit_up=round(score_limit_up, 1),
        score_capital=round(score_capital, 1),
        score_catalyst=round(score_catalyst, 1),
        score_continuity=round(score_continuity, 1),
        lifecycle_stage=stage,
    )


def score_all(
    d: date,
    domain_id: str,
    sector_data: pd.DataFrame,
    anomaly_data: pd.DataFrame,
    capital_data: pd.DataFrame,
    config: DomainConfig,
) -> List[ThemeScore]:
    """对某日所有题材进行热度评分并排名"""
    # Resolve theme/sector column name from candidates
    THEME_COLUMN_CANDIDATES = ['theme_name', 'sector_name', 'name', '板块名称']
    theme_col = None
    for col in THEME_COLUMN_CANDIDATES:
        if col in sector_data.columns:
            theme_col = col
            break
    if theme_col is None:
        logger.error(f"[HotScorer] No theme/sector column found. Columns: {list(sector_data.columns)}")
        return []

    themes = sector_data[theme_col].unique()
    scores = []
    for theme in themes:
        try:
            theme_sector = sector_data[sector_data[theme_col] == theme]
            # Handle anomaly_data column lookup
            anomaly_col = None
            for col in THEME_COLUMN_CANDIDATES:
                if col in anomaly_data.columns:
                    anomaly_col = col
                    break
            theme_anomaly = anomaly_data[anomaly_data[anomaly_col] == theme] if anomaly_col and len(anomaly_data) > 0 else anomaly_data
            # Handle capital_data column lookup
            capital_col = None
            for col in THEME_COLUMN_CANDIDATES:
                if col in capital_data.columns:
                    capital_col = col
                    break
            theme_capital = capital_data[capital_data[capital_col] == theme] if capital_col and len(capital_data) > 0 else capital_data
            score = score_theme(str(theme), theme_sector, theme_anomaly, theme_capital, config)
            scores.append(score)
        except Exception:
            continue

    scores.sort(key=lambda s: s.total_score, reverse=True)
    return scores


def compute_consecutive_days(theme_name: str, historical_scores: pd.DataFrame) -> int:
    """计算某个题材连续上榜天数"""
    if historical_scores.empty:
        return 0
    theme_data = historical_scores[historical_scores['theme_name'] == theme_name].sort_values('date', ascending=False)
    if theme_data.empty:
        return 0
    consecutive = 1
    for i in range(1, len(theme_data)):
        d1 = pd.to_datetime(theme_data.iloc[i-1]['date'])
        d2 = pd.to_datetime(theme_data.iloc[i]['date'])
        if (d1 - d2).days <= 2:  # 假期容忍
            consecutive += 1
        else:
            break
    return consecutive


# Command-line test
if __name__ == '__main__':
    from core.domain.domain_loader import load_domain
    from core.pipeline import resolve_domain_id
    resolved_domain = resolve_domain_id(None)
    config = load_domain(resolved_domain)
    # Mock data test
    mock_sector = pd.DataFrame([{
        'date': '2026-06-24', 'theme_name': 'CPO光互联',
        'pct_change': 3.5, 'volume': 480, 'volume_ratio': 8.2,
        'limit_up_count': 12, 'capital_net_flow': 58,
    }])
    mock_anomaly = pd.DataFrame([{
        'event_type': 'limit_up_anomaly', 'theme_name': 'CPO光互联',
        'severity': 'P1', 'description': '12只涨停,中军涨停',
    }])
    mock_capital = pd.DataFrame([{
        'theme_name': 'CPO光互联', 'capital_net_flow': 58,
    }])
    scores = score_all(date.today(), resolved_domain, mock_sector, mock_anomaly, mock_capital, config)
    for s in scores:
        print(f'{s.theme_name}: {s.total_score} ({s.lifecycle_stage})')
        print(f'  limit_up={s.score_limit_up} capital={s.score_capital} catalyst={s.score_catalyst} continuity={s.score_continuity}')
    print('HotScorer OK')
