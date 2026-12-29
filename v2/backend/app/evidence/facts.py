from __future__ import annotations

import sqlite3
import math
import re
from datetime import date
from typing import Any

from app.db.connection import get_conn
from app.data_sources.router import normalize_stock_code
from app.data_sources.published_daily import daily_route_configuration, routed_daily_readers, latest_daily_observation_date


_STOCK_LAYERS = (
    {
        "key": "stock_daily",
        "label": "个股日行情",
        "table": "stock_daily_v2",
        "date_column": "trade_date",
        "code_column": "stock_code",
        "required_fields": ("close",),
        "select": "trade_date,stock_code,stock_name,open,high,low,close,pre_close,pct_change,volume,amount,source_id,fetched_at,quality_status,raw_hash",
    },
    {
        "key": "capital_flow",
        "label": "个股资金流",
        "table": "stock_moneyflow_daily_v2",
        "date_column": "trade_date",
        "code_column": "stock_code",
        "required_fields": ("net_mf_amount",),
        "select": "trade_date,stock_code,stock_name,buy_sm_amount,buy_md_amount,buy_lg_amount,buy_elg_amount,net_mf_amount,amount_unit,source_id,fetched_at,quality_status,raw_json",
    },
    {
        "key": "valuation",
        "label": "每日估值与流动性",
        "table": "stock_valuation_daily_v2",
        "date_column": "trade_date",
        "code_column": "stock_code",
        "required_fields": ("close", "turnover_rate", "total_mv", "circ_mv"),
        "select": "trade_date,stock_code,close,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,total_share,float_share,free_share,total_mv,circ_mv,value_unit,source_id,fetched_at,quality_status,raw_json",
    },
    {
        "key": "adjustment_factor",
        "label": "复权因子",
        "table": "stock_adjustment_factor_daily_v2",
        "date_column": "trade_date",
        "code_column": "stock_code",
        "required_fields": ("adj_factor",),
        "select": "trade_date,stock_code,adj_factor,source_id,fetched_at,quality_status,raw_json",
    },
)


def _normalise_date(value: str | None) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return date.fromisoformat(raw).isoformat()


