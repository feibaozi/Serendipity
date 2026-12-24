"""0-LLM Deterministic Anomaly & Divergence Signal Engine (Wave 3 · Package R5).

Pure deterministic rule engine with zero external requests, zero DB writes, and
`llm_calls=0`. Emits at most 3 high-SNR signal tags per stock, each carrying
explicit traceable numeric evidence:
1. `unlock_overhang_near`      (解禁压制临近, risk)
2. `growth_valuation_mismatch` (业绩估值错配, bullish)
3. `high_level_divergence`     (高位分歧预警, warning)
4. `bottom_chip_accumulation`  (底部筹码收集, bullish)
5. `mainline_resonance`        (主线启动共振, bullish)
"""
from __future__ import annotations

import math
from typing import Any


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _fmt_yi(val: float) -> str:
    abs_v = abs(val)
    if abs_v >= 1e8:
        return f"{abs_v / 1e8:.2f}亿"
    if abs_v >= 1e4:
        return f"{abs_v / 1e4:.0f}万"
    return f"{abs_v:.0f}元"


def evaluate_stock_anomaly_signals(
    metrics: dict[str, Any],
    *,
    max_signals: int = 3,
) -> list[dict[str, Any]]:
    """Evaluate up to `max_signals` deterministic anomaly/divergence tags for a stock."""
    signals: list[dict[str, Any]] = []

    pct_5d = _num(metrics.get("pct_5d"))
    pct_20d = _num(metrics.get("pct_20d"))
    pe_pct = _num(metrics.get("pe_3y_percentile"))
    rev_yoy = _num(metrics.get("revenue_yoy_pct"))
    np_yoy = _num(metrics.get("netprofit_yoy_pct"))
    main_5d = _num(metrics.get("main_net_5d_yuan"))
    etf_5d = _num(metrics.get("etf_passive_5d_yuan"))
    winner_rate = _num(metrics.get("winner_rate_pct"))
    holder_delta = _num(metrics.get("holder_num_delta_pct"))
    unlock_ratio = _num(metrics.get("unlock_ratio_30d_pct"))
    rrg_leading = bool(metrics.get("sector_rrg_leading", False))

    # 1. Unlock overhang near (future 30D unlock >= 3% of float/market cap)
    if unlock_ratio is not None and unlock_ratio >= 3.0:
        signals.append(
            {
                "code": "unlock_overhang_near",
                "label": "解禁压制临近",
                "tone": "risk",
                "evidence": f"未来30天存在占流通/总市值 {unlock_ratio:.1f}% 的大额限售解禁",
            }
        )

    # 2. Growth vs Valuation Mismatch (revenue/netprofit YoY > 25% & PE 3Y percentile < 35%)
    best_growth = max((x for x in (rev_yoy, np_yoy) if x is not None), default=None)
    if best_growth is not None and best_growth > 25.0 and pe_pct is not None and pe_pct < 35.0:
        g_parts: list[str] = []
        if rev_yoy is not None and rev_yoy > 25.0:
            g_parts.append(f"营收+{rev_yoy:.1f}%")
        if np_yoy is not None and np_yoy > 25.0:
            g_parts.append(f"净利+{np_yoy:.1f}%")
        signals.append(
            {
                "code": "growth_valuation_mismatch",
                "label": "业绩估值错配",
                "tone": "bullish",
                "evidence": f"{'/'.join(g_parts)} 且 PE-TTM 位于历史 {pe_pct:.0f}% 低分位",
            }
        )

    # 3. High-level divergence warning (strong run + mainflow outflow + high profit disk)
    strong_run = (pct_5d is not None and pct_5d >= 5.0) or (pct_20d is not None and pct_20d >= 12.0)
    high_profit = winner_rate is None or winner_rate >= 75.0
    if strong_run and main_5d is not None and main_5d < 0 and high_profit:
        run_txt = f"5D {pct_5d:+.1f}%" if pct_5d is not None else f"20D {pct_20d:+.1f}%"
        wr_txt = f"、获利盘 {winner_rate:.0f}%" if winner_rate is not None else ""
        signals.append(
            {
                "code": "high_level_divergence",
                "label": "高位分歧预警",
                "tone": "warning",
                "evidence": f"高位放量({run_txt}{wr_txt})但近5日主力净流出 {_fmt_yi(main_5d)}",
            }
        )

    # 4. Bottom chip accumulation (weak 20D + ETF/mainflow net buy or falling shareholder count)
    if pct_20d is not None and pct_20d <= -3.0:
        acc_reasons: list[str] = []
        if etf_5d is not None and etf_5d > 0:
            acc_reasons.append(f"ETF被动净买 {_fmt_yi(etf_5d)}")
        if main_5d is not None and main_5d > 0:
            acc_reasons.append(f"主力5D净流入 {_fmt_yi(main_5d)}")
        if holder_delta is not None and holder_delta <= -2.0:
            acc_reasons.append(f"股东户数下降 {abs(holder_delta):.1f}%")
        if acc_reasons:
            signals.append(
                {
                    "code": "bottom_chip_accumulation",
                    "label": "底部筹码收集",
                    "tone": "bullish",
                    "evidence": f"近20日回撤 {pct_20d:.1f}% 期间出现{' + '.join(acc_reasons)}",
                }
            )

    # 5. Mainline resonance (5D & 20D positive momentum + positive mainflow or RRG leading)
    if (
        pct_5d is not None
        and pct_5d >= 2.0
        and pct_20d is not None
        and pct_20d >= 4.0
        and ((main_5d is not None and main_5d > 0) or rrg_leading)
    ):
        flow_txt = f"主力5D净流入 {_fmt_yi(main_5d)}" if main_5d is not None and main_5d > 0 else "行业 RRG 领涨共振"
        signals.append(
            {
                "code": "mainline_resonance",
                "label": "主线启动共振",
                "tone": "bullish",
                "evidence": f"5D({pct_5d:+.1f}%)/20D({pct_20d:+.1f}%)动量与{flow_txt}形成共振",
            }
        )

    return signals[: max(1, int(max_signals))]
