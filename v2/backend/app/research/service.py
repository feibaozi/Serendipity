from __future__ import annotations

import json
import hashlib
from datetime import date, datetime, timezone
from typing import Any, Callable

from app.backtests.benchmark import list_benchmark_daily_records
from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.data_sources.router import get_index_daily, get_stock_daily, normalize_stock_code
from app.db.connection import get_conn, get_market_db_path, init_db
from app.market_universe.scope import resolve_universe_scope
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    resolve_domain_universe_scope,
)
from app.research.cost_sensitivity import build_cost_sensitivity
from app.research.conclusion_robustness import build_conclusion_robustness_summary
from app.themes.service import get_theme_detail

DailyReader = Callable[..., dict[str, Any]]
ThemeReader = Callable[..., dict[str, Any]]

DEFAULT_REVIEW_HORIZONS = [1, 5, 10, 20, 60]
STANDARD_RESEARCH_SETTLEMENT_HORIZONS = [5, 10, 20]
DEFAULT_BENCHMARK_SYMBOL = '000300.XSHG'
DEFAULT_BENCHMARK_NAME = '\u6caa\u6df1300'
RESEARCH_SIMILAR_CASES_VERSION = 'research_similar_cases_rule_v1'
RESEARCH_OBSERVATION_POINTS_VERSION = 'research_observation_points_rule_v1'
RESEARCH_CONCLUSION_READINESS_VERSION = 'research_conclusion_readiness_v1'
MIN_SIMILAR_SETTLED_CASES_FOR_OBSERVATION = 2


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _loads(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or '')
    except json.JSONDecodeError:
        return fallback


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, '', '-'):
            return None
        return float(str(value).replace(',', ''))
    except (TypeError, ValueError):
        return None


def _date10(value: str | None) -> str:
    raw = str(value or '').strip()
    if len(raw) >= 10 and raw[4:5] == '-' and raw[7:8] == '-':
        return raw[:10]
    if len(raw) >= 8 and raw[:8].isdigit():
        return f'{raw[:4]}-{raw[4:6]}-{raw[6:8]}'
    return date.today().isoformat()


def _optional_date10(value: str | None) -> str | None:
    return _date10(value) if value else None


def _normalize_daily_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    rows = ((result.get('data') or {}).get('records') or []) if result.get('ok') else []
    normalized = []
    for row in rows:
        raw_date = row.get('date') or row.get('trade_date') or row.get('交易日期') or row.get('日期')
        close = row.get('close') if row.get('close') not in (None, '') else row.get('收盘')
        normalized.append({'trade_date': _date10(str(raw_date or '')), 'close': _to_float(close), 'raw_row': row})
    normalized = [row for row in normalized if row.get('trade_date') and row.get('close') is not None]
    normalized.sort(key=lambda item: item['trade_date'])
    return normalized


def _read_qdc_stock_daily(
    *,
    symbol: str,
    start_date: str | None = None,
    limit: int = 500,
    pricing_mode: str = 'hfq',
) -> dict[str, Any]:
    from app.platform_data.query_facade import get_latest_market_trade_day, get_stock_daily as qdc_stock_daily

    start_iso = _date10(start_date) if start_date else '2000-01-01'
    end_iso = get_latest_market_trade_day() or date.today().isoformat()
    if start_iso > end_iso:
        return {'ok': False, 'data': {'records': [], 'source': {'source_id': 'qdc/qdc_market.sqlite'}}, 'error': 'start_after_latest_market_day'}
    try:
        rows = qdc_stock_daily(symbol, start_iso, end_iso, adj_mode=pricing_mode)
    except ValueError as exc:
        return {'ok': False, 'data': {'records': [], 'source': {'source_id': 'qdc/qdc_market.sqlite'}}, 'error': str(exc)}
    records = []
    pub_id = None
    for row in rows[: max(1, int(limit))]:
        pub_id = row.get('publication_id') or pub_id
        use_close = row.get('close_hfq') if (pricing_mode == 'hfq' and row.get('close_hfq') is not None) else row.get('close')
        records.append({
            'trade_date': row['trade_day'],
            'close': use_close,
            'raw_close': row.get('close'),
            'hfq_factor': row.get('hfq_factor'),
            'publication_id': row.get('publication_id'),
        })
    return {
        'ok': bool(records),
        'data': {
            'records': records,
            'source': {
                'source_id': 'qdc/qdc_market.sqlite',
                'provider': 'qdc_market',
                'pricing_mode': pricing_mode,
                'publication_id': pub_id,
            },
        },
        'error': None if records else 'No QDC stock daily records',
    }


def _read_local_benchmark_daily(
    *,
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
) -> dict[str, Any]:
    rows = list_benchmark_daily_records(
        symbol,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    is_qdc = get_market_db_path(configured_only=True) is not None
    pub_id = rows[0].get('publication_id') if rows else None
    return {
        'ok': bool(rows),
        'data': {
            'records': rows,
            'source': {
                'source_id': 'qdc/qdc_market.sqlite' if is_qdc else 'v2/benchmark_daily_v2',
                'provider': 'qdc_market' if is_qdc else 'local_database',
                'endpoint': 'index_daily' if is_qdc else 'benchmark_daily_v2',
                'publication_id': pub_id,
            },
        },
        'error': None if rows else 'No local benchmark records',
    }


def _price_points(rows: list[dict[str, Any]], entry_date: str, horizon_days: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, Any]]]:
    eligible = [row for row in rows if row['trade_date'] >= entry_date]
    if not eligible:
        return None, None, []
    entry = eligible[0]
    if len(eligible) <= horizon_days:
        return entry, None, eligible
    return entry, eligible[horizon_days], eligible[: horizon_days + 1]


def _max_drawdown(prices: list[float]) -> float | None:
    if not prices:
        return None
    peak = prices[0]
    worst = 0.0
    for price in prices:
        if price > peak:
            peak = price
        if peak:
            worst = min(worst, (price - peak) / peak * 100)
    return round(worst, 4)

def _return_from_rows(rows: list[dict[str, Any]], entry_date: str, horizon_days: int) -> dict[str, Any]:
    entry, exit_point, path = _price_points(rows, entry_date, horizon_days)
    row_return = None
    max_dd = None
    status = 'insufficient_data'
    if entry and exit_point and entry.get('close'):
        row_return = round((exit_point['close'] - entry['close']) / entry['close'] * 100, 4)
        prices = [float(item['close']) for item in path if item.get('close') is not None]
        max_dd = _max_drawdown(prices)
        status = 'settled'
    elif entry:
        status = 'ongoing'
    return {
        'entry_trade_date': entry.get('trade_date') if entry else entry_date,
        'entry_price': entry.get('close') if entry else None,
        'exit_trade_date': exit_point.get('trade_date') if exit_point else None,
        'exit_price': exit_point.get('close') if exit_point else None,
        'return_pct': row_return,
        'max_drawdown_pct': max_dd,
        'status': status,
    }


def _return_series(rows: list[dict[str, Any]], entry_date: str, max_days: int) -> list[dict[str, Any]]:
    eligible = [row for row in rows if row['trade_date'] >= entry_date]
    if not eligible:
        return []
    entry_price = eligible[0].get('close')
    if not entry_price:
        return []
    series = []
    for index, row in enumerate(eligible[: max_days + 1]):
        close = row.get('close')
        if close is None:
            continue
        series.append(
            {
                'day_index': index,
                'trade_date': row['trade_date'],
                'return_pct': round((float(close) - float(entry_price)) / float(entry_price) * 100, 4),
                'close': close,
            }
        )
    return series


def _weighted_curve(stock_series: list[dict[str, Any]], benchmark_series: list[dict[str, Any]], max_days: int) -> list[dict[str, Any]]:
    benchmark_by_day = {int(item['day_index']): item for item in benchmark_series}
    curve = []
    for day_index in range(max_days + 1):
        stock_points = []
        for stock in stock_series:
            point = next((item for item in stock['series'] if int(item['day_index']) == day_index), None)
            if point is not None:
                stock_points.append((stock, point))
        if not stock_points:
            continue
        basket_return = round(sum(float(stock['weight']) * float(point['return_pct']) for stock, point in stock_points), 4)
        benchmark_point = benchmark_by_day.get(day_index)
        benchmark_return = benchmark_point.get('return_pct') if benchmark_point else None
        excess_return = round(basket_return - float(benchmark_return), 4) if benchmark_return is not None else None
        curve.append(
            {
                'day_index': day_index,
                'trade_date': stock_points[0][1]['trade_date'],
                'basket_return_pct': basket_return,
                'benchmark_return_pct': benchmark_return,
                'excess_return_pct': excess_return,
                'settled_count': len(stock_points),
                'stock_count': len(stock_series),
            }
        )
    return curve