def _row_payload(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    raw = item.pop("raw_json", None)
    if raw is None:
        raw = item.pop("raw_hash", None)
    else:
        item.pop("raw_hash", None)
    item["raw_available"] = bool(raw and raw != "{}")
    return item


def _quality_status(rows: list[dict[str, Any]], required_fields: tuple[str, ...]) -> tuple[str, list[str]]:
    if not rows:
        return "missing", list(required_fields)
    row = rows[0]
    missing = [field for field in required_fields if row.get(field) is None]
    source_status = str(row.get("quality_status") or "unknown")
    if missing:
        return "partial", missing
    if source_status not in {"passed", "partial"}:
        return source_status, []
    return source_status, []


def _latest_date(conn: sqlite3.Connection, route_configuration) -> str | None:
    return latest_daily_observation_date(conn, route_configuration)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def _stock_layer(
    conn: sqlite3.Connection,
    layer: dict[str, Any],
    trade_date: str,
    stock_code: str | None,
    limit: int,
) -> dict[str, Any]:
    if not _table_exists(conn, str(layer["table"])):
        return {
            "key": layer["key"],
            "label": layer["label"],
            "status": "missing",
            "row_count": 0,
            "source_ids": [],
            "latest_date": None,
            "missing_fields": [],
            "truncated": False,
            "rows": [],
        }
    params: list[Any] = [trade_date]
    where = [f"{layer['date_column']}=?"]
    if stock_code:
        where.append(f"{layer['code_column']}=?")
        params.append(stock_code)
    rows = conn.execute(
        f"SELECT {layer['select']} FROM {layer['table']} WHERE {' AND '.join(where)} "
        "ORDER BY CASE quality_status WHEN 'passed' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END, fetched_at DESC LIMIT ?",
        [*params, limit + 1],
    ).fetchall()
    truncated = len(rows) > limit
    rows = rows[:limit]
    payload = [_row_payload(row) for row in rows]
    payload = [row for row in payload if row is not None]
    status, missing = _quality_status(payload, layer["required_fields"])
    return {
        "key": layer["key"],
        "label": layer["label"],
        "status": status,
        "row_count": len(payload),
        "source_ids": sorted({str(row.get("source_id")) for row in payload if row.get("source_id")}),
        "latest_date": trade_date if payload else None,
        "missing_fields": missing,
        "truncated": truncated,
        "rows": payload,
    }


def _market_layer(conn: sqlite3.Connection, trade_date: str) -> list[dict[str, Any]]:
    definitions = (
        ("market_moneyflow", "市场互联互通资金", "market_moneyflow_daily_v2", "trade_date,ggt_ss,ggt_sz,hgt,sgt,north_money,south_money,value_unit,source_id,fetched_at,quality_status,raw_json"),
        ("overseas_commodity", "海外商品", "overseas_commodity_daily_v2", "trade_date,series_id,series_name,open,high,low,close,volume,position,settlement,value_unit,source_id,fetched_at,quality_status,raw_json"),
        ("macro_series", "宏观序列", "macro_series_daily_v2", "trade_date,series_id,series_name,value,value_unit,source_id,fetched_at,quality_status,raw_json"),
    )
    result = []
    for key, label, table, select in definitions:
        rows = (
            conn.execute(
                f"SELECT {select} FROM {table} WHERE trade_date=? ORDER BY fetched_at DESC",
                (trade_date,),
            ).fetchall()
            if _table_exists(conn, table)
            else []
        )
        payload = [_row_payload(row) for row in rows]
        payload = [row for row in payload if row is not None]
        statuses = {str(row.get("quality_status") or "unknown") for row in payload}
        status = "missing" if not payload else ("failed" if "failed" in statuses else ("partial" if "partial" in statuses else ("passed" if statuses == {"passed"} else "unknown")))
        result.append(
            {
                "key": key,
                "label": label,
                "status": status,
                "row_count": len(payload),
                "source_ids": sorted({str(row.get("source_id")) for row in payload if row.get("source_id")}),
                "latest_date": trade_date if payload else None,
                "missing_fields": [],
                "truncated": False,
                "rows": payload,
            }
        )
    return result


def _corporate_actions(conn: sqlite3.Connection, trade_date: str, stock_code: str | None) -> dict[str, Any]:
    params: list[Any] = [trade_date, trade_date, trade_date]
    where = ["(ann_date=? OR ex_date=? OR pay_date=?)"]
    if stock_code:
        where.append("stock_code=?")
        params.append(stock_code)
    rows = (
        conn.execute(
            "SELECT action_id,stock_code,end_date,ann_date,ex_date,pay_date,div_proc,stk_div,stk_bo_rate,stk_co_rate,"
            "cash_div,cash_div_tax,source_id,fetched_at,quality_status,raw_json "
            "FROM stock_corporate_action_v2 WHERE " + " AND ".join(where) + " ORDER BY fetched_at DESC",
            params,
        ).fetchall()
        if _table_exists(conn, "stock_corporate_action_v2")
        else []
    )
    payload = [_row_payload(row) for row in rows]
    payload = [row for row in payload if row is not None]
    return {
        "key": "corporate_actions",
        "label": "公司行动",
        "status": "passed" if payload else "not_applicable",
        "row_count": len(payload),
        "source_ids": sorted({str(row.get("source_id")) for row in payload if row.get("source_id")} ),
        "latest_date": trade_date if payload else None,
        "missing_fields": [],
        "rows": payload,
        "note": "当日无公司行动记录，不代表数据缺失。" if not payload else None,
    }


def _published_daily_layer(result: dict, trade_date: str, stock_code: str) -> dict:
    rows = [{**row, 'stock_code': stock_code} for row in (result.get('data') or {}).get('records', [])
            if _normalise_date(row.get('trade_day') or row.get('trade_date')) == trade_date]
    required = ('open', 'high', 'low', 'close', 'volume', 'amount')
    observed = rows[0] if rows else {}
    missing = [field for field in required if not isinstance(observed.get(field), (int, float))
               or isinstance(observed.get(field), bool) or not math.isfinite(observed[field])]
    return dict(key='stock_daily', label='个股日行情',
        status='missing' if not rows else 'partial' if missing else 'passed',
        row_count=len(rows), source_ids=sorted({r['source_id'] for r in rows if r.get('source_id')}),
        latest_date=trade_date if rows else None, missing_fields=missing,
        required_fields=list(required), truncated=False, rows=rows,
        publication_id=observed.get('publication_id'),
        scope=dict(stock_code=stock_code, trade_date=trade_date, expected_stock_count=1),
        units=dict(volume='shares', amount='yuan' if observed.get('amount') is not None else None),
        note='采用指定发布版的同日行情；缺失或单位未核的金额不计完整。')


def _published_valuation_layer(result: dict, trade_date: str, stock_code: str) -> dict:
    rows = []
    if result['day'] != trade_date:
        raise ValueError('Published valuation day differs from requested day')
    if (result['units']['market_cap'] != 'yuan' or
            result['units']['circulating_market_cap'] != 'yuan'):
        raise ValueError('Published valuation capitalization unit must be yuan')
    if result['status'] == 'observed':
        rows.append(dict(trade_date=trade_date, stock_code=stock_code,
            close=result['close'], pe_ttm=result['pe_ttm'], pb=result['pb'],
            total_mv=result['market_cap'], circ_mv=result['circulating_market_cap'],
            turnover_rate=None, value_unit='yuan',
            publication_id=result['publication_id'], fact_publication_id=result['fact_publication_id']))
    required = ('close', 'turnover_rate', 'total_mv', 'circ_mv')
    observed = rows[0] if rows else {}
    missing = [field for field in required if observed.get(field) is None]
    return dict(key='valuation', label='每日估值与流动性',
        status='missing' if not rows else 'partial' if missing else 'passed',
        row_count=len(rows), source_ids=['qdc/cn_valuation_1d'] if rows else [],
        latest_date=trade_date if rows else None, missing_fields=missing,
        required_fields=list(required), truncated=False, rows=rows,
        publication_id=result['publication_id'],
        units=dict(close=result['units']['close'], pe_ttm=result['units']['pe_ttm'],
                   pb=result['units']['pb'], total_mv=result['units']['market_cap'],
                   circ_mv=result['units']['circulating_market_cap']),
        time_mode=result['time_mode'], limitations=result['limitations'],
        note='指定发布版估值仅支持事后描述；披露及生效时刻未知，换手率未接入。')


def _published_main_order_flow_layer(result: dict, trade_date: str, stock_code: str) -> dict:
    fields = ('main_net_amount', 'main_net_ratio', 'mega_net_amount', 'mega_net_ratio',
              'large_net_amount', 'large_net_ratio')
    if result['day'] != trade_date:
        raise ValueError('Published main order flow day differs from requested day')
    for field in fields:
        expected = 'yuan' if field.endswith('amount') else 'percent'
        if result['units'].get(field) != expected:
            raise ValueError(f'Published main order flow {field} unit must be {expected}')
    rows = []
    if result['status'] == 'observed':
        rows.append(dict(trade_date=trade_date, stock_code=stock_code,
            instrument_id=result['instrument_id'], **{field: result[field] for field in fields},
            publication_id=result['publication_id'], fact_publication_id=result['fact_publication_id']))
    observed = rows[0] if rows else {}
    missing = [field for field in fields if not isinstance(observed.get(field), (int, float))
               or isinstance(observed.get(field), bool) or not math.isfinite(observed[field])]
    return dict(key='main_order_flow', label='主力及大单净流入',
        status='missing' if not rows else 'partial' if missing else 'passed',
        row_count=len(rows), source_ids=['qdc/cn_mainflow_1d'] if rows else [],
        latest_date=trade_date if rows else None, missing_fields=missing,
        required_fields=list(fields), truncated=False, rows=rows,
        publication_id=result['publication_id'], units=result['units'],
        time_mode=result['time_mode'], limitations=result['limitations'],
        note='指定发布版主力净额为大单与超大单净额之和；仅支持事后描述，不代表全档净额、机构身份或盘中累计。')


def get_fact_evidence(
    trade_date: str | None = None,
    stock_code: str | None = None,
    stock_limit: int = 20,
    published_daily_reader=None,
    published_daily_result: dict | None = None,
    published_valuation_reader=None,
    published_main_order_flow_reader=None,
    resolve_daily_route: bool = True,
) -> dict[str, Any]:
    requested_code = str(stock_code or '').strip().upper() or None
    if requested_code and not re.fullmatch(r'\d{6}(?:\.(?:SH|SZ|BJ|XSHG|XSHE|XBSE))?', requested_code):
        raise ValueError('Use a six-digit stock code with an optional supported market suffix')
    normalized_code = requested_code.split('.')[0] if requested_code else None
    route_configuration = None
    if resolve_daily_route and published_daily_reader is None and published_daily_result is None:
        route_configuration = daily_route_configuration()
        published_daily_reader = routed_daily_readers(route_configuration, [requested_code], trade_date, trade_date).get(requested_code)
    if published_valuation_reader is not None and (not requested_code or not trade_date):
        raise ValueError('Published valuation evidence requires an explicit stock code and trade date')
    if published_main_order_flow_reader is not None and (not requested_code or not trade_date):
        raise ValueError('Published main order flow evidence requires an explicit stock code and trade date')
    conn = get_conn()
    try:
        if published_daily_reader is not None:
            if not stock_code:
                raise ValueError('Published daily evidence requires an explicit stock code')
            published_daily_result = published_daily_reader(symbol=requested_code,
                start_date=trade_date, end_date=trade_date, limit=1)
        latest = ((published_daily_result or {}).get('data') or {}).get('latest_date')
        resolved_date = (_normalise_date(trade_date) if trade_date
                         else latest if published_daily_result is not None else _latest_date(conn, route_configuration))
        if not resolved_date:
            return {
                "trade_date": "",
                "stock_code": normalized_code,
                "status": "unavailable",
                "available_layer_count": 0,
                "layer_count": 0,
                "stock_count": 0,
                "total_mapped_count": 1 if stock_code else 0,
                "complete_stock_count": 0,
                "coverage_pct": 0.0,
                "truncated": False,
                "layers": [],
                "facts": {},
                "incomplete_layers": [layer["key"] for layer in _STOCK_LAYERS],
                "source_policy": "事实表暂无交易日记录，暂不能判断关联个股覆盖。",
            }
        stock_layers = []
        for layer in _STOCK_LAYERS:
            if layer['key'] == 'stock_daily' and published_daily_result is not None:
                payload = _published_daily_layer(published_daily_result, resolved_date, normalized_code)
            elif layer['key'] == 'valuation' and published_valuation_reader is not None:
                observation = published_valuation_reader(requested_code, resolved_date)
                payload = _published_valuation_layer(observation, resolved_date, normalized_code)
            else:
                payload = _stock_layer(conn, layer, resolved_date, normalized_code, stock_limit)
            stock_layers.append(payload)
        if published_main_order_flow_reader is not None:
            observation = published_main_order_flow_reader(requested_code, resolved_date)
            stock_layers.append(_published_main_order_flow_layer(observation, resolved_date, normalized_code))
        market_layers = _market_layer(conn, resolved_date)
        corporate = _corporate_actions(conn, resolved_date, normalized_code)
        layers = [*stock_layers, corporate, *market_layers]
        incomplete = [item["key"] for item in layers if item["status"] not in {"passed", "not_applicable"}]
        source_policy = '按交易日归属读取已存事实及指定发布版本；交易日不等于披露时刻，历史可知性需独立依据；稀疏事件另列适用状态。'
        if published_valuation_reader is not None:
            source_policy += '当前修订估值仅支持事后描述，披露与生效时刻未知，不作为严格历史时点证据。'
        if published_main_order_flow_reader is not None:
            source_policy += '主力及大单净流入独立于旧全档净额，仅支持固定发布版事后描述，无严格历史时点依据。'
        return {
            "trade_date": resolved_date,
            "stock_code": normalized_code,
            "status": "partial" if incomplete else "passed",
            "available_layer_count": sum(item["status"] in {"passed", "not_applicable"} for item in layers),
            "layer_count": len(layers),
            "incomplete_layers": incomplete,
            "facts": {item["key"]: item for item in layers},
            "source_policy": source_policy,
        }
    finally:
        conn.close()


def _coverage_rows(
    conn: sqlite3.Connection,
    layer: dict[str, Any],
    trade_date: str,
    stock_codes: list[str],
    route_configuration,
) -> dict[str, dict[str, Any]]:
    routed = (routed_daily_readers(route_configuration, stock_codes, trade_date, trade_date)
              if layer['key'] == 'stock_daily' else {})
    remaining = [code for code in stock_codes if code not in routed]
    result = _stored_coverage_rows(conn, layer, trade_date, remaining)
    for code, reader in routed.items():
        response = reader(symbol=code, start_date=trade_date, end_date=trade_date, limit=1)
        selected = _published_daily_layer(response, trade_date, code)
        if selected['rows']:
            result[code] = {**selected['rows'][0], 'source_id': 'qdc/local', 'quality_status': selected['status']}
    return result


def _stored_coverage_rows(conn, layer, trade_date, stock_codes):
    if not stock_codes:
        return {}
    placeholders = ",".join("?" for _ in stock_codes)
    fields = ",".join(dict.fromkeys((layer["code_column"], *layer["required_fields"], "source_id", "quality_status")))
    rows = conn.execute(
        f"SELECT {fields} FROM {layer['table']} "
        f"WHERE {layer['date_column']}=? AND {layer['code_column']} IN ({placeholders}) "
        "ORDER BY CASE quality_status WHEN 'passed' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END",
        [trade_date, *stock_codes],
    ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        code = normalize_stock_code(item.get(layer["code_column"]))
        if code and code not in result:
            result[code] = item
    return result


def _build_fact_coverage_summary(
    *,
    trade_date: str,
    stock_codes: list[str],
    rows_by_layer: dict[str, dict[str, dict[str, Any]]],
    total_mapped_count: int,
    truncated: bool,
) -> dict[str, Any]:
    layer_summaries: list[dict[str, Any]] = []
    complete_by_code: dict[str, bool] = {code: True for code in stock_codes}
    for layer in _STOCK_LAYERS:
        rows = rows_by_layer.get(layer["key"], {})
        covered_codes: list[str] = []
        partial_codes: list[str] = []
        missing_codes: list[str] = []
        source_ids: set[str] = set()
        for code in stock_codes:
            row = rows.get(code)
            if row is None:
                missing_codes.append(code)
                complete_by_code[code] = False
                continue
            source_id = str(row.get("source_id") or "").strip()
            if source_id:
                source_ids.add(source_id)
            missing_fields = [field for field in layer["required_fields"] if row.get(field) is None]
            if missing_fields:
                partial_codes.append(code)
                complete_by_code[code] = False
            else:
                covered_codes.append(code)
                if str(row.get("quality_status") or "unknown") != "passed":
                    partial_codes.append(code)
                    complete_by_code[code] = False
        covered_count = len(covered_codes)
        observed_count = len(rows)
        if covered_count == 0:
            status = "missing"
        elif covered_count < len(stock_codes) or partial_codes:
            status = "partial"
        else:
            status = "passed"
        layer_summaries.append(
            {
                "key": layer["key"],
                "label": layer["label"],
                "status": status,
                "required_fields": list(layer["required_fields"]),
                "stock_count": len(stock_codes),
                "observed_stock_count": observed_count,
                "covered_stock_count": covered_count,
                "coverage_pct": round((covered_count / len(stock_codes)) * 100, 2) if stock_codes else 0.0,
                "missing_stock_codes": missing_codes[:20],
                "partial_stock_codes": partial_codes[:20],
                "source_ids": sorted(source_ids),
            }
        )
    complete_count = sum(complete_by_code.values())
    statuses = {item["status"] for item in layer_summaries}
    status = "not_applicable" if not stock_codes else "passed" if statuses == {"passed"} else "partial" if statuses - {"missing"} else "missing"
    return {
        "trade_date": trade_date,
        "status": status,
        "stock_count": len(stock_codes),
        "total_mapped_count": total_mapped_count,
        "complete_stock_count": complete_count,
        "coverage_pct": round((complete_count / len(stock_codes)) * 100, 2) if stock_codes else 0.0,
        "truncated": truncated,
        "layers": layer_summaries,
        "incomplete_layers": [item["key"] for item in layer_summaries if item["status"] != "passed"],
        "source_policy": "只统计指定事实日已经落库且必需字段完整的关联个股；不使用当前值补造历史，也不改变评分。",
    }


def get_fact_coverage_summary(
    *,
    trade_date: str | None = None,
    stock_codes: list[str] | None = None,
    max_codes: int = 100,
) -> dict[str, Any]:
    """Summarize fact-layer coverage for a mapped stock set without scoring it."""
    conn = get_conn()
    try:
        route_configuration = daily_route_configuration()
        try:
            resolved_date = _normalise_date(trade_date) if trade_date else _latest_date(conn, route_configuration)
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            return {
                "trade_date": _normalise_date(trade_date) if trade_date else "",
                "status": "unavailable",
                "stock_count": 0,
                "total_mapped_count": len(stock_codes or []),
                "complete_stock_count": 0,
                "coverage_pct": 0.0,
                "truncated": False,
                "layers": [],
                "incomplete_layers": [layer["key"] for layer in _STOCK_LAYERS],
                "source_policy": "事实表尚未初始化，暂不能判断关联个股覆盖。",
            }
        if not resolved_date:
            raise ValueError("No trade date is available")
        normalized = list(dict.fromkeys(normalize_stock_code(code) for code in (stock_codes or []) if normalize_stock_code(code)))
        total_mapped_count = len(normalized)
        limit = max(0, min(int(max_codes), 500))
        selected_codes = normalized[:limit] if limit else []
        try:
            rows_by_layer = {
                layer["key"]: _coverage_rows(conn, layer, resolved_date, selected_codes, route_configuration)
                for layer in _STOCK_LAYERS
            }
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise
            return {
                "trade_date": resolved_date,
                "status": "unavailable",
                "stock_count": len(selected_codes),
                "total_mapped_count": total_mapped_count,
                "complete_stock_count": 0,
                "coverage_pct": 0.0,
                "truncated": len(selected_codes) < total_mapped_count,
                "layers": [],
                "incomplete_layers": [layer["key"] for layer in _STOCK_LAYERS],
                "source_policy": "事实表尚未初始化，暂不能判断关联个股覆盖。",
            }
        return _build_fact_coverage_summary(
            trade_date=resolved_date,
            stock_codes=selected_codes,
            rows_by_layer=rows_by_layer,
            total_mapped_count=total_mapped_count,
            truncated=len(selected_codes) < total_mapped_count,
        )
    finally:
        conn.close()


__all__ = ["get_fact_evidence", "get_fact_coverage_summary"]
