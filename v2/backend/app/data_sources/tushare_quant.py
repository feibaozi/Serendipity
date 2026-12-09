"""Strict quantitative reads with whole-request market-provider failover."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import sleep
from typing import Any

import pandas as pd
import requests

from app.data_sources.tushare_relay_client import (
    NON_RETRYABLE_503_ERRORS, TushareRelayError,
)
from app.data_sources.tushare_client import tushare_routes, request_tushare_page, redact_tushare_error
from app.data_sources.relay_quant_checkpoint import checkpoint_path, load_pages, store_pages


QUANT_ENDPOINTS = frozenset({
    'daily', 'daily_basic', 'adj_factor', 'stock_basic', 'trade_cal',
    'stock_st', 'suspend_d', 'namechange', 'moneyflow', 'index_daily', 'limit_list_d',
})


def quant_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Keep the actual transport receipt when consumers persist raw records."""
    source = {key: frame.attrs[key] for key in ('source_id', 'transport') if key in frame.attrs}
    return [{**row, '_source': source} for row in frame.to_dict('records')] if source else frame.to_dict('records')


def _body(response) -> dict[str, Any]:
    status = response.status_code
    if not 200 <= status < 300:
        kind = 'rate_limit' if status == 429 else 'permission' if status in (401, 403) else 'http_error'
        if status == 503:
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if isinstance(payload, dict) and payload.get('error') in NON_RETRYABLE_503_ERRORS:
                kind = 'configuration'
        raise TushareRelayError(f'HTTP {status}', kind=kind, retry_after=response.headers.get('Retry-After'))
    try:
        body = response.json()
    except ValueError:
        raise TushareRelayError('invalid JSON', kind='invalid_response') from None
    if not isinstance(body, dict) or 'code' not in body:
        raise TushareRelayError('invalid envelope', kind='invalid_response')
    code = body['code']
    if code not in (0, '0') or body.get('ok') is False:
        kind = 'rate_limit' if str(code) in ('40203', '429') else 'provider'
        raise TushareRelayError(f'provider code={code}', kind=kind, retry_after=response.headers.get('Retry-After'))
    return body


def _read_page(session, api_name, cfg, query, requested_fields, page_size, offset):
    for attempt in range(1, 4):
        response = None
        try:
            response = request_tushare_page(api_name, route=cfg, session=session,
                params={**query, 'limit': page_size, 'offset': offset}, fields=','.join(requested_fields))
            with response:
                body = _body(response)
            return {'body': body, 'offset': offset, 'attempts': attempt,
                'request_id': response.headers.get('X-Request-ID'), 'cache': response.headers.get('X-Cache')}
        except requests.RequestException as exc:
            error = TushareRelayError(type(exc).__name__, kind='network')
            retryable = isinstance(exc, (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError)) and not isinstance(exc, requests.exceptions.SSLError)
        except TushareRelayError as exc:
            error = exc
            retryable = exc.kind == 'rate_limit' or (
                exc.kind == 'http_error' and response is not None and response.status_code in (502, 503, 504))
        delay = float(attempt)
        if error.retry_after:
            try:
                delay = max(delay, float(error.retry_after))
            except ValueError:
                try:
                    wait_until = parsedate_to_datetime(error.retry_after)
                    delay = max(delay, (wait_until - datetime.now(timezone.utc)).total_seconds())
                except (ValueError, TypeError, OverflowError):
                    pass
        if not retryable or attempt == 3 or delay > 30:
            raise TushareRelayError(f'Market {api_name} offset={offset} attempts={attempt}: {error}',
                kind=error.kind, retry_after=error.retry_after) from None
        sleep(delay)