def _stock_attribution(detail_rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for item in detail_rows:
        contribution = item.get('contribution_pct')
        if contribution is None:
            continue
        rows.append(
            {
                'stock_code': item.get('stock_code'),
                'stock_name': item.get('stock_name'),
                'weight': item.get('weight'),
                'return_pct': item.get('return_pct'),
                'contribution_pct': contribution,
                'max_drawdown_pct': item.get('max_drawdown_pct'),
                'entry_trade_date': item.get('entry_trade_date'),
                'exit_trade_date': item.get('exit_trade_date'),
                'entry_price': item.get('entry_price'),
                'exit_price': item.get('exit_price'),
            }
        )
    positive = sorted([row for row in rows if float(row.get('contribution_pct') or 0) > 0], key=lambda row: float(row.get('contribution_pct') or 0), reverse=True)
    negative = sorted([row for row in rows if float(row.get('contribution_pct') or 0) < 0], key=lambda row: float(row.get('contribution_pct') or 0))
    total_abs = sum(abs(float(row.get('contribution_pct') or 0)) for row in rows)
    top_abs = max([abs(float(row.get('contribution_pct') or 0)) for row in rows], default=0)
    return {
        'stocks': sorted(rows, key=lambda row: abs(float(row.get('contribution_pct') or 0)), reverse=True),
        'top_contributors': positive[:3],
        'top_drags': negative[:3],
        'top1_abs_concentration_pct': round(top_abs / total_abs * 100, 2) if total_abs else None,
    }



def _signed_severity(value: Any) -> str:
    parsed = _to_float(value)
    if parsed is None:
        return 'warning'
    if parsed > 0:
        return 'positive'
    if parsed < 0:
        return 'negative'
    return 'neutral'


def _fmt_pct(value: Any, digits: int = 2) -> str:
    parsed = _to_float(value)
    return '-' if parsed is None else f'{parsed:.{digits}f}%'


def _fmt_stock(stock: dict[str, Any] | None) -> str:
    if not stock:
        return '-'
    code = str(stock.get('stock_code') or '').strip()
    name = str(stock.get('stock_name') or '').strip()
    return ' '.join(item for item in [code, name] if item) or '-'


def _explanation_block(title: str, value: str, detail: str, *, code: str, severity: str = 'neutral') -> dict[str, Any]:
    return {
        'title': title,
        'value': value,
        'detail': detail,
        'code': code,
        'severity': severity,
    }


def _review_rule(rule_id: str, label: str, status: str, threshold: str, observed: str, rationale: str) -> dict[str, str]:
    return {
        'rule_id': rule_id,
        'label': label,
        'status': status,
        'threshold': threshold,
        'observed': observed,
        'rationale': rationale,
    }


def _review_explanation(row: dict[str, Any]) -> dict[str, Any]:
    basket_return = row.get('basket_return_pct')
    benchmark_return = row.get('benchmark_return_pct')
    excess_return = row.get('excess_return_pct')
    max_drawdown = row.get('max_drawdown_pct')
    detail = row.get('detail') or {}
    attribution = detail.get('attribution') or {}
    settled_count = int(detail.get('settled_count') or 0)
    stock_count = int(detail.get('stock_count') or 0)
    horizon_days = int(row.get('horizon_days') or 0)
    coverage = round(settled_count / stock_count * 100, 1) if stock_count else 0
    concentration = _to_float(attribution.get('top1_abs_concentration_pct'))
    top_contributors = attribution.get('top_contributors') or []
    top_drags = attribution.get('top_drags') or []
    top = top_contributors[0] if top_contributors else None
    drag = top_drags[0] if top_drags else None

    if excess_return is None:
        verdict = '\u6570\u636e\u4e0d\u8db3\uff0c\u6682\u4e0d\u80fd\u5224\u65ad\u76f8\u5bf9\u8868\u73b0'
        verdict_code = 'insufficient_data'
        verdict_severity = 'warning'
    elif excess_return > 3:
        verdict = '\u663e\u8457\u8dd1\u8d62\u57fa\u51c6'
        verdict_code = 'significant_outperformance'
        verdict_severity = 'positive'
    elif excess_return > 0:
        verdict = '\u5c0f\u5e45\u8dd1\u8d62\u57fa\u51c6'
        verdict_code = 'mild_outperformance'
        verdict_severity = 'positive'
    elif excess_return < -3:
        verdict = '\u663e\u8457\u8dd1\u8f93\u57fa\u51c6'
        verdict_code = 'significant_underperformance'
        verdict_severity = 'negative'
    else:
        verdict = '\u63a5\u8fd1\u57fa\u51c6'
        verdict_code = 'benchmark_like'
        verdict_severity = 'neutral'

    points = []
    if basket_return is not None:
        points.append(f"\u7bee\u5b50\u6536\u76ca {_fmt_pct(basket_return)}")
    if benchmark_return is not None:
        points.append(f"\u57fa\u51c6\u6536\u76ca {_fmt_pct(benchmark_return)}")
    if excess_return is not None:
        points.append(f"\u8d85\u989d\u6536\u76ca {_fmt_pct(excess_return)}")
    if max_drawdown is not None:
        points.append(f"\u533a\u95f4\u6700\u5927\u56de\u64a4 {_fmt_pct(max_drawdown)}")
    if top:
        points.append(f"\u6700\u5927\u8d21\u732e {_fmt_stock(top)} {_fmt_pct(top.get('contribution_pct'))}")
    if drag:
        points.append(f"\u4e3b\u8981\u62d6\u7d2f {_fmt_stock(drag)} {_fmt_pct(drag.get('contribution_pct'))}")
    points.append(f"\u6837\u672c\u8986\u76d6 {settled_count}/{stock_count}\uff0c\u8986\u76d6\u7387 {coverage:.1f}%")

    if excess_return is None:
        action_hint = '\u7b49\u5f85\u66f4\u591a\u4ea4\u6613\u65e5\u6570\u636e\uff0c\u6682\u4e0d\u5efa\u8bae\u5c06\u8be5\u590d\u76d8\u7ed3\u679c\u7528\u4e8e\u7b56\u7565\u5224\u65ad\u3002'
        action_code = 'wait_for_data'
    elif excess_return > 3 and concentration is not None and concentration >= 45:
        action_hint = '\u9898\u6750\u6709\u6548\uff0c\u4f46\u6536\u76ca\u660e\u663e\u53d7\u5355\u7968\u9a71\u52a8\uff0c\u9700\u8981\u8ffd\u8e2a\u9f99\u5934\u6269\u6563\u548c\u8865\u6da8\u5f3a\u5ea6\u3002'
        action_code = 'watch_diffusion'
    elif excess_return > 3:
        action_hint = '\u9898\u6750\u9636\u6bb5\u8868\u73b0\u6709\u6548\uff0c\u53ef\u7ee7\u7eed\u89c2\u5bdf\u50ac\u5316\u3001\u8d44\u91d1\u548c\u4ea7\u4e1a\u94fe\u6269\u6563\u60c5\u51b5\u3002'
        action_code = 'keep_tracking'
    elif excess_return < -3:
        action_hint = '\u9898\u6750\u9636\u6bb5\u8dd1\u8f93\uff0c\u9700\u8981\u590d\u6838\u5165\u9009\u903b\u8f91\u3001\u4e8b\u4ef6\u65f6\u95f4\u548c\u7bee\u5b50\u8986\u76d6\u662f\u5426\u504f\u79bb\u4e3b\u7ebf\u3002'
        action_code = 'recheck_thesis'
    else:
        action_hint = '\u6536\u76ca\u63a5\u8fd1\u57fa\u51c6\uff0c\u5efa\u8bae\u7ed3\u5408\u540e\u7eed\u50ac\u5316\u548c\u677f\u5757\u70ed\u5ea6\u51b3\u5b9a\u662f\u5426\u7ee7\u7eed\u8ddf\u8e2a\u3002'
        action_code = 'observe'

    risk_code = 'normal_drawdown'
    risk_value = '\u56de\u64a4\u53ef\u63a7'
    risk_severity = 'neutral'
    if max_drawdown is None:
        risk_code = 'missing_drawdown'
        risk_value = '\u56de\u64a4\u672a\u7ed3\u7b97'
        risk_severity = 'warning'
    elif max_drawdown <= -10:
        risk_code = 'high_drawdown'
        risk_value = '\u9ad8\u56de\u64a4'
        risk_severity = 'negative'
    elif max_drawdown <= -5:
        risk_code = 'moderate_drawdown'
        risk_value = '\u4e2d\u7b49\u56de\u64a4'
        risk_severity = 'warning'

    contribution_detail = '\u6682\u65e0\u53ef\u7528\u4e2a\u80a1\u5f52\u56e0\u3002'
    if top:
        contribution_detail = f"\u6700\u5927\u6b63\u8d21\u732e\u6765\u81ea {_fmt_stock(top)}\uff0c\u8d21\u732e {_fmt_pct(top.get('contribution_pct'))}\u3002"
    if drag:
        contribution_detail += f" \u6700\u5927\u62d6\u7d2f\u6765\u81ea {_fmt_stock(drag)}\uff0c\u8d21\u732e {_fmt_pct(drag.get('contribution_pct'))}\u3002"
    if concentration is not None:
        contribution_detail += f" \u6700\u5927\u5355\u7968\u8d21\u732e\u96c6\u4e2d\u5ea6 {concentration:.2f}%\u3002"

    structured = {
        'conclusion': _explanation_block('\u603b\u4f53\u7ed3\u8bba', verdict, f"T+{horizon_days} \u7bee\u5b50\u76f8\u5bf9\u57fa\u51c6\u8d85\u989d\u4e3a {_fmt_pct(excess_return)}\u3002", code=verdict_code, severity=verdict_severity),
        'return_diagnosis': _explanation_block('\u6536\u76ca\u8bca\u65ad', _fmt_pct(basket_return), f"\u7bee\u5b50\u7b49\u6743\u6536\u76ca {_fmt_pct(basket_return)}\uff0c\u6837\u672c {settled_count}/{stock_count}\u3002", code='basket_return', severity=_signed_severity(basket_return)),
        'benchmark_diagnosis': _explanation_block('\u57fa\u51c6\u5bf9\u7167', _fmt_pct(benchmark_return), f"\u57fa\u51c6\u540c\u671f\u6536\u76ca {_fmt_pct(benchmark_return)}\uff0c\u8d85\u989d {_fmt_pct(excess_return)}\u3002", code='benchmark_excess', severity=_signed_severity(excess_return)),
        'contribution_diagnosis': _explanation_block('\u4e2a\u80a1\u5f52\u56e0', _fmt_pct(top.get('contribution_pct') if top else None), contribution_detail, code='stock_attribution', severity='neutral'),
        'risk_diagnosis': _explanation_block('\u98ce\u9669\u8bca\u65ad', risk_value, f"\u533a\u95f4\u52a0\u6743\u6700\u5927\u56de\u64a4 {_fmt_pct(max_drawdown)}\u3002", code=risk_code, severity=risk_severity),
        'coverage_diagnosis': _explanation_block('\u6837\u672c\u8986\u76d6', f'{coverage:.1f}%', f"\u5df2\u7ed3\u7b97 {settled_count} \u53ea\uff0c\u7bee\u5b50\u5171 {stock_count} \u53ea\uff0c\u8986\u76d6\u7387 {coverage:.1f}%\u3002", code='coverage', severity='positive' if coverage >= 80 else 'warning'),
        'action_hint': _explanation_block('\u64cd\u4f5c\u63d0\u793a', '\u540e\u7eed\u8ddf\u8e2a\u5efa\u8bae', action_hint, code=action_code, severity='neutral'),
    }

    rules = [
        _review_rule('significant_outperformance', '\u663e\u8457\u8dd1\u8d62', 'hit' if excess_return is not None and excess_return > 3 else 'miss', '\u8d85\u989d\u6536\u76ca > 3%', _fmt_pct(excess_return), '\u7528\u4e8e\u5224\u65ad\u9898\u6750\u7bee\u5b50\u662f\u5426\u660e\u663e\u8dd1\u8d62\u5bbd\u57fa\u3002'),
        _review_rule('significant_underperformance', '\u663e\u8457\u8dd1\u8f93', 'hit' if excess_return is not None and excess_return < -3 else 'miss', '\u8d85\u989d\u6536\u76ca < -3%', _fmt_pct(excess_return), '\u7528\u4e8e\u8bc6\u522b\u9898\u6750\u9a8c\u8bc1\u5931\u6548\u6216\u5165\u9009\u7bee\u5b50\u504f\u79bb\u4e3b\u7ebf\u3002'),
        _review_rule('single_stock_driven', '\u5355\u7968\u9a71\u52a8', 'hit' if concentration is not None and concentration >= 45 else 'miss', '\u6700\u5927\u5355\u7968\u8d21\u732e\u96c6\u4e2d\u5ea6 >= 45%', _fmt_pct(concentration), '\u7528\u4e8e\u533a\u5206\u677f\u5757\u6269\u6563\u548c\u5355\u4e00\u9f99\u5934\u8d21\u732e\u3002'),
        _review_rule('high_drawdown', '\u9ad8\u56de\u64a4', 'hit' if max_drawdown is not None and max_drawdown <= -10 else 'miss', '\u6700\u5927\u56de\u64a4 <= -10%', _fmt_pct(max_drawdown), '\u7528\u4e8e\u8861\u91cf\u4e70\u5165\u540e\u627f\u53d7\u56de\u64a4\u7684\u5b9e\u76d8\u538b\u529b\u3002'),
        _review_rule('coverage_complete', '\u6837\u672c\u8986\u76d6\u5145\u8db3', 'hit' if coverage >= 80 else 'miss', '\u5df2\u7ed3\u7b97\u6837\u672c\u8986\u76d6\u7387 >= 80%', f'{coverage:.1f}%', '\u8986\u76d6\u4e0d\u8db3\u65f6\uff0c\u590d\u76d8\u7ed3\u8bba\u53ea\u80fd\u4f5c\u4e3a\u6682\u65f6\u53c2\u8003\u3002'),
        _review_rule('has_stock_driver', '\u5177\u5907\u4e2a\u80a1\u5f52\u56e0', 'hit' if bool(top or drag) else 'miss', '\u81f3\u5c11\u6709\u4e00\u53ea\u4e2a\u80a1\u53ef\u8ba1\u7b97\u8d21\u732e', _fmt_stock(top or drag), '\u7528\u4e8e\u89e3\u91ca\u6536\u76ca\u6765\u6e90\uff0c\u907f\u514d\u53ea\u770b\u7bee\u5b50\u603b\u6536\u76ca\u3002'),
    ]

    return {
        'verdict': verdict,
        'summary': '\uff1b'.join(points),
        'coverage_pct': coverage,
        'method': 'equal_weight_basket_vs_hs300_index',
        'structured': structured,
        'rules': rules,
    }

def _basket_from_theme(theme: dict[str, Any], stock_limit: int, weight_mode: str) -> list[dict[str, Any]]:
    stocks = list(theme.get('stocks') or [])[: max(1, min(stock_limit, 50))]
    if not stocks:
        return []
    if weight_mode != 'equal':
        raise ValueError(f'Unsupported weight_mode: {weight_mode}')
    boundary_codes = {
        normalize_stock_code(str(item.get('stock_code') or ''))
        for item in list_confirmed_financial_exemption_cells()
        if normalize_stock_code(str(item.get('stock_code') or ''))
    }
    usable_stocks = [
        stock
        for stock in stocks
        if normalize_stock_code(str(stock.get('stock_code') or '')) not in boundary_codes
    ]
    weight = round(1 / len(usable_stocks), 8) if usable_stocks else 0.0
    basket = []
    for stock in usable_stocks:
        code = normalize_stock_code(str(stock.get('stock_code') or ''))
        if not code:
            continue
        basket.append(
            {
                'stock_code': code,
                'stock_name': stock.get('stock_name'),
                'weight': weight,
                'selection_reason': {
                    'method': 'theme_stock_mapping',
                    'theme_id': theme.get('theme_id'),
                    'theme_name': theme.get('theme_name'),
                    'bottleneck_score': (theme.get('bottleneck_score') or {}).get('total_score'),
                },
            }
        )
    return basket


def _persist_event(event: dict[str, Any], basket: list[dict[str, Any]]) -> None:
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, chain_node_id,
             universe_snapshot_id, scope_status, source_score_record_key, user_note, status,
             metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event['research_event_id'],
                event['event_time'],
                event['event_type'],
                event.get('domain_id'),
                event.get('theme_id'),
                event.get('chain_node_id'),
                event.get('universe_snapshot_id') or QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
                event.get('scope_status') or QDC_NATIVE_SCOPE_STATUS,
                event.get('source_score_record_key'),
                event.get('user_note'),
                event.get('status') or 'active',
                _json(event.get('metadata') or {}),
                event['created_at'],
            ),
        )
        for stock in basket:
            conn.execute(
                """
                INSERT OR REPLACE INTO research_basket_v2
                (research_event_id, universe_snapshot_id, stock_code, stock_name, weight,
                 entry_trade_date, entry_price, selection_reason_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event['research_event_id'],
                    event.get('universe_snapshot_id'),
                    stock['stock_code'],
                    stock.get('stock_name'),
                    stock['weight'],
                    stock['entry_trade_date'],
                    stock.get('entry_price'),
                    _json(stock.get('selection_reason') or {}),
                    event['created_at'],
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _persist_returns(
    research_event_id: str,
    returns: list[dict[str, Any]],
    universe_snapshot_id: str | None = None,
) -> None:
    init_db()
    conn = get_conn()
    now = _now()
    try:
        for row in returns:
            conn.execute(
                """
                INSERT OR REPLACE INTO research_basket_return_v2
                (research_event_id, universe_snapshot_id, horizon_days, calc_date,
                 basket_return_pct, benchmark_return_pct, excess_return_pct, max_drawdown_pct,
                 status, detail_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    research_event_id,
                    universe_snapshot_id,
                    row['horizon_days'],
                    row['calc_date'],
                    row.get('basket_return_pct'),
                    row.get('benchmark_return_pct'),
                    row.get('excess_return_pct'),
                    row.get('max_drawdown_pct'),
                    row['status'],
                    _json(row.get('detail') or {}),
                    now,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _persist_basket_updates(research_event_id: str, basket: list[dict[str, Any]]) -> None:
    init_db()
    conn = get_conn()
    try:
        for stock in basket:
            conn.execute(
                'UPDATE research_basket_v2 SET stock_name=?, entry_price=? WHERE research_event_id=? AND stock_code=?',
                (stock.get('stock_name'), stock.get('entry_price'), research_event_id, stock.get('stock_code')),
            )
        conn.commit()
    finally:
        conn.close()


def _persist_event_metadata(research_event_id: str, metadata: dict[str, Any]) -> None:
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            'UPDATE research_event_v2 SET metadata_json=? WHERE research_event_id=?',
            (_json(metadata), research_event_id),
        )
        conn.commit()
    finally:
        conn.close()




def _attach_scope_to_returns(
    returns: list[dict[str, Any]],
    universe_snapshot_id: str | None,
) -> list[dict[str, Any]]:
    for row in returns:
        row['universe_snapshot_id'] = universe_snapshot_id
    return returns




def calculate_basket_returns(
    basket: list[dict[str, Any]],
    horizons: list[int] | None = None,
    daily_reader: DailyReader = get_stock_daily,
    benchmark_symbol: str | None = DEFAULT_BENCHMARK_SYMBOL,
    benchmark_name: str | None = DEFAULT_BENCHMARK_NAME,
    benchmark_reader: DailyReader | None = None,
    pricing_mode: str = 'hfq',
) -> list[dict[str, Any]]:
    if pricing_mode not in {'hfq', 'raw'}:
        raise ValueError(f'Unsupported pricing_mode: {pricing_mode}')
    use_qdc = get_market_db_path(configured_only=True) is not None and daily_reader is get_stock_daily
    active_horizons = sorted({int(item) for item in (horizons or DEFAULT_REVIEW_HORIZONS) if int(item) > 0})
    max_horizon = max(active_horizons or [1])
    results: list[dict[str, Any]] = []
    common_entry_date = str((basket[0] or {}).get('entry_trade_date') or date.today().isoformat()) if basket else date.today().isoformat()
    fetch_limit = max(120, max_horizon + 5)

    effective_benchmark_symbol = benchmark_symbol
    if use_qdc and effective_benchmark_symbol:
        from app.platform_data.query_facade import normalize_qdc_index_code

        effective_benchmark_symbol = normalize_qdc_index_code(effective_benchmark_symbol)

    benchmark_rows: list[dict[str, Any]] = []
    benchmark_source: dict[str, Any] = {}
    if effective_benchmark_symbol:
        if benchmark_reader is not None:
            active_benchmark_reader = benchmark_reader
        elif daily_reader is get_stock_daily:
            active_benchmark_reader = _read_local_benchmark_daily
        else:
            active_benchmark_reader = daily_reader
        benchmark_result = active_benchmark_reader(symbol=effective_benchmark_symbol, start_date=common_entry_date.replace('-', ''), limit=fetch_limit)
        benchmark_rows = _normalize_daily_rows(benchmark_result)
        benchmark_source = ((benchmark_result.get('data') or {}).get('source') or {}) if benchmark_result.get('ok') else {'error': benchmark_result.get('error')}
    benchmark_series = _return_series(benchmark_rows, common_entry_date, max_horizon)

    stock_rows_by_code: dict[str, list[dict[str, Any]]] = {}
    stock_pub_ids: dict[str, Any] = {}
    stock_series = []
    for stock in basket:
        entry_date = str(stock.get('entry_trade_date') or common_entry_date)
        if use_qdc:
            result = _read_qdc_stock_daily(
                symbol=stock['stock_code'],
                start_date=entry_date,
                limit=fetch_limit,
                pricing_mode=pricing_mode,
            )
            stock_pub_ids[stock['stock_code']] = ((result.get('data') or {}).get('source') or {}).get('publication_id')
        else:
            result = daily_reader(symbol=stock['stock_code'], start_date=entry_date.replace('-', ''), limit=fetch_limit)
        rows = _normalize_daily_rows(result)
        stock_rows_by_code[stock['stock_code']] = rows
        series = _return_series(rows, entry_date, max_horizon)
        stock_series.append(
            {
                'stock_code': stock['stock_code'],
                'stock_name': stock.get('stock_name'),
                'weight': stock.get('weight') or 0,
                'series': series,
            }
        )

    full_curve = _weighted_curve(stock_series, benchmark_series, max_horizon)
    for horizon in active_horizons:
        detail_rows = []
        weighted_returns = []
        weighted_drawdowns = []
        for stock in basket:
            entry_date = str(stock.get('entry_trade_date') or common_entry_date)
            rows = stock_rows_by_code.get(stock['stock_code'], [])
            stock_calc = _return_from_rows(rows, entry_date, horizon)
            if stock_calc.get('entry_price') is not None and stock.get('entry_price') in (None, ''):
                stock['entry_price'] = stock_calc.get('entry_price')
            stock_return = stock_calc.get('return_pct')
            max_dd = stock_calc.get('max_drawdown_pct')
            if stock_calc['status'] == 'settled' and stock_return is not None:
                weighted_returns.append(float(stock.get('weight') or 0) * float(stock_return))
                if max_dd is not None:
                    weighted_drawdowns.append(float(stock.get('weight') or 0) * float(max_dd))
            contribution = round(float(stock.get('weight') or 0) * float(stock_return), 4) if stock_calc['status'] == 'settled' and stock_return is not None else None
            detail_rows.append(
                {
                    'stock_code': stock['stock_code'],
                    'stock_name': stock.get('stock_name'),
                    'weight': stock.get('weight'),
                    'contribution_pct': contribution,
                    'pricing_mode': pricing_mode if use_qdc else 'raw',
                    'publication_id': stock_pub_ids.get(stock['stock_code']),
                    **stock_calc,
                }
            )
        settled_count = sum(1 for item in detail_rows if item['status'] == 'settled')
        result_status = 'settled' if settled_count == len(detail_rows) and detail_rows else ('ongoing' if settled_count else 'insufficient_data')
        basket_return = round(sum(weighted_returns), 4) if weighted_returns else None
        max_drawdown = round(sum(weighted_drawdowns), 4) if weighted_drawdowns else None
        benchmark_calc = _return_from_rows(benchmark_rows, common_entry_date, horizon) if effective_benchmark_symbol else {'status': 'insufficient_data', 'return_pct': None}
        benchmark_return = benchmark_calc.get('return_pct')
        excess_return = round(float(basket_return) - float(benchmark_return), 4) if basket_return is not None and benchmark_return is not None else None
        horizon_curve = [point for point in full_curve if int(point.get('day_index') or 0) <= horizon]
        attribution = _stock_attribution(detail_rows)
        first_pub_id = next((v for v in stock_pub_ids.values() if v is not None), None)
        row = {
            'horizon_days': horizon,
            'calc_date': date.today().isoformat(),
            'basket_return_pct': basket_return,
            'benchmark_return_pct': benchmark_return,
            'excess_return_pct': excess_return,
            'max_drawdown_pct': max_drawdown,
            'status': result_status,
            'detail': {
                'pricing_mode': pricing_mode if use_qdc else 'raw',
                'publication_id': first_pub_id,
                'stocks': detail_rows,
                'settled_count': settled_count,
                'stock_count': len(detail_rows),
                'curve': horizon_curve,
                'attribution': attribution,
                'benchmark': {
                    'symbol': effective_benchmark_symbol,
                    'name': benchmark_name,
                    'source': benchmark_source.get('source_id'),
                    'publication_id': benchmark_source.get('publication_id'),
                    **benchmark_calc,
                } if effective_benchmark_symbol else None,
            },
        }
        row['detail']['review'] = _review_explanation(row)
        results.append(row)
    return results


def _theme_push_source_type(source_context: dict[str, Any] | None) -> str:
    context = source_context if isinstance(source_context, dict) else {}
    return str(context.get('source_type') or context.get('entry_point') or 'theme_push').strip() or 'theme_push'


def _theme_push_idempotency_key(
    domain_id: str,
    theme_id: str,
    event_date: str,
    source_type: str,
) -> str:
    return f'theme_push:{domain_id}:{theme_id}:{event_date}:{source_type}'


def _find_existing_theme_push(
    domain_id: str,
    theme_id: str,
    event_date: str,
    source_type: str,
    idempotency_key: str,
) -> str | None:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT research_event_id, metadata_json
            FROM research_event_v2
            WHERE event_type='theme_push'
              AND domain_id=?
              AND theme_id=?
              AND SUBSTR(event_time, 1, 10)=?
            ORDER BY created_at DESC, research_event_id DESC
            """,
            (domain_id, theme_id, event_date),
        ).fetchall()
    finally:
        conn.close()
    for row in rows:
        metadata = _loads(row['metadata_json'], {})
        if metadata.get('idempotency_key') == idempotency_key:
            return row['research_event_id']
        context = metadata.get('source_context') if isinstance(metadata.get('source_context'), dict) else {}
        existing_source_type = _theme_push_source_type(context)
        if existing_source_type == source_type:
            return row['research_event_id']
    return None


def preview_research_event_from_theme(
    domain_id: str,
    theme_id: str,
    *,
    stock_limit: int = 5,
    weight_mode: str = 'equal',
    event_time: str | None = None,
    benchmark_symbol: str | None = DEFAULT_BENCHMARK_SYMBOL,
    benchmark_name: str | None = DEFAULT_BENCHMARK_NAME,
    universe_snapshot_id: str | None = None,
    source_context: dict[str, Any] | None = None,
    theme_reader: ThemeReader = get_theme_detail,
) -> dict[str, Any]:
    """Build the exact event/basket facts that a later create action will use.

    This is deliberately read-only: it checks idempotency and resolves the
    current theme mapping, but never writes an event, basket, or return row.
    """
    event_at = event_time or _now()
    entry_trade_date = _date10(event_at)
    universe_scope = resolve_domain_universe_scope(universe_snapshot_id)
    if universe_snapshot_id and universe_scope.get('status') != QDC_NATIVE_SCOPE_STATUS:
        if universe_scope.get('status') != 'resolved':
            return {'ok': False, 'data': None, 'error': 'research_event_universe_unresolved'}
        if (universe_scope.get('snapshot') or {}).get('as_of_date') != entry_trade_date:
            return {'ok': False, 'data': None, 'error': 'research_event_universe_date_mismatch'}
    normalized_source_context = dict(source_context) if isinstance(source_context, dict) else {}
    source_type = _theme_push_source_type(normalized_source_context)
    idempotency_key = _theme_push_idempotency_key(domain_id, theme_id, entry_trade_date, source_type)

    theme_result = theme_reader(
        domain_id=domain_id,
        theme_id=theme_id,
        stock_limit=stock_limit,
        include_stock_scores=False,
        fact_date=entry_trade_date,
        review_date=entry_trade_date,
        include_review_context=False,
        analysis_cutoff=event_at,
    )
    if not theme_result.get('ok'):
        return {'ok': False, 'data': None, 'error': theme_result.get('error') or 'theme_not_found'}
    theme = ((theme_result.get('data') or {}).get('theme') or {})
    candidate_stocks = list(theme.get('stocks') or [])[: max(1, min(stock_limit, 50))]
    candidate_codes = {
        normalize_stock_code(str(stock.get('stock_code') or ''))
        for stock in candidate_stocks
        if normalize_stock_code(str(stock.get('stock_code') or ''))
    }
    boundary_codes = {
        normalize_stock_code(str(item.get('stock_code') or ''))
        for item in list_confirmed_financial_exemption_cells()
        if normalize_stock_code(str(item.get('stock_code') or ''))
    }
    excluded_boundary_codes = sorted(candidate_codes & boundary_codes)
    basket = _basket_from_theme(theme, stock_limit=stock_limit, weight_mode=weight_mode)
    if not basket:
        return {'ok': False, 'data': None, 'error': 'Theme has no stocks to create research basket'}
    for stock in basket:
        stock['entry_trade_date'] = entry_trade_date
        stock['entry_price'] = None

    existing_id = _find_existing_theme_push(
        domain_id,
        theme_id,
        entry_trade_date,
        source_type,
        idempotency_key,
    )
    research_event_id = f"re_{hashlib.sha256(idempotency_key.encode('utf-8')).hexdigest()[:20]}"
    return {
        'ok': True,
        'data': {
            'preview_version': 'research_event_preview_v1',
            'event': {
                'research_event_id': existing_id or research_event_id,
                'event_type': 'theme_push',
                'event_time': event_at,
                'event_date': entry_trade_date,
                'domain_id': domain_id,
                'theme_id': theme_id,
                'theme_name': theme.get('theme_name') or theme_id,
                'benchmark_symbol': benchmark_symbol,
                'benchmark_name': benchmark_name,
            },
            'theme': {
                'theme_id': theme.get('theme_id') or theme_id,
                'theme_name': theme.get('theme_name') or theme_id,
                'total_score': theme.get('total_score'),
                'rating': theme.get('rating'),
                'stage_label': theme.get('stage_label'),
                'stage_score': theme.get('stage_score'),
                'mainline_score': theme.get('mainline_score'),
                'industrial_logic_score': theme.get('industrial_logic_score'),
                'market_confirmation_score': theme.get('market_confirmation_score'),
            },
            'basket': basket,
            'selection_summary': {
                'candidate_stock_count': len(candidate_codes),
                'selected_stock_count': len(basket),
                'excluded_exception_count': len(excluded_boundary_codes),
                'excluded_exception_stock_codes': excluded_boundary_codes,
            },
            'universe_scope': universe_scope,
            'idempotency_key': idempotency_key,
            'already_exists': bool(existing_id),
            'existing_research_event_id': existing_id,
            'policy': {
                'read_only': True,
                'writes_performed': False,
                'returns_calculated': False,
                'weight_mode': weight_mode,
                'stock_limit': stock_limit,
                'source_type': source_type,
                'excluded_exception_count': len(excluded_boundary_codes),
                'excluded_exception_stock_codes': excluded_boundary_codes,
            },
        },
        'error': None,
    }


def create_research_event_from_theme(
    domain_id: str,
    theme_id: str,
    *,
    stock_limit: int = 5,
    weight_mode: str = 'equal',
    event_time: str | None = None,
    user_note: str | None = None,
    horizons: list[int] | None = None,
    benchmark_symbol: str | None = DEFAULT_BENCHMARK_SYMBOL,
    benchmark_name: str | None = DEFAULT_BENCHMARK_NAME,
    universe_snapshot_id: str | None = None,
    source_context: dict[str, Any] | None = None,
    theme_reader: ThemeReader = get_theme_detail,
    daily_reader: DailyReader = get_stock_daily,
) -> dict[str, Any]:
    normalized_source_context = dict(source_context) if isinstance(source_context, dict) else {}
    source_type = _theme_push_source_type(normalized_source_context)
    preview_result = preview_research_event_from_theme(
        domain_id,
        theme_id,
        stock_limit=stock_limit,
        weight_mode=weight_mode,
        event_time=event_time,
        benchmark_symbol=benchmark_symbol,
        benchmark_name=benchmark_name,
        universe_snapshot_id=universe_snapshot_id,
        source_context=normalized_source_context,
        theme_reader=theme_reader,
    )
    if not preview_result.get('ok'):
        return preview_result
    preview_data = preview_result['data']
    idempotency_key = preview_data['idempotency_key']
    if preview_data.get('already_exists'):
        existing_id = preview_data.get('existing_research_event_id')
        existing = get_research_event(existing_id)
        if existing.get('ok'):
            data = dict(existing.get('data') or {})
            data.update({'created': False, 'already_exists': True, 'idempotency_key': idempotency_key})
            return {'ok': True, 'data': data, 'error': None}
    event_at = preview_data['event']['event_time']
    entry_trade_date = preview_data['event']['event_date']
    research_event_id = preview_data['event']['research_event_id']
    universe_scope = preview_data['universe_scope']
    theme = preview_data['theme']
    basket = preview_data['basket']
    event = {
        'research_event_id': research_event_id,
        'event_time': event_at,
        'event_type': 'theme_push',
        'domain_id': domain_id,
        'theme_id': theme_id,
        'chain_node_id': theme.get('theme_id') or theme_id,
        'universe_snapshot_id': universe_scope.get('universe_snapshot_id') or QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        'scope_status': universe_scope.get('status') or QDC_NATIVE_SCOPE_STATUS,
        'universe_scope': universe_scope,
        'source_score_record_key': None,
        'user_note': user_note,
        'status': 'active',
        'metadata': {
            'weight_mode': weight_mode,
            'stock_limit': stock_limit,
            'theme_name': theme.get('theme_name'),
            'benchmark_symbol': benchmark_symbol,
            'benchmark_name': benchmark_name,
            'source_context': normalized_source_context,
            'source_type': source_type,
            'idempotency_key': idempotency_key,
        },
        'created_at': _now(),
    }
    returns = calculate_basket_returns(basket, horizons=horizons, daily_reader=daily_reader, benchmark_symbol=benchmark_symbol, benchmark_name=benchmark_name)
    returns = _attach_scope_to_returns(returns, event.get('universe_snapshot_id'))
    _persist_event(event, basket)
    _persist_returns(research_event_id, returns, event.get('universe_snapshot_id'))
    return {
        'ok': True,
        'data': {
            'event': event,
            'basket': basket,
            'returns': returns,
            'created': True,
            'already_exists': False,
            'idempotency_key': idempotency_key,
        },
        'error': None,
    }


def create_research_event_from_historical_preview(
    preview: dict[str, Any],
    *,
    user_note: str | None = None,
    recognition_mode: str = 'first_signal',
    recognition_date: str | None = None,
) -> dict[str, Any]:
    """Persist one user-confirmed historical signal preview as a research event.

    The replay remains the source of truth for the event date and basket. This
    function deliberately does not calculate returns; a later settlement task
    owns that side effect.
    """
    preview_id = str(preview.get('preview_id') or '').strip()
    if not preview_id.startswith('rep_'):
        return {'ok': False, 'data': None, 'error': 'Invalid historical preview id'}

    domain_id = str(preview.get('domain_id') or '').strip()
    theme_id = str(preview.get('theme_id') or '').strip()
    stock_code = normalize_stock_code(str(preview.get('stock_code') or '').strip())
    universe_snapshot_id = str(preview.get('universe_snapshot_id') or '').strip()
    first_signal_date = str(
        (preview.get('lifecycle') or {}).get('first_signal_date')
        or preview.get('event_date')
        or ''
    ).strip()
    event_date = str(preview.get('event_date') or first_signal_date).strip()
    if not all((domain_id, theme_id, stock_code, universe_snapshot_id, event_date, first_signal_date)):
        return {'ok': False, 'data': None, 'error': 'Historical preview is missing required identity fields'}
    try:
        first_signal = date.fromisoformat(first_signal_date)
        date.fromisoformat(event_date)
    except ValueError:
        return {'ok': False, 'data': None, 'error': f'Invalid historical event date: {event_date}'}

    mode = str(recognition_mode or 'first_signal').strip()
    if mode not in {'first_signal', 'lagged'}:
        return {'ok': False, 'data': None, 'error': 'recognition_mode must be first_signal or lagged'}
    timeline_dates = {
        str(item.get('trade_date') or '').strip()
        for item in (preview.get('timeline') or [])
        if isinstance(item, dict) and str(item.get('trade_date') or '').strip()
    }
    if mode == 'first_signal':
        selected_date = first_signal_date
        if selected_date not in timeline_dates:
            return {'ok': False, 'data': None, 'error': 'Historical preview timeline does not contain its first signal date'}
    else:
        selected_date = str(recognition_date or '').strip()
        if not selected_date:
            return {'ok': False, 'data': None, 'error': 'Lagged recognition requires recognition_date'}
        try:
            selected_day = date.fromisoformat(selected_date)
        except ValueError:
            return {'ok': False, 'data': None, 'error': f'Invalid recognition date: {selected_date}'}
        if selected_date not in timeline_dates:
            return {'ok': False, 'data': None, 'error': 'recognition_date must be a date in the historical preview timeline'}
        if selected_day <= first_signal:
            return {'ok': False, 'data': None, 'error': 'Lagged recognition date must be after the first signal date'}

    lag_days = max(0, (date.fromisoformat(selected_date) - first_signal).days)

    universe_scope = resolve_domain_universe_scope(universe_snapshot_id)
    if universe_scope.get('status') not in {'resolved', QDC_NATIVE_SCOPE_STATUS}:
        return {
            'ok': False,
            'data': None,
            'error': f"Universe snapshot is not resolved: {universe_scope.get('status') or 'unknown'}",
        }

    if mode == 'first_signal':
        research_event_id = f"re_{preview_id[4:]}"
        source_score_record_key = preview_id
    else:
        digest = hashlib.sha256(f'{preview_id}|{mode}|{selected_date}'.encode('utf-8')).hexdigest()[:24]
        research_event_id = f're_{digest}'
        source_score_record_key = f'{preview_id}|{mode}|{selected_date}'
    existing = get_research_event(research_event_id)
    if existing.get('ok'):
        data = dict(existing.get('data') or {})
        data.update({
            'preview_id': preview_id,
            'recognition_mode': mode,
            'recognition_date': selected_date,
            'created': False,
            'already_exists': True,
        })
        return {'ok': True, 'data': data, 'error': None}

    lifecycle = dict(preview.get('lifecycle') or {})
    evidence = dict(preview.get('evidence') or {})
    event = {
        'research_event_id': research_event_id,
        'event_time': f'{selected_date}T09:30:00+08:00',
        'event_type': 'historical_signal_confirmed',
        'domain_id': domain_id,
        'theme_id': theme_id,
        'chain_node_id': theme_id,
        'universe_snapshot_id': universe_snapshot_id,
        'scope_status': universe_scope.get('status') or 'resolved',
        'source_score_record_key': source_score_record_key,
        'user_note': user_note,
        'status': 'active',
        'metadata': {
            'theme_name': preview.get('theme_name') or theme_id,
            'stock_name': preview.get('stock_name'),
            'historical_preview_id': preview_id,
            'sample_mode': 'historical_backfill',
            'historical_recognition_mode': mode,
            'historical_first_signal_date': first_signal_date,
            'historical_recognition_date': selected_date,
            'historical_lag_days': lag_days,
            'linkage_version': 'historical_research_event_linkage_v1',
            'historical_event_status': preview.get('status'),
            'lifecycle': lifecycle,
            'score_range': dict(preview.get('score_range') or {}),
            'timeline': list(preview.get('timeline') or []),
            'evidence': evidence,
            'returns_deferred': True,
        },
        'created_at': _now(),
    }
    basket = [{
        'stock_code': stock_code,
        'stock_name': preview.get('stock_name'),
        'weight': 1.0,
        'entry_trade_date': selected_date,
        'entry_price': None,
        'selection_reason': {
            'method': 'historical_signal_preview',
            'preview_id': preview_id,
            'theme_id': theme_id,
            'theme_name': preview.get('theme_name') or theme_id,
            'first_signal_date': first_signal_date,
            'recognition_mode': mode,
            'recognition_date': selected_date,
            'lag_days': lag_days,
            'current_action_label': lifecycle.get('current_action_label'),
            'peak_action_label': lifecycle.get('peak_action_label'),
        },
    }]
    _persist_event(event, basket)
    return {
        'ok': True,
        'data': {
            'event': event,
            'basket': basket,
            'returns': [],
            'preview_id': preview_id,
            'recognition_mode': mode,
            'recognition_date': selected_date,
            'created': True,
            'already_exists': False,
        },
        'error': None,
    }


def create_research_event_from_historical_seed(
    *,
    domain_id: str,
    theme_id: str,
    trigger_date: str,
    universe_snapshot_id: str,
    seed_type: str = 'first_valid',
    stock_limit: int = 5,
    user_note: str | None = None,
) -> dict[str, Any]:
    """Create one deterministic, point-in-time reconstructed research event."""
    from app.research.historical_seed import SEED_TYPES, HISTORICAL_SEED_VERSION, get_historical_seed_selection

    mode = str(seed_type or 'first_valid').strip()
    if mode not in SEED_TYPES:
        return {'ok': False, 'data': None, 'error': 'seed_type must be first_valid, confirmation or lagged'}
    selection = get_historical_seed_selection(
        domain_id=domain_id,
        theme_id=theme_id,
        trigger_date=trigger_date,
        universe_snapshot_id=universe_snapshot_id,
        stock_limit=stock_limit,
    )
    if not selection.get('ok'):
        return selection
    selected = dict(selection.get('data') or {})
    point = dict(selected.get('point') or {})
    # The UI sends the exact point selected for the chosen seed type. The
    # strict selection above already proves this date has all required layers;
    # do not offset it again, or confirmation/lagged dates would be shifted.
    event_date = str(trigger_date)[:10]
    primary_date = event_date

    scope_id = str(selected.get('universe_snapshot_id') or universe_snapshot_id).strip()
    identity = f'{domain_id}|{theme_id}|{event_date}|{scope_id}|{mode}|{HISTORICAL_SEED_VERSION}'
    digest = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:24]
    research_event_id = f're_seed_{digest}'
    existing = get_research_event(research_event_id)
    if existing.get('ok'):
        data = dict(existing.get('data') or {})
        data.update({
            'seed_type': mode,
            'trigger_date': event_date,
            'created': False,
            'already_exists': True,
        })
        return {'ok': True, 'data': data, 'error': None}

    selected_signals = list(point.get('selected_signals') or [])
    if not selected_signals:
        return {'ok': False, 'data': None, 'error': 'Historical seed point has no trade signals'}
    weight = round(1 / len(selected_signals), 8)
    basket: list[dict[str, Any]] = []
    for index, signal in enumerate(selected_signals):
        basket.append({
            'stock_code': normalize_stock_code(str(signal.get('stock_code') or '')),
            'stock_name': signal.get('stock_name'),
            'weight': round(1.0 - weight * index, 8) if index == len(selected_signals) - 1 else weight,
            'entry_trade_date': event_date,
            'entry_price': None,
            'selection_reason': {
                'method': 'historical_seed_signal_rank',
                'historical_reconstructed': True,
                'seed_type': mode,
                'trigger_date': event_date,
                'source_snapshot_date': point.get('trade_date'),
                'universe_snapshot_id': scope_id,
                'theme_id': theme_id,
                'theme_name': point.get('theme_name') or theme_id,
                'action_label': signal.get('action_label'),
                'signal_score': signal.get('total_score'),
                'signal_snapshot_id': signal.get('snapshot_id'),
            },
        })
    event = {
        'research_event_id': research_event_id,
        'event_time': f'{event_date}T09:30:00+08:00',
        'event_type': 'historical_signal_confirmed',
        'domain_id': str(domain_id).strip(),
        'theme_id': str(theme_id).strip(),
        'chain_node_id': point.get('chain_node_id') or theme_id,
        'universe_snapshot_id': scope_id,
        'scope_status': 'resolved',
        'source_score_record_key': f'historical_seed:{domain_id}:{theme_id}:{event_date}:{scope_id}:{mode}',
        'user_note': user_note,
        'status': 'active',
        'metadata': {
            'theme_name': point.get('theme_name') or theme_id,
            'sample_mode': 'historical_seed',
            'event_origin': 'historical_reconstructed',
            'historical_reconstructed': True,
            'historical_seed_version': HISTORICAL_SEED_VERSION,
            'historical_seed_type': mode,
            'historical_preview_id': f'historical_seed:{domain_id}:{theme_id}:{event_date}:{scope_id}:{mode}',
            'historical_trigger_date': event_date,
            'historical_first_valid_date': primary_date,
            'knowledge_cutoff': event_date,
            'source_mode': 'historical_materialized_snapshots',
            'source_snapshot_ids': point.get('source_snapshot_ids') or {},
            'theme_score': point.get('theme_score'),
            'theme_rating': point.get('theme_rating'),
            'stage_label': point.get('stage_label'),
            'stage_score': point.get('stage_score'),
            'chain_node_id': point.get('chain_node_id'),
            'chain_node_name': point.get('chain_node_name'),
            'chain_score': point.get('chain_score'),
            'signal_count': point.get('signal_count'),
            'settlement_readiness': point.get('settlement') or {},
            'future_data_used': False,
            'returns_deferred': True,
        },
        'created_at': _now(),
    }
    _persist_event(event, basket)
    return {
        'ok': True,
        'data': {
            'event': event,
            'basket': basket,
            'returns': [],
            'seed_type': mode,
            'trigger_date': event_date,
            'created': True,
            'already_exists': False,
            'future_data_used': False,
        },
        'error': None,
    }


def settle_deferred_research_event(
    research_event_id: str,
    *,
    horizons: list[int] | None = None,
    daily_reader: DailyReader = get_stock_daily,
    benchmark_reader: DailyReader | None = None,
    pricing_mode: str = 'hfq',
) -> dict[str, Any]:
    """Explicitly settle the standard forward returns for a research event."""
    requested_horizons = sorted({int(item) for item in (horizons or STANDARD_RESEARCH_SETTLEMENT_HORIZONS) if int(item) > 0})
    if requested_horizons != STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
        return {'ok': False, 'data': None, 'error': 'Research settlement only supports T+5, T+10 and T+20'}

    detail = get_research_event(research_event_id)
    if not detail.get('ok'):
        return detail
    data = detail.get('data') or {}
    event = data.get('event') or {}
    metadata = dict(event.get('metadata') or {})
    allowed_event_types = {'theme_push', 'historical_signal_confirmed', 'quick_hypothesis'}
    if event.get('event_type') not in allowed_event_types:
        return {'ok': False, 'data': None, 'error': 'Only theme push, quick hypothesis, or confirmed historical research events can use this settlement flow'}
    if event.get('event_type') == 'historical_signal_confirmed' and metadata.get('historical_preview_id') is None:
        return {'ok': False, 'data': None, 'error': 'Historical research event is missing its confirmation identity'}

    existing_returns = list(data.get('returns') or [])
    existing_by_horizon = {int(row.get('horizon_days') or 0): row for row in existing_returns}
    if metadata.get('settlement_status') == 'settled' and all(
        existing_by_horizon.get(horizon, {}).get('status') == 'settled'
        and existing_by_horizon.get(horizon, {}).get('benchmark_return_pct') is not None
        for horizon in requested_horizons
    ):
        return {
            'ok': True,
            'data': {
                'event': event,
                'basket': data.get('basket') or [],
                'returns': existing_returns,
                'settled': True,
                'already_settled': True,
                'horizons': requested_horizons,
            },
            'error': None,
        }

    basket = list(data.get('basket') or [])
    if not basket:
        return {'ok': False, 'data': None, 'error': 'Research event has no basket'}
    returns = calculate_basket_returns(
        basket,
        horizons=requested_horizons,
        daily_reader=daily_reader,
        benchmark_symbol=metadata.get('benchmark_symbol') or DEFAULT_BENCHMARK_SYMBOL,
        benchmark_name=metadata.get('benchmark_name') or DEFAULT_BENCHMARK_NAME,
        benchmark_reader=benchmark_reader,
        pricing_mode=pricing_mode,
    )
    returns = _attach_scope_to_returns(returns, event.get('universe_snapshot_id'))
    _persist_basket_updates(research_event_id, basket)
    _persist_returns(research_event_id, returns, event.get('universe_snapshot_id'))
    settlement_status = 'settled' if returns and all(row.get('status') == 'settled' for row in returns) else 'partial'
    metadata.update({
        'settlement_status': settlement_status,
        'settlement_horizons': requested_horizons,
        'settled_at': _now(),
    })
    if event.get('event_type') == 'historical_signal_confirmed' or metadata.get('returns_deferred') is True:
        metadata['returns_deferred'] = False
    _persist_event_metadata(research_event_id, metadata)
    event['metadata'] = metadata
    return {
        'ok': True,
        'data': {
            'event': event,
            'basket': basket,
            'returns': returns,
            'settled': settlement_status == 'settled',
            'already_settled': False,
            'horizons': requested_horizons,
        },
        'error': None,
    }


def get_research_event(research_event_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        event_row = conn.execute('SELECT * FROM research_event_v2 WHERE research_event_id=?', (research_event_id,)).fetchone()
        if event_row is None:
            return {'ok': False, 'data': None, 'error': f'Research event not found: {research_event_id}'}
        basket_rows = conn.execute('SELECT * FROM research_basket_v2 WHERE research_event_id=? ORDER BY weight DESC, stock_code', (research_event_id,)).fetchall()
        return_rows = conn.execute('SELECT * FROM research_basket_return_v2 WHERE research_event_id=? ORDER BY horizon_days, calc_date', (research_event_id,)).fetchall()
    finally:
        conn.close()
    event = dict(event_row)
    event['metadata'] = _loads(event.pop('metadata_json', '{}'), {})
    event['universe_scope'] = resolve_domain_universe_scope(event.get('universe_snapshot_id'))
    basket = []
    for row in basket_rows:
        item = dict(row)
        item['selection_reason'] = _loads(item.pop('selection_reason_json', '{}'), {})
        basket.append(item)
    returns = []
    for row in return_rows:
        item = dict(row)
        item['detail'] = _loads(item.pop('detail_json', '{}'), {})
        returns.append(item)
    returns = _latest_returns_by_horizon(returns)
    return {'ok': True, 'data': {'event': event, 'basket': basket, 'returns': returns}, 'error': None}


def _latest_returns_by_horizon(returns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one auditable current row per standard horizon for read models.

    Re-settlement on a later date intentionally preserves the prior row in the
    fact table, but every user-facing read must use the newest calculation for
    each horizon. Otherwise an older ongoing row can hide a later settled row.
    """
    latest: dict[int, dict[str, Any]] = {}
    for row in returns:
        try:
            horizon = int(row.get('horizon_days') or 0)
        except (TypeError, ValueError):
            continue
        if horizon <= 0:
            continue
        current = latest.get(horizon)
        row_key = (str(row.get('calc_date') or ''), str(row.get('created_at') or ''))
        current_key = (str((current or {}).get('calc_date') or ''), str((current or {}).get('created_at') or ''))
        if current is None or row_key >= current_key:
            latest[horizon] = row
    return [latest[horizon] for horizon in sorted(latest)]


def build_research_similar_cases(
    research_event_id: str,
    *,
    limit: int = 5,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Return deterministic, read-only historical cases comparable to one event.

    The score is intentionally structural: domain, theme, chain node, event
    type, recognition mode and basket overlap. No LLM or current market data
    is consulted, and the saved settlement rows are only summarized.
    """
    clean_limit = max(1, min(int(limit or 5), 20))
    clean_as_of_date = _optional_date10(as_of_date)
    init_db()
    conn = get_conn()
    try:
        target_row = conn.execute(
            'SELECT * FROM research_event_v2 WHERE research_event_id=?',
            (research_event_id,),
        ).fetchone()
        if target_row is None:
            return {'ok': False, 'data': None, 'error': f'Research event not found: {research_event_id}'}
        candidate_where = ["research_event_id<>?"]
        candidate_params: list[Any] = [research_event_id]
        if clean_as_of_date:
            candidate_where.append("SUBSTR(event_time, 1, 10)<=?")
            candidate_params.append(clean_as_of_date)
        candidate_params.append(2000)
        candidate_rows = conn.execute(
            f"""
            SELECT * FROM research_event_v2
            WHERE {' AND '.join(candidate_where)}
            ORDER BY event_time DESC, research_event_id DESC
            LIMIT ?
            """,
            tuple(candidate_params),
        ).fetchall()
        target_basket_rows = conn.execute(
            'SELECT stock_code FROM research_basket_v2 WHERE research_event_id=?',
            (research_event_id,),
        ).fetchall()
        candidate_ids = [str(row['research_event_id']) for row in candidate_rows]
        candidate_basket_rows = []
        candidate_return_rows = []
        if candidate_ids:
            placeholders = ','.join('?' for _ in candidate_ids)
            candidate_basket_rows = conn.execute(
                f'SELECT research_event_id, stock_code FROM research_basket_v2 WHERE research_event_id IN ({placeholders})',
                candidate_ids,
            ).fetchall()
            return_where = [f"research_event_id IN ({placeholders})"]
            return_params: list[Any] = list(candidate_ids)
            if clean_as_of_date:
                return_where.append("calc_date IS NOT NULL")
                return_where.append("SUBSTR(calc_date, 1, 10)<=?")
                return_params.append(clean_as_of_date)
            candidate_return_rows = conn.execute(
                f"SELECT * FROM research_basket_return_v2 WHERE {' AND '.join(return_where)} ORDER BY calc_date, created_at",
                tuple(return_params),
            ).fetchall()
    finally:
        conn.close()

    target = dict(target_row)
    target_metadata = _loads(target.pop('metadata_json', '{}'), {})
    target_codes = {
        str(row['stock_code'] or '').strip()
        for row in target_basket_rows
        if str(row['stock_code'] or '').strip()
    }
    candidate_baskets: dict[str, set[str]] = {}
    for row in candidate_basket_rows:
        event_id = str(row['research_event_id'])
        stock_code = str(row['stock_code'] or '').strip()
        if stock_code:
            candidate_baskets.setdefault(event_id, set()).add(stock_code)
    candidate_returns: dict[str, list[dict[str, Any]]] = {}
    for row in candidate_return_rows:
        event_id = str(row['research_event_id'])
        candidate_returns.setdefault(event_id, []).append(dict(row))

    target_domain = str(target.get('domain_id') or '').strip()
    target_theme = str(target.get('theme_id') or '').strip()
    target_chain = str(target.get('chain_node_id') or '').strip()
    target_event_type = str(target.get('event_type') or '').strip()
    target_mode = str(target_metadata.get('historical_recognition_mode') or '').strip()
    cases: list[dict[str, Any]] = []
    for row in candidate_rows:
        candidate = dict(row)
        candidate_metadata = _loads(candidate.pop('metadata_json', '{}'), {})
        candidate_id = str(candidate.get('research_event_id') or '')
        candidate_domain = str(candidate.get('domain_id') or '').strip()
        candidate_theme = str(candidate.get('theme_id') or '').strip()
        candidate_chain = str(candidate.get('chain_node_id') or '').strip()
        candidate_event_type = str(candidate.get('event_type') or '').strip()
        candidate_mode = str(candidate_metadata.get('historical_recognition_mode') or '').strip()
        reasons: list[dict[str, Any]] = []
        score = 0.0

        if target_domain and target_domain == candidate_domain:
            score += 30.0
            reasons.append({'code': 'same_domain', 'label': '同领域', 'points': 30.0})
        if target_theme and target_theme == candidate_theme:
            score += 35.0
            reasons.append({'code': 'same_theme', 'label': '同题材', 'points': 35.0})
        if target_chain and target_chain == candidate_chain:
            score += 20.0
            reasons.append({'code': 'same_chain_node', 'label': '同产业链节点', 'points': 20.0})
        if target_event_type and target_event_type == candidate_event_type:
            score += 5.0
            reasons.append({'code': 'same_event_type', 'label': '同事件类型', 'points': 5.0})
        if target_mode and target_mode == candidate_mode:
            score += 5.0
            reasons.append({'code': 'same_recognition_mode', 'label': '同识别模式', 'points': 5.0})

        candidate_codes = candidate_baskets.get(candidate_id, set())
        union = target_codes | candidate_codes
        overlap = target_codes & candidate_codes
        if overlap and union:
            overlap_ratio = len(overlap) / len(union)
            overlap_points = round(overlap_ratio * 10.0, 2)
            score += overlap_points
            reasons.append({
                'code': 'basket_overlap',
                'label': '篮子有重合',
                'points': overlap_points,
                'overlap_count': len(overlap),
                'overlap_ratio': round(overlap_ratio, 4),
            })

        if score < 30.0:
            continue
        latest_returns = _latest_returns_by_horizon(candidate_returns.get(candidate_id, []))
        returns_by_horizon = {int(item.get('horizon_days') or 0): item for item in latest_returns}
        horizon_summary: dict[str, dict[str, Any]] = {}
        for horizon in STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
            item = returns_by_horizon.get(horizon)
            horizon_summary[str(horizon)] = {
                'status': str((item or {}).get('status') or 'missing'),
                'recorded': item is not None,
                'calc_date': (item or {}).get('calc_date'),
                'basket_return_pct': (item or {}).get('basket_return_pct'),
                'benchmark_return_pct': (item or {}).get('benchmark_return_pct'),
                'excess_return_pct': (item or {}).get('excess_return_pct'),
                'max_drawdown_pct': (item or {}).get('max_drawdown_pct'),
            }
        cases.append({
            'research_event_id': candidate_id,
            'event_date': _date10(candidate.get('event_time')),
            'event_type': candidate_event_type,
            'domain_id': candidate_domain,
            'theme_id': candidate_theme,
            'theme_name': candidate_metadata.get('theme_name') or candidate_theme,
            'chain_node_id': candidate_chain or None,
            'recognition_mode': candidate_mode or 'unclassified',
            'status': candidate.get('status'),
            'similarity_score': round(score, 2),
            'match_reasons': reasons,
            'basket_overlap_count': len(overlap),
            'horizon_summary': horizon_summary,
        })

    cases.sort(key=lambda item: (str(item.get('event_date') or ''), str(item['research_event_id'])), reverse=True)
    cases.sort(key=lambda item: float(item['similarity_score']), reverse=True)
    return {
        'ok': True,
        'data': {
            'version': RESEARCH_SIMILAR_CASES_VERSION,
            'target': {
                'research_event_id': research_event_id,
                'event_date': _date10(target.get('event_time')),
                'event_type': target_event_type,
                'domain_id': target_domain,
                'theme_id': target_theme,
                'theme_name': target_metadata.get('theme_name') or target_theme,
                'chain_node_id': target_chain or None,
                'recognition_mode': target_mode or 'unclassified',
            },
            'cases': cases[:clean_limit],
            'minimum_similarity_score': 30.0,
            'comparison_policy': {
                'same_domain_points': 30.0,
                'same_theme_points': 35.0,
                'same_chain_node_points': 20.0,
                'same_event_type_points': 5.0,
                'same_recognition_mode_points': 5.0,
                'basket_overlap_points': 'Jaccard overlap ratio × 10，最高 10 分',
                'settlement_source': 'research_basket_return_v2 latest row per horizon',
                'unsettled_excluded_from_conclusion': True,
                'as_of_date': clean_as_of_date,
                'candidate_events_capped_at_as_of_date': bool(clean_as_of_date),
                'settlements_capped_at_as_of_date': bool(clean_as_of_date),
            },
        },
        'error': None,
    }


def build_research_observation_points(
    research_event_id: str,
    *,
    limit: int = 5,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """Turn comparable-case outcomes into explicit, read-only observations."""
    clean_as_of_date = _optional_date10(as_of_date)
    similar_result = build_research_similar_cases(
        research_event_id,
        limit=limit,
        as_of_date=clean_as_of_date,
    )
    if not similar_result.get('ok'):
        return similar_result
    similar_data = similar_result.get('data') or {}
    cases = list(similar_data.get('cases') or [])
    points: list[dict[str, Any]] = []
    for horizon in STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
        eligible: list[dict[str, Any]] = []
        for case in cases:
            cell = (case.get('horizon_summary') or {}).get(str(horizon)) or {}
            excess = _to_float(cell.get('excess_return_pct'))
            if cell.get('status') == 'settled' and excess is not None:
                eligible.append({'case': case, 'excess_return_pct': excess})
        sample_count = len(eligible)
        source_event_ids = [str(item['case'].get('research_event_id')) for item in eligible]
        average_excess = round(
            sum(item['excess_return_pct'] for item in eligible) / sample_count,
            4,
        ) if sample_count else None
        win_rate = round(
            sum(1 for item in eligible if item['excess_return_pct'] > 0) / sample_count * 100,
            2,
        ) if sample_count else None
        if sample_count < MIN_SIMILAR_SETTLED_CASES_FOR_OBSERVATION:
            status = 'insufficient'
            label = '样本不足'
            reason = f'T+{horizon} 只有 {sample_count} 条相似案例已结算，至少需要 {MIN_SIMILAR_SETTLED_CASES_FOR_OBSERVATION} 条。'
        elif average_excess is not None and average_excess >= 3.0 and (win_rate or 0) >= 50.0:
            status = 'positive'
            label = '相似案例偏强'
            reason = f'T+{horizon} 相似案例平均超额 {average_excess:.2f}%，胜率 {win_rate:.1f}%，达到偏强规则。'
        elif average_excess is not None and average_excess <= -3.0 and (win_rate or 0) < 50.0:
            status = 'negative'
            label = '相似案例偏弱'
            reason = f'T+{horizon} 相似案例平均超额 {average_excess:.2f}%，胜率 {win_rate:.1f}%，达到偏弱规则。'
        else:
            status = 'neutral'
            label = '无明确方向'
            reason = f'T+{horizon} 已有 {sample_count} 条相似案例，但平均超额或胜率未达到方向性规则。'
        points.append({
            'point_id': f'similar_case_outcome_t{horizon}',
            'horizon_days': horizon,
            'status': status,
            'quality_status': 'passed' if sample_count >= MIN_SIMILAR_SETTLED_CASES_FOR_OBSERVATION else 'insufficient',
            'label': label,
            'reason': reason,
            'observed': {
                'settled_case_count': sample_count,
                'average_excess_return_pct': average_excess,
                'win_rate_pct': win_rate,
                'source_event_ids': source_event_ids,
            },
            'rule': {
                'minimum_settled_cases': MIN_SIMILAR_SETTLED_CASES_FOR_OBSERVATION,
                'positive_average_excess_return_pct': 3.0,
                'positive_win_rate_pct': 50.0,
                'negative_average_excess_return_pct': -3.0,
                'negative_win_rate_below_pct': 50.0,
            },
        })
    available_count = sum(1 for point in points if point['quality_status'] == 'passed')
    overall_status = 'passed' if available_count == len(points) else 'partial' if available_count else 'insufficient'
    return {
        'ok': True,
        'data': {
            'version': RESEARCH_OBSERVATION_POINTS_VERSION,
            'read_only': True,
            'research_event_id': research_event_id,
            'as_of_date': clean_as_of_date,
            'similar_case_count': len(cases),
            'available_horizon_count': available_count,
            'status': overall_status,
            'points': points,
            'source_event_ids': sorted({event_id for point in points for event_id in point['observed']['source_event_ids']}),
            'policy': {
                'settlement_source': 'research_basket_return_v2 latest row per horizon',
                'unsettled_excluded': True,
                'future_data_used': False,
                'as_of_date': clean_as_of_date,
                'settlement_cutoff': clean_as_of_date,
                'disclaimer': '观察点只用于研究排序和后续核验，不是买卖指令。',
            },
        },
        'error': None,
    }


def _return_by_horizon(returns: list[dict[str, Any]], horizon: int) -> dict[str, Any] | None:
    return next((row for row in returns if int(row.get('horizon_days') or 0) == horizon), None)


def _review_tag(returns: list[dict[str, Any]]) -> dict[str, Any]:
    r1 = _return_by_horizon(returns, 1)
    r5 = _return_by_horizon(returns, 5)
    r20 = _return_by_horizon(returns, 20)
    e1 = _to_float((r1 or {}).get('excess_return_pct'))
    e5 = _to_float((r5 or {}).get('excess_return_pct'))
    e20 = _to_float((r20 or {}).get('excess_return_pct'))
    settled = [row for row in [r1, r5, r20] if row and row.get('status') == 'settled']
    if len(settled) < 2:
        return {'code': 'insufficient_data', 'label': '数据不足', 'reason': '关键周期尚未结算'}
    if e5 is not None and e20 is not None and e5 > 3 and e20 > 5:
        return {'code': 'trend_continuation', 'label': '趋势延续', 'reason': 'T+5 与 T+20 均显著跑赢基准'}
    if e1 is not None and e5 is not None and e1 > 3 and e5 > 3 and (e20 is None or e20 <= e5 - 5):
        return {'code': 'short_burst', 'label': '短线强发酵', 'reason': 'T+1/T+5 表现强，后续边际转弱'}
    if e1 is not None and e20 is not None and e1 > 3 and e20 < 0:
        return {'code': 'spike_fade', 'label': '冲高回落', 'reason': '短线跑赢但中期转弱'}
    values = [value for value in [e1, e5, e20] if value is not None]
    if len(values) >= 2 and all(value < 0 for value in values):
        return {'code': 'theme_failed', 'label': '题材失效', 'reason': '多个周期跑输基准'}
    return {'code': 'neutral', 'label': '待观察', 'reason': '各周期信号尚未形成明确模式'}


_TRACKING_STATUS_LABELS = {
    'settled': '已结算',
    'ongoing': '进行中',
    'insufficient_data': '数据不足',
    'missing': '未生成',
}


def build_research_tracking_summary(
    returns: list[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive the user-facing research lifecycle from persisted returns only."""
    metadata = metadata or {}
    horizon_status: dict[str, dict[str, Any]] = {}
    settled_horizons: list[int] = []
    pending_horizons: list[int] = []
    insufficient_horizons: list[int] = []
    for horizon in STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
        row = _return_by_horizon(returns, horizon)
        raw_status = str((row or {}).get('status') or 'missing')
        if raw_status not in _TRACKING_STATUS_LABELS:
            raw_status = 'missing'
        if raw_status == 'settled':
            settled_horizons.append(horizon)
        elif raw_status == 'insufficient_data':
            insufficient_horizons.append(horizon)
        else:
            pending_horizons.append(horizon)
        horizon_status[str(horizon)] = {
            'status': raw_status,
            'label': _TRACKING_STATUS_LABELS[raw_status],
            'recorded': row is not None,
        }

    if len(settled_horizons) == len(STANDARD_RESEARCH_SETTLEMENT_HORIZONS):
        status = 'completed'
        label = '已完成'
        reason = 'T+5、T+10、T+20 均已结算。'
    elif settled_horizons:
        status = 'partial'
        label = '部分完成'
        reason = f"已结算 {len(settled_horizons)}/{len(STANDARD_RESEARCH_SETTLEMENT_HORIZONS)} 个标准周期。"
    elif any(item['status'] == 'ongoing' for item in horizon_status.values()):
        status = 'awaiting_settlement'
        label = '等待结算'
        reason = '标准周期已有记录，但后续交易日尚未完整到位。'
    elif insufficient_horizons:
        status = 'insufficient_data'
        label = '数据不足'
        reason = '标准周期存在记录，但行情覆盖不足，不能形成完整结算。'
    elif returns:
        status = 'awaiting_settlement'
        label = '等待结算'
        reason = '已有收益记录，但标准周期尚未形成完整结算状态。'
    else:
        status = 'created'
        label = '已创建研究'
        reason = '研究事件已建立，尚未产生标准周期收益记录。'

    return {
        'status': status,
        'label': label,
        'reason': reason,
        'horizon_status': horizon_status,
        'settled_horizons': settled_horizons,
        'pending_horizons': pending_horizons,
        'insufficient_horizons': insufficient_horizons,
        'standard_horizons': list(STANDARD_RESEARCH_SETTLEMENT_HORIZONS),
        'returns_deferred': metadata.get('returns_deferred') is True,
    }


def _event_review_summary(
    returns: list[dict[str, Any]],
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_horizon = {}
    max_drawdown = None
    top_contributor = None
    for row in returns:
        horizon = str(row.get('horizon_days'))
        detail = row.get('detail') or {}
        attribution = detail.get('attribution') or {}
        contributors = attribution.get('top_contributors') or []
        if contributors and (top_contributor is None or float(contributors[0].get('contribution_pct') or 0) > float(top_contributor.get('contribution_pct') or 0)):
            top_contributor = contributors[0]
        dd = _to_float(row.get('max_drawdown_pct'))
        if dd is not None:
            max_drawdown = dd if max_drawdown is None else min(max_drawdown, dd)
        by_horizon[horizon] = {
            'status': row.get('status'),
            'basket_return_pct': row.get('basket_return_pct'),
            'benchmark_return_pct': row.get('benchmark_return_pct'),
            'excess_return_pct': row.get('excess_return_pct'),
            'max_drawdown_pct': row.get('max_drawdown_pct'),
            'review': detail.get('review'),
        }
    return {
        'by_horizon': by_horizon,
        'tag': _review_tag(returns),
        'top_contributor': top_contributor,
        'max_drawdown_pct': max_drawdown,
        'tracking': build_research_tracking_summary(returns, metadata),
    }


RESEARCH_EVENT_EXPLANATION_VERSION = 'research_event_explanation_v1'
RESEARCH_REVIEW_SUMMARY_VERSION = 'research_review_summary_v1'
RESEARCH_DECISION_CHAIN_VERSION = 'research_decision_chain_explanation_v1'

_DECISION_CHAIN_RULES = {
    'industrial_logic': {
        'label': '产业逻辑分',
        'version': 'theme_industrial_logic_v1',
        'formula': '供需缺口、扩产周期、替代空间、供应集中度、供应安全、供应商清晰度和映射基础的结构化评分。',
        'methodology': '回答为什么值得研究，强调产业链事实与供给约束，不代表短期市场已经确认。',
    },
    'market_confirmation': {
        'label': '市场验证分',
        'version': 'theme_market_confirmation_v2',
        'formula': '关联个股评分分布×30% + 上涨广度×25% + 资金流确认×20% + 结构化催化×15% + 事实覆盖质量×10%。',
        'methodology': '回答市场是否正在确认，强调个股表现、上涨广度、资金、催化和事实覆盖。',
    },
    'theme_stage': {
        'label': '题材阶段',
        'version': 'theme_stage_rule_v2',
        'formula': '当前题材分×60% + 5日动量分×25% + 近7日催化净值分×15%。',
        'methodology': '用当前评分、短期动量和催化变化识别观察、启动、主线、高潮、分歧或退潮。',
    },
    'action_signal': {
        'label': '动作信号',
        'version': 'trade_signal_rule_v2',
        'formula': '市场环境×20% + 题材时点×20% + 流动性×15% + 拥挤度×15% + 风险收益×15% + 数据置信度×15%。',
        'methodology': '将多项已保存事实归一到动作标签，只用于研究分层，不构成买卖指令。',
    },
}


def _explanation_quality_status(event: dict[str, Any], metadata: dict[str, Any], returns: list[dict[str, Any]]) -> str:
    if any(str(row.get('status') or '') == 'insufficient_data' for row in returns):
        return 'insufficient_data'
    if metadata.get('returns_deferred') is True:
        return 'insufficient_data'
    evidence = metadata.get('evidence') if isinstance(metadata.get('evidence'), dict) else {}
    evidence_statuses = {
        str(value).strip().lower()
        for value in (evidence.get('quality_statuses') or [])
        if str(value).strip()
    }
    if event.get('scope_status') not in {'resolved', QDC_NATIVE_SCOPE_STATUS} or evidence_statuses.intersection({'partial', 'blocked', 'degraded', 'unverified'}):
        return 'partial'
    return 'passed'


def _timeline_metric(
    timeline: list[dict[str, Any]],
    field: str,
    *,
    label: str,
    source_ids: list[str],
) -> dict[str, Any]:
    values = [item.get(field) for item in timeline if item.get(field) not in (None, '')]
    latest = values[-1] if values else None
    first_date = timeline[0].get('trade_date') if timeline else None
    latest_date = timeline[-1].get('trade_date') if timeline else None
    if latest is None:
        return {
            'key': field,
            'label': label,
            'value': None,
            'status': 'unavailable',
            'detail': '历史评分时间线中没有可用值。',
            'source_ids': source_ids,
        }
    detail = f'{first_date} → {latest_date}' if first_date and latest_date else '来自历史评分时间线'
    numeric = [_to_float(value) for value in values]
    numeric = [value for value in numeric if value is not None]
    if numeric:
        detail += f'；区间 {min(numeric):.2f} - {max(numeric):.2f}'
    return {
        'key': field,
        'label': label,
        'value': latest,
        'status': 'available',
        'detail': detail,
        'source_ids': source_ids,
    }


def _settlement_status(returns: list[dict[str, Any]], metadata: dict[str, Any]) -> str:
    explicit = str(metadata.get('settlement_status') or '').strip()
    if explicit:
        return explicit
    if not returns:
        return 'pending'
    statuses = {str(row.get('status') or '') for row in returns}
    if statuses == {'settled'}:
        return 'settled'
    return 'partial'


def _decision_source(
    table: str,
    record_id: Any,
    snapshot_date: Any,
    version: Any,
    **extra: Any,
) -> dict[str, Any]:
    source = {
        'table': table,
        'record_id': str(record_id or '').strip() or None,
        'snapshot_date': _date10(str(snapshot_date or '')) if snapshot_date else None,
        'version': str(version or '').strip() or None,
    }
    source.update({key: value for key, value in extra.items() if value not in (None, '')})
    return source


def _decision_fact(
    key: str,
    *,
    value: Any = None,
    score: float | None = None,
    status: str = 'unavailable',
    detail: str = '',
    source: dict[str, Any] | None = None,
    rule: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        'key': key,
        'label': (_DECISION_CHAIN_RULES.get(key) or {}).get('label') or key,
        'value': value,
        'score': score,
        'status': status,
        'detail': detail,
        'source': source,
        'rule': rule or dict(_DECISION_CHAIN_RULES.get(key) or {}),
    }


def _load_event_decision_facts(
    event: dict[str, Any],
    basket: list[dict[str, Any]],
    event_date: str,
) -> dict[str, dict[str, Any]]:
    """Read exact-date decision facts without consulting current theme state."""
    domain_id = str(event.get('domain_id') or '').strip()
    theme_id = str(event.get('theme_id') or '').strip()
    scope_id = str(event.get('universe_snapshot_id') or '').strip()
    if event.get('scope_status') not in {'resolved', QDC_NATIVE_SCOPE_STATUS} or not domain_id or not theme_id or not scope_id:
        return {}

    init_db()
    conn = get_conn()
    try:
        score_row = conn.execute(
            """
            SELECT snapshot_id, score_version, snapshot_date, score_json
            FROM theme_score_snapshot_v2
            WHERE domain_id=? AND theme_id=? AND snapshot_date=? AND universe_snapshot_id=?
            ORDER BY updated_at DESC LIMIT 1
            """,
            (domain_id, theme_id, event_date, scope_id),
        ).fetchone()
        stage_row = conn.execute(
            """
            SELECT stage_snapshot_id, stage_version, snapshot_date, stage_label, stage_score,
                   source_quality_json, features_json
            FROM theme_stage_snapshot_v2
            WHERE domain_id=? AND theme_id=? AND snapshot_date=? AND universe_snapshot_id=?
            ORDER BY updated_at DESC LIMIT 1
            """,
            (domain_id, theme_id, event_date, scope_id),
        ).fetchone()
        basket_codes = list(dict.fromkeys(
            str(item.get('stock_code') or '').strip()
            for item in basket
            if str(item.get('stock_code') or '').strip()
        ))
        signal_params: list[Any] = [domain_id, theme_id, event_date, scope_id]
        signal_code_sql = ''
        if basket_codes:
            signal_code_sql = f" AND stock_code IN ({','.join('?' for _ in basket_codes)})"
            signal_params.extend(basket_codes)
        signal_rows = conn.execute(
            f"""
            SELECT snapshot_id, stock_code, score_version, snapshot_date, total_score,
                   action_label, score_json
            FROM trade_signal_snapshot_v2
            WHERE domain_id=? AND theme_id=? AND snapshot_date=? AND universe_snapshot_id=?
              {signal_code_sql}
            ORDER BY total_score DESC, updated_at DESC
            """,
            signal_params,
        ).fetchall()
    finally:
        conn.close()

    facts: dict[str, dict[str, Any]] = {}
    score_payload = _loads(score_row['score_json'], {}) if score_row else {}
    score_payload = score_payload if isinstance(score_payload, dict) else {}
    components = score_payload.get('components') if isinstance(score_payload.get('components'), dict) else {}
    factor_rows = {
        str(item.get('factor_id') or '').strip(): item
        for item in (score_payload.get('factors') or [])
        if isinstance(item, dict) and str(item.get('factor_id') or '').strip()
    }
    source_quality = score_payload.get('source_quality') if isinstance(score_payload.get('source_quality'), dict) else {}
    component_quality = source_quality.get('component_quality') if isinstance(source_quality.get('component_quality'), dict) else {}
    for key in ('industrial_logic', 'market_confirmation'):
        component = components.get(key) if isinstance(components.get(key), dict) else {}
        factor = factor_rows.get(key) or {}
        score = _to_float(component.get('total_score'))
        if score is None:
            score = _to_float(factor.get('score'))
        if score is None:
            score = _to_float(factor.get('normalized_score'))
        if score is None:
            raw_value = factor.get('raw_value') if isinstance(factor.get('raw_value'), dict) else {}
            score = _to_float(raw_value.get('total_score'))
        source = _decision_source(
            'theme_score_snapshot_v2',
            score_row['snapshot_id'] if score_row else None,
            score_row['snapshot_date'] if score_row else event_date,
            component.get('score_version') or (factor.get('source_refs') or [None])[0] or score_payload.get('score_version') if score_row else None,
            quality_status=component.get('quality_status') or component_quality.get(key) or source_quality.get('quality_status'),
        ) if score_row else None
        if score is None:
            detail = '未保存该题材评分组件。' if score_row else '事件日没有同作用域题材评分快照。'
            facts[key] = _decision_fact(key, status='unavailable', detail=detail, source=source)
            continue
        rule = dict(_DECISION_CHAIN_RULES[key])
        rule.update({
            'formula': component.get('formula') or rule['formula'],
            'methodology': component.get('methodology') or rule['methodology'],
            'weights': component.get('weights') or {},
            'factors': component.get('factors') or [],
        })
        detail = str(component.get('analysis') or factor.get('rule') or f'事件日组件评分 {score:.2f}。')
        factor_evidence = factor.get('evidence') if isinstance(factor.get('evidence'), list) else []
        first_evidence = factor_evidence[0] if factor_evidence and isinstance(factor_evidence[0], dict) else {}
        evidence_detail = first_evidence.get('detail') if isinstance(first_evidence.get('detail'), dict) else {}
        missing_items = component.get('missing_items') or evidence_detail.get('missing_items') or []
        if missing_items:
            detail += f" 缺失：{'、'.join(str(item) for item in missing_items)}。"
        facts[key] = _decision_fact(
            key,
            value=score,
            score=score,
            status='available',
            detail=detail,
            source=source,
            rule=rule,
        )

    if stage_row:
        stage_score = _to_float(stage_row['stage_score'])
        stage_quality_payload = _loads(stage_row['source_quality_json'], {})
        stage_quality_payload = stage_quality_payload if isinstance(stage_quality_payload, dict) else {}
        stage_quality = str(stage_quality_payload.get('quality_status') or '').strip()
        facts['theme_stage'] = _decision_fact(
            'theme_stage',
            value=stage_row['stage_label'],
            score=stage_score,
            status='available' if stage_score is not None and stage_row['stage_label'] else 'unavailable',
            detail=f"阶段分 {stage_score:.2f}。" if stage_score is not None else '事件日阶段快照没有可用阶段分。',
            source=_decision_source(
                'theme_stage_snapshot_v2',
                stage_row['stage_snapshot_id'],
                stage_row['snapshot_date'],
                stage_row['stage_version'],
                quality_status=stage_quality or None,
            ),
        )

    if signal_rows:
        signal_row = signal_rows[0]
        action_score = _to_float(signal_row['total_score'])
        action_payload = _loads(signal_row['score_json'], {})
        action_payload = action_payload if isinstance(action_payload, dict) else {}
        rule = dict(_DECISION_CHAIN_RULES['action_signal'])
        rule.update({
            'formula': action_payload.get('formula') or rule['formula'],
            'methodology': action_payload.get('methodology') or rule['methodology'],
            'weights': action_payload.get('weights') or {},
            'factors': action_payload.get('factors') or [],
        })
        facts['action_signal'] = _decision_fact(
            'action_signal',
            value=signal_row['action_label'],
            score=action_score,
            status='available' if signal_row['action_label'] and action_score is not None else 'unavailable',
            detail=f"动作评分 {action_score:.2f}；取篮子内最高动作评分个股 {signal_row['stock_code']}。" if action_score is not None else '事件日信号没有可用动作评分。',
            source=_decision_source(
                'trade_signal_snapshot_v2',
                signal_row['snapshot_id'],
                signal_row['snapshot_date'],
                signal_row['score_version'],
                stock_code=signal_row['stock_code'],
            ),
            rule=rule,
        )
    return facts


def _timeline_decision_facts(
    event: dict[str, Any],
    timeline: list[dict[str, Any]],
    event_date: str,
) -> dict[str, dict[str, Any]]:
    point = next((item for item in timeline if _date10(item.get('trade_date')) == event_date), None)
    if not point:
        return {}
    contract = point.get('version_contract') if isinstance(point.get('version_contract'), dict) else {}
    source = _decision_source(
        'research_event_v2.metadata.timeline',
        f"{event.get('research_event_id')}:{event_date}",
        event_date,
        contract.get('theme_score_version') or 'historical_event_timeline_v1',
    )
    values = {
        'industrial_logic': ('industrial_logic_score', '产业逻辑分'),
        'market_confirmation': ('market_confirmation_score', '市场验证分'),
        'theme_stage': ('stage_label', '题材阶段'),
        'action_signal': ('action_label', '动作信号'),
    }
    signals = [item for item in (point.get('signals') or []) if isinstance(item, dict)]
    top_signal = max(
        signals,
        key=lambda item: _to_float(item.get('total_score')) if _to_float(item.get('total_score')) is not None else -10**9,
        default=None,
    )
    facts: dict[str, dict[str, Any]] = {}
    for key, (field, label) in values.items():
        value = point.get(field)
        score = _to_float(value) if key in {'industrial_logic', 'market_confirmation'} else _to_float(point.get('stage_score' if key == 'theme_stage' else 'action_score'))
        if key == 'action_signal' and top_signal:
            value = value or top_signal.get('action_label')
            score = score if score is not None else _to_float(top_signal.get('total_score'))
        if value in (None, '') and score is None:
            continue
        facts[key] = _decision_fact(
            key,
            value=value,
            score=score,
            status='available',
            detail=f'来自事件保存的 {label} 时间线记录。',
            source={
                **source,
                'version': contract.get({
                    'industrial_logic': 'theme_score_version',
                    'market_confirmation': 'theme_score_version',
                    'theme_stage': 'theme_stage_version',
                    'action_signal': 'trade_signal_version',
                }[key]) or source['version'],
                **({'stock_code': top_signal.get('stock_code')} if key == 'action_signal' and top_signal and top_signal.get('stock_code') else {}),
            },
        )
    return facts


def _build_decision_chain(
    event: dict[str, Any],
    basket: list[dict[str, Any]],
    timeline: list[dict[str, Any]],
) -> dict[str, Any]:
    event_date = _date10(event.get('event_time'))
    facts = _load_event_decision_facts(event, basket, event_date)
    timeline_facts = _timeline_decision_facts(event, timeline, event_date)
    for key in ('industrial_logic', 'market_confirmation', 'theme_stage', 'action_signal'):
        if key not in facts or facts[key].get('status') != 'available':
            if key in timeline_facts:
                facts[key] = timeline_facts[key]
    nodes = [
        facts.get(key) or _decision_fact(key, detail='事件日没有保存对应事实。')
        for key in ('industrial_logic', 'market_confirmation', 'theme_stage', 'action_signal')
    ]
    available_count = sum(item.get('status') == 'available' for item in nodes)
    status = 'complete' if available_count == len(nodes) else 'partial' if available_count else 'insufficient'
    return {
        'version': RESEARCH_DECISION_CHAIN_VERSION,
        'status': status,
        'event_date': event_date,
        'future_data_used': False,
        'available_count': available_count,
        'required_count': len(nodes),
        'missing_nodes': [item['key'] for item in nodes if item.get('status') != 'available'],
        'nodes': nodes,
        'policy': '只读取事件日及同一宇宙作用域的已保存事实；不使用当前题材数据补造历史决策链。',
    }


def build_research_event_explanation(research_event_id: str) -> dict[str, Any]:
    """Build a deterministic, read-only explanation from persisted event facts."""
    loaded = get_research_event(research_event_id)
    if not loaded.get('ok'):
        return loaded
    data = loaded.get('data') or {}
    event = data.get('event') or {}
    basket = data.get('basket') or []
    returns = data.get('returns') or []
    metadata = event.get('metadata') if isinstance(event.get('metadata'), dict) else {}
    lifecycle = metadata.get('lifecycle') if isinstance(metadata.get('lifecycle'), dict) else {}
    timeline = [item for item in (metadata.get('timeline') or []) if isinstance(item, dict)]
    evidence = metadata.get('evidence') if isinstance(metadata.get('evidence'), dict) else {}
    source_ids = [str(value) for value in (evidence.get('source_ids') or []) if str(value).strip()]
    quality_status = _explanation_quality_status(event, metadata, returns)
    review = _event_review_summary(returns)
    conclusion = dict(review.get('tag') or {})
    if metadata.get('returns_deferred') is True:
        conclusion.update({
            'code': 'returns_pending',
            'label': '等待收益结算',
            'reason': '这是历史确认事件，收益需要单独结算后才能评价。',
        })
    settled_horizons = [
        int(row.get('horizon_days'))
        for row in returns
        if row.get('status') == 'settled' and row.get('horizon_days') is not None
    ]
    if quality_status == 'passed' and len(settled_horizons) >= 3:
        confidence = 'high'
    elif len(settled_horizons) >= 2:
        confidence = 'medium'
    else:
        confidence = 'low'

    risk_flags: list[dict[str, Any]] = []
    if any(str(row.get('status') or '') == 'insufficient_data' for row in returns):
        risk_flags.append({'code': 'forward_data_incomplete', 'label': '前向行情不足', 'severity': 'warning', 'detail': '至少一个收益周期缺少足够的后续交易日。'})
    if metadata.get('returns_deferred') is True:
        risk_flags.append({'code': 'returns_pending', 'label': '收益尚未结算', 'severity': 'warning', 'detail': '当前结论不能用于评价题材后续表现。'})
    if quality_status == 'partial':
        risk_flags.append({'code': 'input_quality_partial', 'label': '输入质量部分可用', 'severity': 'warning', 'detail': '作用域或历史证据存在部分缺口，结论需要降低可信度。'})
    if evidence.get('future_data_used') is True:
        risk_flags.append({'code': 'future_data_used', 'label': '存在未来数据引用', 'severity': 'negative', 'detail': '历史事件证据声明包含未来数据，不能作为严格回放结论。'})
    concentration = _to_float((review.get('top_contributor') or {}).get('contribution_pct'))
    if concentration is not None and concentration >= 45:
        risk_flags.append({'code': 'single_stock_concentration', 'label': '单票贡献集中', 'severity': 'warning', 'detail': f'最大贡献个股占比 {concentration:.2f}%，需要区分题材扩散和单票驱动。'})
    if review.get('max_drawdown_pct') is not None and float(review['max_drawdown_pct']) <= -10:
        risk_flags.append({'code': 'high_drawdown', 'label': '区间回撤较高', 'severity': 'negative', 'detail': f"区间最大回撤 {float(review['max_drawdown_pct']):.2f}%。"})
    blocking_reasons = [str(value) for value in (evidence.get('blocking_reasons') or []) if str(value).strip()]
    if blocking_reasons:
        risk_flags.append({'code': 'historical_input_blocked', 'label': '历史输入存在阻断', 'severity': 'warning', 'detail': '；'.join(blocking_reasons[:4])})

    evidence_chain = [
        _timeline_metric(timeline, 'theme_score', label='题材评分', source_ids=source_ids),
        _timeline_metric(timeline, 'stage_label', label='题材阶段', source_ids=source_ids),
        _timeline_metric(timeline, 'chain_score', label='产业链机会', source_ids=source_ids),
        _timeline_metric(timeline, 'action_label', label='动作信号', source_ids=source_ids),
        {
            'key': 'data_quality',
            'label': '数据质量',
            'value': quality_status,
            'status': quality_status,
            'detail': f"作用域 {event.get('scope_status') or 'unknown'}；未来数据引用 {evidence.get('future_data_used', '未记录')}。",
            'source_ids': source_ids,
        },
    ]
    return {
        'ok': True,
        'data': {
            'version': RESEARCH_EVENT_EXPLANATION_VERSION,
            'research_event_id': event.get('research_event_id'),
            'event': {
                'event_type': event.get('event_type'),
                'event_time': event.get('event_time'),
                'domain_id': event.get('domain_id'),
                'theme_id': event.get('theme_id'),
                'status': event.get('status'),
                'scope_status': event.get('scope_status'),
                'universe_snapshot_id': event.get('universe_snapshot_id'),
            },
            'conclusion': {
                **conclusion,
                'confidence': confidence,
                'quality_status': quality_status,
            },
            'thesis': {
                'theme_name': metadata.get('theme_name') or event.get('theme_id'),
                'event_date': _date10(event.get('event_time')),
                'stock_count': len(basket),
                'selection_method': str((basket[0].get('selection_reason') or {}).get('method') or 'unknown') if basket else 'unknown',
                **lifecycle,
                'score_range': metadata.get('score_range') or {},
            },
            'evidence_chain': evidence_chain,
            'decision_chain': _build_decision_chain(event, basket, timeline),
            'score_timeline': timeline,
            'return_validation': {
                'settlement_status': _settlement_status(returns, metadata),
                'horizons': returns,
                'settled_horizons': sorted(set(settled_horizons)),
                'settled_count': len(settled_horizons),
                'horizon_count': len(returns),
            },
            'risk_flags': risk_flags,
            'sources': source_ids,
            'future_data_used': evidence.get('future_data_used'),
        },
        'error': None,
    }


def _review_summary_horizon(
    returns: list[dict[str, Any]],
    horizon_days: int,
) -> dict[str, Any]:
    row = _return_by_horizon(returns, horizon_days)
    if row is None:
        return {
            'horizon_days': horizon_days,
            'status': 'missing',
            'label': '未生成',
            'recorded': False,
            'settlement_date': None,
            'basket_return_pct': None,
            'benchmark_return_pct': None,
            'excess_return_pct': None,
            'max_drawdown_pct': None,
            'coverage_pct': 0.0,
            'settled_count': 0,
            'stock_count': 0,
            'top_contributor': None,
            'top_drag': None,
            'review': None,
            'cost_sensitivity': build_cost_sensitivity(
                gross_return_pct=None,
                benchmark_return_pct=None,
            ),
        }
    detail = row.get('detail') if isinstance(row.get('detail'), dict) else {}
    settled_count = int(detail.get('settled_count') or 0)
    stock_count = int(detail.get('stock_count') or 0)
    attribution = detail.get('attribution') if isinstance(detail.get('attribution'), dict) else {}
    status = str(row.get('status') or 'missing')
    labels = {
        'settled': '已结算',
        'ongoing': '进行中',
        'insufficient_data': '数据不足',
    }
    return {
        'horizon_days': horizon_days,
        'status': status,
        'label': labels.get(status, status),
        'recorded': True,
        'settlement_date': row.get('calc_date'),
        'basket_return_pct': row.get('basket_return_pct'),
        'benchmark_return_pct': row.get('benchmark_return_pct'),
        'excess_return_pct': row.get('excess_return_pct'),
        'max_drawdown_pct': row.get('max_drawdown_pct'),
        'coverage_pct': round(settled_count / stock_count * 100, 2) if stock_count else 0.0,
        'settled_count': settled_count,
        'stock_count': stock_count,
        'top_contributor': (attribution.get('top_contributors') or [None])[0],
        'top_drag': (attribution.get('top_drags') or [None])[0],
        'review': detail.get('review'),
        'cost_sensitivity': build_cost_sensitivity(
            gross_return_pct=row.get('basket_return_pct'),
            benchmark_return_pct=row.get('benchmark_return_pct'),
        ),
    }


def build_research_event_conclusion_readiness(
    *,
    decision_chain: dict[str, Any] | None,
    horizons: list[dict[str, Any]],
    event_date: str | None = None,
) -> dict[str, Any]:
    """Derive a read-only event conclusion gate from saved evidence and returns."""
    chain = decision_chain if isinstance(decision_chain, dict) else {}
    required_count = int(chain.get('required_count') or 4)
    available_count = int(chain.get('available_count') or 0)
    future_data_used = chain.get('future_data_used') is True
    decision_evidence_ready = (
        chain.get('status') == 'complete'
        and required_count == 4
        and available_count >= required_count
        and not future_data_used
    )
    horizon_map = {
        int(item.get('horizon_days')): item
        for item in horizons
        if item.get('horizon_days') is not None
    }
    horizon_rows = []
    missing_horizons: list[int] = []
    for horizon_days in STANDARD_RESEARCH_SETTLEMENT_HORIZONS:
        item = horizon_map.get(horizon_days) or {}
        status = str(item.get('status') or 'missing')
        comparable = status == 'settled' and _to_float(item.get('excess_return_pct')) is not None
        if not comparable:
            missing_horizons.append(horizon_days)
        horizon_rows.append({
            'horizon_days': horizon_days,
            'status': status,
            'label': item.get('label') or _TRACKING_STATUS_LABELS.get(status, status),
            'comparable': comparable,
            'excess_return_available': _to_float(item.get('excess_return_pct')) is not None,
        })

    missing_nodes = [str(value) for value in (chain.get('missing_nodes') or []) if str(value).strip()]
    reasons: list[str] = []
    if future_data_used:
        reasons.append('决策证据标记使用未来数据，不能形成严格结论。')
    elif not decision_evidence_ready:
        missing_text = '、'.join(missing_nodes) if missing_nodes else f'{available_count}/{required_count} 项决策证据可用'
        reasons.append(f'事件日决策证据未完整：{missing_text}。')
    if missing_horizons:
        reasons.append(f"缺少可比结算：{'、'.join(f'T+{value}' for value in missing_horizons)}。")

    comparable_count = sum(1 for item in horizon_rows if item['comparable'])
    full_settlement = not missing_horizons
    ready = decision_evidence_ready and full_settlement
    has_partial_evidence = available_count > 0 or comparable_count > 0
    if future_data_used:
        status = 'insufficient'
        label = '暂不可用'
        reason = '决策证据标记使用未来数据，不能形成严格结论。'
        next_action = '移除未来数据引用并重新生成事件日证据。'
    elif ready:
        status = 'ready'
        label = '完整结论可用'
        reason = '事件日决策证据完整，T+5/T+10/T+20 均存在可比超额收益。'
        next_action = '可查看完整收益归因、规则证据和对应信号。'
    elif has_partial_evidence:
        status = 'partial'
        label = '部分可用'
        reason = '；'.join(reasons) or '已有部分证据或结算结果，但尚不能形成完整结论。'
        next_action = (
            f"先补齐{'、'.join(f'T+{value}' for value in missing_horizons)}结算。"
            if missing_horizons
            else '先补齐事件日决策证据，再查看完整复盘。'
        )
    else:
        status = 'insufficient'
        label = '暂不可用'
        reason = '；'.join(reasons) or '暂无足够的事件日证据和可比结算结果。'
        next_action = '先补齐事件日证据和标准周期结算，再形成复盘结论。'

    return {
        'version': RESEARCH_CONCLUSION_READINESS_VERSION,
        'status': status,
        'label': label,
        'event_date': _optional_date10(event_date),
        'decision_evidence_ready': decision_evidence_ready,
        'decision_evidence_status': str(chain.get('status') or 'insufficient'),
        'decision_evidence_available_count': available_count,
        'decision_evidence_required_count': required_count,
        'missing_decision_nodes': missing_nodes,
        'future_data_used': future_data_used,
        'full_horizon_settlement': full_settlement,
        'comparable_horizon_count': comparable_count,
        'horizons': horizon_rows,
        'missing_horizons': missing_horizons,
        'reason': reason,
        'next_action': next_action,
        'quality_policy': '只有事件日四项决策证据齐全、未使用未来数据，且 T+5/T+10/T+20 均有可比超额收益时，事件才可形成完整结论；该标记不改变收益统计。',
    }


def _build_research_review_summary_from_data(
    event: dict[str, Any],
    basket: list[dict[str, Any]],
    returns: list[dict[str, Any]],
) -> dict[str, Any]:
    metadata = event.get('metadata') if isinstance(event.get('metadata'), dict) else {}
    explanation_result = build_research_event_explanation(str(event.get('research_event_id') or ''))
    explanation = explanation_result.get('data') if explanation_result.get('ok') else {}
    explanation = explanation if isinstance(explanation, dict) else {}
    tracking = build_research_tracking_summary(returns, metadata)
    horizons = [
        _review_summary_horizon(returns, horizon_days)
        for horizon_days in STANDARD_RESEARCH_SETTLEMENT_HORIZONS
    ]
    cost_sensitivity = {
        str(item['horizon_days']): item['cost_sensitivity']
        for item in horizons
    }
    decision_chain = explanation.get('decision_chain') if isinstance(explanation.get('decision_chain'), dict) else {}
    conclusion_readiness = build_research_event_conclusion_readiness(
        decision_chain=decision_chain,
        horizons=horizons,
        event_date=event.get('event_time'),
    )
    conclusion_robustness = build_conclusion_robustness_summary(horizons)
    incomplete = [item for item in horizons if item['status'] != 'settled']
    conclusion = dict(explanation.get('conclusion') or {})
    if incomplete:
        missing = ', '.join(f"T+{item['horizon_days']} {item['label']}" for item in incomplete)
        conclusion = {
            'code': 'settlement_incomplete',
            'label': '结算不完整，暂不下结论',
            'reason': f'标准周期尚未全部完成：{missing}。未完成周期不进入正负收益判断。',
            'confidence': 'low',
            'quality_status': 'insufficient_data' if all(item['status'] in {'missing', 'insufficient_data'} for item in incomplete) else 'partial',
        }
    source_tables = [
        'research_event_v2',
        'research_basket_v2',
        'research_basket_return_v2',
    ]
    event_date = _date10(event.get('event_time'))
    observation_dates = sorted({
        _date10(item.get('trade_date'))
        for item in (explanation.get('score_timeline') or [])
        if item.get('trade_date')
    })
    settlement_dates = sorted({
        _date10(item.get('settlement_date'))
        for item in horizons
        if item.get('settlement_date')
    })
    source_dates = sorted(set(observation_dates + settlement_dates + [event_date]))
    source_context = metadata.get('source_context') if isinstance(metadata.get('source_context'), dict) else {}
    event_point = next(
        (
            item for item in (explanation.get('score_timeline') or [])
            if _date10(item.get('trade_date')) == event_date
        ),
        {},
    )
    signal_action_label = (
        event_point.get('action_label')
        or metadata.get('action_label')
        or source_context.get('action_label')
    )
    contributor_stock_codes = list(dict.fromkeys(
        str(item.get('stock_code')).strip()
        for item in (
            [horizon.get('top_contributor') for horizon in horizons]
            + [horizon.get('top_drag') for horizon in horizons]
        )
        if isinstance(item, dict) and str(item.get('stock_code') or '').strip()
    ))
    evidence = {
        'source_tables': source_tables,
        'source_ids': list(explanation.get('sources') or []),
        'source_dates': source_dates,
        'observation_dates': observation_dates,
        'settlement_dates': settlement_dates,
        'future_data_used': explanation.get('future_data_used'),
        'scope_status': event.get('scope_status'),
        'universe_snapshot_id': event.get('universe_snapshot_id'),
        'version_chain': metadata.get('version_chain') or metadata.get('linkage_version'),
    }
    return {
        'version': RESEARCH_REVIEW_SUMMARY_VERSION,
        'read_only': True,
        'research_event_id': event.get('research_event_id'),
        'event': {
            'event_type': event.get('event_type'),
            'event_time': event.get('event_time'),
            'domain_id': event.get('domain_id'),
            'theme_id': event.get('theme_id'),
            'chain_node_id': event.get('chain_node_id'),
            'status': event.get('status'),
            'scope_status': event.get('scope_status'),
            'universe_snapshot_id': event.get('universe_snapshot_id'),
            'source_context': source_context,
        },
        'basket': {
            'stock_count': len(basket),
            'weight_sum': round(sum(float(item.get('weight') or 0) for item in basket), 6),
            'weight_mode': metadata.get('weight_mode'),
            'stocks': basket,
        },
        'status': tracking.get('status'),
        'status_label': tracking.get('label'),
        'quality_status': conclusion.get('quality_status') or 'partial',
        'conclusion': conclusion,
        'conclusion_readiness': conclusion_readiness,
        'conclusion_robustness': conclusion_robustness,
        'horizons': horizons,
        'cost_sensitivity': cost_sensitivity,
        'tracking': tracking,
        'attribution': {
            'top_contributors': [item['top_contributor'] for item in horizons if item['top_contributor']],
            'top_drags': [item['top_drag'] for item in horizons if item['top_drag']],
        },
        'action_context': {
            'event_date': event_date,
            'domain_id': event.get('domain_id'),
            'theme_id': event.get('theme_id'),
            'chain_node_id': event.get('chain_node_id'),
            'universe_snapshot_id': event.get('universe_snapshot_id'),
            'source_type': source_context.get('source_type') or event.get('event_type'),
            'contributor_stock_codes': contributor_stock_codes,
            'signal_filter': {
                'domain_id': event.get('domain_id'),
                'theme_id': event.get('theme_id'),
                'snapshot_date': event_date,
                'action_label': signal_action_label,
            },
        },
        'evidence': evidence,
        'risk_flags': explanation.get('risk_flags') or [],
        'calculation_policy': {
            'settlement_horizons': list(STANDARD_RESEARCH_SETTLEMENT_HORIZONS),
            'unsettled_excluded_from_conclusion': True,
            'future_data_used': False,
        },
    }


def build_research_review_summary(research_event_id: str) -> dict[str, Any]:
    """Return one read-only, cross-page research conclusion model."""
    loaded = get_research_event(research_event_id)
    if not loaded.get('ok'):
        return loaded
    data = loaded.get('data') or {}
    return {
        'ok': True,
        'data': _build_research_review_summary_from_data(
            data.get('event') or {},
            data.get('basket') or [],
            data.get('returns') or [],
        ),
        'error': None,
    }


def list_research_events(limit: int = 20) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT e.*, COUNT(b.stock_code) AS basket_size
            FROM research_event_v2 e
            LEFT JOIN research_basket_v2 b ON b.research_event_id=e.research_event_id
            GROUP BY e.research_event_id
            ORDER BY e.event_time DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100)),),
        ).fetchall()
    finally:
        conn.close()
    events = []
    for row in rows:
        item = dict(row)
        item['metadata'] = _loads(item.pop('metadata_json', '{}'), {})
        item['universe_scope'] = resolve_domain_universe_scope(item.get('universe_snapshot_id'))
        review_summary = build_research_review_summary(str(item['research_event_id']))
        item['review_summary'] = review_summary.get('data') if review_summary.get('ok') else {
            'version': RESEARCH_REVIEW_SUMMARY_VERSION,
            'status': 'unavailable',
            'status_label': '暂不可用',
            'error': review_summary.get('error'),
        }
        events.append(item)
    return {'ok': True, 'data': {'events': events, 'event_count': len(events)}, 'error': None}


