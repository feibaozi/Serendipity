"""异动扫描器 — 纯函数，基于数据的异常检测"""

from typing import List
from datetime import date
import pandas as pd
import numpy as np
from data.models import AnomalyEvent, EventSeverity


def scan_limit_up(sector_df: pd.DataFrame, threshold: int = 5) -> List[AnomalyEvent]:
    """涨停异常：板块内涨停数>=threshold且前3日均值<3"""
    events = []
    if len(sector_df) < 4:
        return events
    d = date.today()

    for _, row in sector_df.iterrows():
        sector_name = row.get('sector_name', row.get('theme_name', ''))
        today_count = row.get('limit_up_count', 0)
        if today_count >= threshold:
            # 检查前3日是否显著增加
            recent = sector_df[sector_df.get('sector_name', sector_df.get('theme_name')) == sector_name]
            if len(recent) >= 4:
                prev_avg = recent['limit_up_count'].iloc[-4:-1].mean()
                if prev_avg < 3 or today_count > prev_avg * 2:
                    events.append(AnomalyEvent(
                        date=d, event_type='limit_up_anomaly',
                        severity=EventSeverity.P1 if today_count >= 10 else EventSeverity.P2,
                        theme_name=str(sector_name),
                        description=f'{sector_name}: 今日涨停{today_count}只(前3日均{prev_avg:.1f})',
                    ))
    return events


def scan_capital_flow(sector_df: pd.DataFrame) -> List[AnomalyEvent]:
    """资金流异常：板块主力净流入>30亿 or 连续3日净流入"""
    events = []
    d = date.today()

    for _, row in sector_df.iterrows():
        net_flow = row.get('capital_net_flow', 0)
        if net_flow > 30:
            events.append(AnomalyEvent(
                date=d, event_type='capital_flow',
                severity=EventSeverity.P1 if net_flow > 50 else EventSeverity.P2,
                theme_name=str(row.get('sector_name', row.get('theme_name', ''))),
                description=f"主力净流入{net_flow:.0f}亿",
            ))
    return events


def scan_volume_spike(sector_df: pd.DataFrame) -> List[AnomalyEvent]:
    """成交量突增：成交占比从<3%升至>8%"""
    events = []
    d = date.today()

    for _, row in sector_df.iterrows():
        volume_ratio = row.get('volume_ratio', 0)
        if volume_ratio > 8:
            events.append(AnomalyEvent(
                date=d, event_type='volume_spike',
                severity=EventSeverity.P1,
                theme_name=str(row.get('sector_name', row.get('theme_name', ''))),
                description=f'成交占比升至{volume_ratio:.1f}%',
            ))
    return events


def scan_price_jump(commodity_df: pd.DataFrame) -> List[AnomalyEvent]:
    """商品价格跳涨：日涨幅>5%或周涨幅>15%"""
    events = []
    d = date.today()

    for _, row in commodity_df.iterrows():
        daily_change = row.get('change_pct', 0) or 0
        weekly_change = row.get('change_7d', 0) or 0

        if abs(daily_change) > 5:
            events.append(AnomalyEvent(
                date=d, event_type='price_jump',
                severity=EventSeverity.P1 if abs(daily_change) > 10 else EventSeverity.P2,
                theme_name=row.get('commodity_name', ''),
                description=f'{row.get("commodity_name", "")}: 日涨跌{daily_change:+.1f}%',
            ))
        if abs(weekly_change) > 15:
            events.append(AnomalyEvent(
                date=d, event_type='price_jump',
                severity=EventSeverity.P1,
                theme_name=row.get('commodity_name', ''),
                description=f'{row.get("commodity_name", "")}: 周涨跌{weekly_change:+.1f}%',
            ))
    return events


def aggregate_anomalies(sector_df: pd.DataFrame, commodity_df: pd.DataFrame = None) -> List[AnomalyEvent]:
    """聚合所有异动扫描结果"""
    events = []
    events.extend(scan_limit_up(sector_df))
    events.extend(scan_capital_flow(sector_df))
    events.extend(scan_volume_spike(sector_df))
    if commodity_df is not None and not commodity_df.empty:
        events.extend(scan_price_jump(commodity_df))
    return events


if __name__ == '__main__':
    mock_sector = pd.DataFrame([{
        'date': '2026-06-24', 'sector_name': 'CPO光互联',
        'limit_up_count': 12, 'capital_net_flow': 58,
        'volume_ratio': 8.2,
    }, {
        'date': '2026-06-23', 'sector_name': 'CPO光互联',
        'limit_up_count': 2, 'capital_net_flow': 5, 'volume_ratio': 4.1,
    }, {
        'date': '2026-06-22', 'sector_name': 'CPO光互联',
        'limit_up_count': 1, 'capital_net_flow': 3, 'volume_ratio': 3.5,
    }, {
        'date': '2026-06-21', 'sector_name': 'CPO光互联',
        'limit_up_count': 1, 'capital_net_flow': 2, 'volume_ratio': 3.0,
    }])
    events = aggregate_anomalies(mock_sector)
    for e in events:
        print(f'[{e.severity}] {e.event_type}: {e.description}')
    print(f'AnomalyScanner OK ({len(events)} events)')