def _query_quant_route(
    api_name: str, *, params: dict[str, Any], fields: str,
    route: dict[str, Any],
    page_size: int = 500, max_pages: int = 100,
    identity_fields: tuple[str, ...] = (),
) -> pd.DataFrame:
    """Read to an explicit empty page; failures never return a partial frame.

    Retry only the failed page, at most twice. Historical partial pages may
    resume within 30 minutes; live directories must restart. Never return a
    partial frame or switch providers. A short page is not proof of completion.
    """
    if api_name not in QUANT_ENDPOINTS:
        raise ValueError(f'Unsupported quantitative endpoint: {api_name}')
    if not 1 <= page_size <= 5000 or not 1 <= max_pages <= 1000:
        raise ValueError('Invalid quantitative pagination bounds')
    requested_fields = [field.strip() for field in fields.split(',') if field.strip()]
    if not requested_fields or len(set(requested_fields)) != len(requested_fields):
        raise ValueError('Explicit unique fields are required')
    query = {k:v for k,v in params.items() if v is not None}
    if any(k in query for k in ('fields', 'limit', 'offset')):
        raise ValueError('Pagination and fields must use explicit arguments')
    if not query:
        raise ValueError('A business scope is required')
    if not set(identity_fields).issubset(requested_fields):
        raise ValueError('Identity fields must be included in requested fields')
    cfg = route
    key = str(cfg['api_key'])
    if not key:
        raise TushareRelayError('Market route credential is not configured', kind='configuration')
    rows: list[dict[str, Any]] = []
    signatures: set[str] = set()
    identities: set[tuple[Any, ...]] = set()
    receipts: list[dict[str, Any]] = []
    offset = 0
    checkpoint = checkpoint_path(api_name, query, cfg, fields=requested_fields,
        page_size=page_size, max_pages=max_pages, identity_fields=identity_fields)
    started, saved_pages = load_pages(checkpoint)
    resumed_pages = len(saved_pages)
    session = requests.Session()
    session.trust_env = False
    try:
        for page in range(max_pages):
            packet = saved_pages[page] if page < resumed_pages else _read_page(
                session, api_name, cfg, query, requested_fields, page_size, offset)
            if not isinstance(packet, dict) or packet.get('offset') != offset:
                raise TushareRelayError('Relay checkpoint offset invalid', kind='pagination')
            body = packet.get('body')
            if not isinstance(body, dict) or body.get('code') not in (0, '0') or body.get('ok') is False:
                raise TushareRelayError('Relay checkpoint envelope invalid', kind='invalid_response')
            data = body.get('data')
            if not isinstance(data, dict):
                raise TushareRelayError('Relay invalid data', kind='invalid_response')
            columns, items = data.get('fields'), data.get('items')
            if (not isinstance(columns, list) or not all(isinstance(c, str) for c in columns)
                    or len(set(columns)) != len(columns) or not isinstance(items, list)
                    or any(not isinstance(row, list) or len(row) != len(columns) for row in items)):
                raise TushareRelayError('Relay invalid fields/items', kind='invalid_response')
            receipts.append({'offset': offset, 'rows': len(items),
                'request_id': packet.get('request_id'), 'cache': packet.get('cache'),
                'attempts': packet.get('attempts'), 'resumed': page < resumed_pages})
            if not items:
                if checkpoint is not None:
                    checkpoint.unlink(missing_ok=True)
                result = pd.DataFrame(rows, columns=requested_fields)
                result.attrs = {'source_id': f"{cfg['source']}/{api_name}",
                                'transport': 'gateway_get_v1' if cfg['protocol'] == 'get' else 'tushare_post_v1',
                                'pagination_complete': True, 'pages': receipts, 'resumed_pages': resumed_pages}
                return result
            if len(items) > page_size or not set(requested_fields).issubset(columns):
                raise TushareRelayError('Relay page size/field contract failed', kind='invalid_response')
            digest = hashlib.sha256(json.dumps([columns, items], sort_keys=True).encode()).hexdigest()
            if digest in signatures:
                raise TushareRelayError('Relay repeated page', kind='pagination')
            signatures.add(digest)
            records = [dict(zip(columns, row)) for row in items]
            for record in records:
                if identity_fields:
                    identity = tuple(record[k] for k in identity_fields)
                    if any(value is None or value == '' for value in identity) or identity in identities:
                        raise TushareRelayError('Relay missing or repeated row identity', kind='pagination')
                    identities.add(identity)
                rows.append({k: record[k] for k in requested_fields})
            offset += len(items)
            if page >= resumed_pages:
                saved_pages.append({**packet, 'body': {
                    'code': 0, 'data': {'fields': columns, 'items': items},
                }})
                store_pages(checkpoint, started, saved_pages)
        raise TushareRelayError(f'Relay page cap reached: {max_pages}', kind='pagination')
    except TushareRelayError as exc:
        if checkpoint is not None and exc.kind not in ('network', 'rate_limit', 'http_error'):
            checkpoint.unlink(missing_ok=True)
        raise
    finally:
        session.close()


def query_quant_df(
    api_name: str, *, params: dict[str, Any], fields: str,
    page_size: int = 500, max_pages: int = 100,
    identity_fields: tuple[str, ...] = (),
) -> pd.DataFrame:
    """Try each configured provider from offset zero; never combine providers."""
    routes = tushare_routes()
    if not routes:
        raise TushareRelayError('No Tushare market route is configured', kind='configuration')
    errors = []
    last_kind = 'source_failure'
    for route in routes:
        try:
            result = _query_quant_route(api_name, params=params, fields=fields, route=route,
                page_size=page_size, max_pages=max_pages, identity_fields=identity_fields)
            result.attrs['route_failures'] = list(errors)
            return result
        except TushareRelayError as exc:
            last_kind = exc.kind
            errors.append(f"{route['source']}: {redact_tushare_error(exc)}")
    raise TushareRelayError('; '.join(errors)[:1500], kind=last_kind)