PHASE_D_REQUIRED_HORIZONS = (5, 10, 20)
PHASE_D_MIN_EVENT_COUNT = 3
PHASE_D_MIN_SPAN_DAYS = 14
PHASE_D_MIN_SETTLED_PER_HORIZON = 3
PHASE_D_MIN_COVERAGE_PCT = 80.0
R1_3_MIN_DOMAINS = 2
R1_3_MIN_EVENTS_PER_DOMAIN = 5
R1_3_MIN_SETTLED_PER_HORIZON = 10


def _sample_rule_status(passed: bool, observed_count: int, expected_count: int) -> str:
    if passed:
        return 'hit'
    if observed_count > 0 and expected_count > 0:
        return 'partial'
    return 'blocked'


def build_research_sample_readiness() -> dict[str, Any]:
    """Summarize persisted research samples without changing any records."""
    init_db()
    conn = get_conn()
    try:
        event_rows = conn.execute(
            """
            SELECT research_event_id, event_time, event_type, domain_id, theme_id
            FROM research_event_v2
            ORDER BY event_time, research_event_id
            """
        ).fetchall()
        return_rows = conn.execute(
            """
            SELECT research_event_id, horizon_days, calc_date, benchmark_return_pct,
                   status, detail_json
            FROM research_basket_return_v2
            ORDER BY research_event_id, horizon_days, calc_date
            """
        ).fetchall()
    finally:
        conn.close()

    event_ids = [str(row['research_event_id']) for row in event_rows]
    latest_returns: dict[tuple[str, int], dict[str, Any]] = {}
    for row in return_rows:
        event_id = str(row['research_event_id'])
        horizon = int(row['horizon_days'])
        item = dict(row)
        item['detail'] = _loads(item.pop('detail_json', '{}'), {})
        key = (event_id, horizon)
        current = latest_returns.get(key)
        if current is None or str(item.get('calc_date') or '') >= str(current.get('calc_date') or ''):
            latest_returns[key] = item

    valid_dates = []
    domains = set()
    themes = set()
    event_types: dict[str, int] = {}
    for row in event_rows:
        raw_date = str(row['event_time'] or '')[:10]
        try:
            valid_date = date.fromisoformat(raw_date)
        except ValueError:
            continue
        valid_dates.append(valid_date)
        if row['domain_id']:
            domains.add(str(row['domain_id']))
        if row['theme_id']:
            themes.add(str(row['theme_id']))
        event_type = str(row['event_type'] or 'unknown')
        event_types[event_type] = event_types.get(event_type, 0) + 1

    horizon_summary: list[dict[str, Any]] = []
    for horizon in PHASE_D_REQUIRED_HORIZONS:
        rows = [latest_returns[(event_id, horizon)] for event_id in event_ids if (event_id, horizon) in latest_returns]
        settled_rows = [row for row in rows if row.get('status') == 'settled']
        benchmark_rows = [row for row in settled_rows if row.get('benchmark_return_pct') is not None]
        attribution_rows = []
        for row in settled_rows:
            attribution = (row.get('detail') or {}).get('attribution') or {}
            stocks = attribution.get('stocks') or []
            if any(stock.get('contribution_pct') is not None for stock in stocks if isinstance(stock, dict)):
                attribution_rows.append(row)
        recorded_count = len(rows)
        settled_count = len(settled_rows)
        horizon_summary.append({
            'horizon_days': horizon,
            'recorded_event_count': recorded_count,
            'settled_event_count': settled_count,
            'insufficient_data_count': sum(1 for row in rows if row.get('status') == 'insufficient_data'),
            'ongoing_count': sum(1 for row in rows if row.get('status') == 'ongoing'),
            'coverage_pct': round(recorded_count / len(event_ids) * 100, 1) if event_ids else 0.0,
            'benchmark_compared_count': len(benchmark_rows),
            'benchmark_coverage_pct': round(len(benchmark_rows) / settled_count * 100, 1) if settled_count else 0.0,
            'attribution_event_count': len(attribution_rows),
            'attribution_coverage_pct': round(len(attribution_rows) / settled_count * 100, 1) if settled_count else 0.0,
        })

    domain_event_ids: dict[str, list[str]] = {}
    domain_dates: dict[str, list[date]] = {}
    for row in event_rows:
        domain_id = str(row['domain_id'] or '未分配')
        event_id = str(row['research_event_id'])
        domain_event_ids.setdefault(domain_id, []).append(event_id)
        raw_date = str(row['event_time'] or '')[:10]
        try:
            domain_dates.setdefault(domain_id, []).append(date.fromisoformat(raw_date))
        except ValueError:
            pass

    domain_readiness: list[dict[str, Any]] = []
    for domain_id, scoped_event_ids in sorted(domain_event_ids.items()):
        scoped_horizons = []
        for horizon in PHASE_D_REQUIRED_HORIZONS:
            scoped_rows = [
                latest_returns[(event_id, horizon)]
                for event_id in scoped_event_ids
                if (event_id, horizon) in latest_returns
            ]
            settled_count = sum(1 for row in scoped_rows if row.get('status') == 'settled')
            scoped_horizons.append({
                'horizon_days': horizon,
                'recorded_event_count': len(scoped_rows),
                'settled_event_count': settled_count,
                'benchmark_compared_count': sum(
                    1 for row in scoped_rows
                    if row.get('status') == 'settled' and row.get('benchmark_return_pct') is not None
                ),
            })
        event_count = len(scoped_event_ids)
        observation_ready = event_count >= R1_3_MIN_EVENTS_PER_DOMAIN
        strong_comparison_ready = (
            observation_ready
            and all(item['settled_event_count'] >= R1_3_MIN_SETTLED_PER_HORIZON for item in scoped_horizons)
        )
        if strong_comparison_ready:
            status = 'ready'
            next_action = '可以作为跨领域强比较样本'
        elif observation_ready:
            status = 'partial'
            next_action = '继续补齐 T+5/T+10/T+20 各周期至 10 条已结算事件'
        elif event_count:
            status = 'partial'
            next_action = f'继续积累研究事件，达到 {R1_3_MIN_EVENTS_PER_DOMAIN} 条后进入可观察样本'
        else:
            status = 'blocked'
            next_action = '创建并保存研究事件'
        dates = domain_dates.get(domain_id) or []
        domain_readiness.append({
            'domain_id': domain_id,
            'status': status,
            'event_count': event_count,
            'observation_ready': observation_ready,
            'strong_comparison_ready': strong_comparison_ready,
            'earliest_event_date': min(dates).isoformat() if dates else None,
            'latest_event_date': max(dates).isoformat() if dates else None,
            'horizons': scoped_horizons,
            'next_action': next_action,
        })

    strong_domain_count = sum(1 for item in domain_readiness if item['strong_comparison_ready'])
    observed_domain_count = sum(1 for item in domain_readiness if item['observation_ready'])
    comparison_gate_ready = strong_domain_count >= R1_3_MIN_DOMAINS
    comparison_gate_status = (
        'ready' if comparison_gate_ready
        else 'partial' if observed_domain_count or domain_readiness
        else 'blocked'
    )
    comparison_gate = {
        'status': comparison_gate_status,
        'ready': comparison_gate_ready,
        'label': '允许跨领域强比较' if comparison_gate_ready else '暂不输出跨领域强结论',
        'reason': (
            f'已有 {strong_domain_count}/{R1_3_MIN_DOMAINS} 个领域达到每周期 '
            f'{R1_3_MIN_SETTLED_PER_HORIZON} 条已结算样本。'
        ),
        'minimum_domains': R1_3_MIN_DOMAINS,
        'minimum_events_per_domain': R1_3_MIN_EVENTS_PER_DOMAIN,
        'minimum_settled_per_horizon': R1_3_MIN_SETTLED_PER_HORIZON,
        'observed_domain_count': observed_domain_count,
        'qualifying_domain_count': strong_domain_count,
    }

    event_count = len(event_ids)
    span_days = (max(valid_dates) - min(valid_dates)).days + 1 if valid_dates else 0
    min_settled_count = min((item['settled_event_count'] for item in horizon_summary), default=0)
    settled_rows_total = sum(item['settled_event_count'] for item in horizon_summary)
    benchmark_rows_total = sum(item['benchmark_compared_count'] for item in horizon_summary)
    attribution_rows_total = sum(item['attribution_event_count'] for item in horizon_summary)
    benchmark_coverage_pct = round(benchmark_rows_total / settled_rows_total * 100, 1) if settled_rows_total else 0.0
    attribution_coverage_pct = round(attribution_rows_total / settled_rows_total * 100, 1) if settled_rows_total else 0.0

    rule_checks = [
        {
            'rule_id': 'minimum_event_count',
            'label': '研究事件样本数',
            'status': _sample_rule_status(event_count >= PHASE_D_MIN_EVENT_COUNT, event_count, PHASE_D_MIN_EVENT_COUNT),
            'threshold': f'>= {PHASE_D_MIN_EVENT_COUNT} 个事件',
            'observed': str(event_count),
            'rationale': '避免只用单个题材或单个篮子判断交易真实性。',
        },
        {
            'rule_id': 'minimum_event_span',
            'label': '事件日期跨度',
            'status': _sample_rule_status(span_days >= PHASE_D_MIN_SPAN_DAYS, span_days, PHASE_D_MIN_SPAN_DAYS),
            'threshold': f'>= {PHASE_D_MIN_SPAN_DAYS} 个自然日',
            'observed': f'{span_days} 天',
            'rationale': '覆盖至少两周市场状态，避免单一行情阶段造成误判。',
        },
        {
            'rule_id': 'settled_horizons_complete',
            'label': '多周期结算样本',
            'status': _sample_rule_status(min_settled_count >= PHASE_D_MIN_SETTLED_PER_HORIZON, min_settled_count, PHASE_D_MIN_SETTLED_PER_HORIZON),
            'threshold': f'T+5/T+10/T+20 各 >= {PHASE_D_MIN_SETTLED_PER_HORIZON} 条',
            'observed': f'最低 {min_settled_count} 条',
            'rationale': '交易真实性升级需要同时观察短、中期结算，而不是只看单一周期。',
        },
        {
            'rule_id': 'benchmark_coverage',
            'label': '基准覆盖',
            'status': _sample_rule_status(benchmark_coverage_pct >= PHASE_D_MIN_COVERAGE_PCT, int(benchmark_coverage_pct), int(PHASE_D_MIN_COVERAGE_PCT)),
            'threshold': f'>= {PHASE_D_MIN_COVERAGE_PCT:.0f}% 的已结算记录有基准收益',
            'observed': f'{benchmark_coverage_pct:.1f}%',
            'rationale': '没有基准收益就无法稳定判断超额表现。',
        },
        {
            'rule_id': 'attribution_coverage',
            'label': '个股归因覆盖',
            'status': _sample_rule_status(attribution_coverage_pct >= PHASE_D_MIN_COVERAGE_PCT, int(attribution_coverage_pct), int(PHASE_D_MIN_COVERAGE_PCT)),
            'threshold': f'>= {PHASE_D_MIN_COVERAGE_PCT:.0f}% 的已结算记录有个股贡献',
            'observed': f'{attribution_coverage_pct:.1f}%',
            'rationale': '交易真实性升级前必须能解释收益来自哪些个股。',
        },
    ]
    ready = all(rule['status'] == 'hit' for rule in rule_checks)
    has_observation = event_count > 0 or bool(return_rows)
    status = 'ready' if ready else 'partial' if has_observation else 'blocked'
    return {
        'ok': True,
        'data': {
            'status': status,
            'phase_d_ready': ready,
            'phase_d_label': '可以评估交易真实性升级' if ready else '尚未达到交易真实性升级条件',
            'sample_scope': 'all_persisted_research_events',
            'event_count': event_count,
            'domain_count': len(domains),
            'theme_count': len(themes),
            'event_types': event_types,
            'earliest_event_date': min(valid_dates).isoformat() if valid_dates else None,
            'latest_event_date': max(valid_dates).isoformat() if valid_dates else None,
            'span_days': span_days,
            'latest_settlement_date': max((str(row['calc_date'] or '') for row in return_rows), default=None),
            'benchmark_coverage_pct': benchmark_coverage_pct,
            'attribution_coverage_pct': attribution_coverage_pct,
            'horizons': horizon_summary,
            'domain_readiness': domain_readiness,
            'comparison_gate': comparison_gate,
            'rule_checks': rule_checks,
            'rules': {
                'minimum_event_count': PHASE_D_MIN_EVENT_COUNT,
                'minimum_span_days': PHASE_D_MIN_SPAN_DAYS,
                'minimum_settled_per_horizon': PHASE_D_MIN_SETTLED_PER_HORIZON,
                'minimum_coverage_pct': PHASE_D_MIN_COVERAGE_PCT,
                'r1_3_min_domains': R1_3_MIN_DOMAINS,
                'r1_3_min_events_per_domain': R1_3_MIN_EVENTS_PER_DOMAIN,
                'r1_3_min_settled_per_horizon': R1_3_MIN_SETTLED_PER_HORIZON,
            },
            'writes_performed': False,
            'future_data_used': False,
        },
        'error': None,
    }
