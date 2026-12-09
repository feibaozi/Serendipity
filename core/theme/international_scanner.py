"""国际前置信号扫描器 —— 按领域模板动态加载映射"""
from typing import List, Dict
from datetime import date
import pandas as pd
from data.models import InternationalSignal, EventSeverity
from utils.logger import logger

def scan_us_market(tickers_data: Dict[str, float], domain_mapping: Dict[str, List[str]]) -> List[InternationalSignal]:
    """扫描美股AI龙头隔夜表现→生成国际信号列表。
    tickers_data: {'NVDA': 3.2, 'AVGO': -0.8, ...}
    domain_mapping: {'NVDA': {'themes': [...], 'domains': [...]}, ...}
    """
    signals = []
    d = date.today()
    for ticker, change_pct in tickers_data.items():
        if abs(change_pct) < 2: continue
        mapping = domain_mapping.get(ticker, {})
        confidence = 0.85 if abs(change_pct) > 5 else 0.6
        severity = EventSeverity.P1 if abs(change_pct) > 5 else EventSeverity.P2
        signals.append(InternationalSignal(
            date=d, signal_type='us_ai_move', source_ticker=ticker, change_pct=round(change_pct, 2),
            mapped_domains=mapping.get('domains', []), mapped_themes=mapping.get('themes', []),
            confidence=confidence, severity=severity,
            narrative=f'{ticker} {change_pct:+.1f}%'
        ))
    return signals

def scan_capex_change(company: str, capex_change_pct: float) -> InternationalSignal:
    """CSP资本开支变化→高置信度信号"""
    return InternationalSignal(
        date=date.today(), signal_type='capex_change', source_ticker=company, change_pct=round(capex_change_pct, 2),
        mapped_themes=['全AI算力链'], confidence=0.90 if capex_change_pct > 10 else 0.6,
        severity=EventSeverity.P0 if capex_change_pct > 10 else EventSeverity.P1
    )
