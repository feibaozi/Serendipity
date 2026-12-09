"""Read-only projection of frozen canonical results; no inference or score writes."""
import json
import re

from app.db.connection import get_market_db_path
from app.news_policy.driver_repository import list_impacts
from app.news_policy.market_drivers import published_instant
from app.news_policy.navigation_views import bound_node_view, object_view
from app.object_graph.service import domain_context, is_structural_group, node_context
from app.news_policy.navigation import VERSION
from app.platform_data.news_import import EOD_RESEARCH_NOTICE


def _resolve_stock_symbol_for_projection(conn, target_id):
    if get_market_db_path(configured_only=True) is not None:
        from app.object_graph.stock_preparation import stock_record

        try:
            symbol, _ = stock_record(conn, target_id)
            return symbol
        except ValueError:
            return None
    symbols = {row[0] for row in conn.execute(
        'SELECT ts_code FROM stock_basic_v2 WHERE stock_code=? AND ts_code IS NOT NULL', (target_id,))
        if re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', row[0]) and row[0].split('.')[0] == target_id}
    return next(iter(symbols)) if len(symbols) == 1 else None


def target_impacts(conn, *, target_type, target_id, as_of, domain_id=None, intraday_strict=False):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    bindings, objects, unresolved = [], {}, []
    if target_type in {'domain', 'theme', 'chain_node'}:
        if target_type == 'domain':
            domain_id = target_id
            nodes, fingerprint = domain_context(domain_id)
        else:
            if not domain_id:
                raise ValueError('domain_id_required')
            node, fingerprint = node_context(domain_id, target_id)
            nodes = [node]
        for node in nodes:
            view = bound_node_view(conn, domain_id, node['node_id'], config_hash=fingerprint, as_of=as_of, intraday_strict=intraday_strict)
            if view['status']=='unbound' and is_structural_group(node['raw_node'].get('object_identity')):
                view['status']='structural_null'
            bindings.append({key: value for key, value in view.items() if key != 'object_view'})
            if view['status']=='structural_null':
                continue
            if view['status'] != 'bound':
                unresolved.append({'domain_id': domain_id, 'node_id': node['node_id'], 'status': view['status']})
                continue
            objects.setdefault(view['object_id'], view['object_view'])
    elif target_type == 'stock':
        # A ticker is not an industry mapping or a company-name similarity match.
        if re.fullmatch(r'\d{6}', target_id):
            resolved = _resolve_stock_symbol_for_projection(conn, target_id)
            if not resolved:
                return {'target_type': target_type, 'target_id': target_id, 'domain_id': None,
                        'as_of': as_of.isoformat(), 'status': 'partial', 'objects': [], 'bindings': [],
                        'unresolved': [{'symbol': target_id, 'status': 'security_identity_unavailable'}],
                        'object_count': 0, 'relation_count': 0, 'navigation_contract': VERSION,
                        'has_eod_only_items': False, 'time_scope_notice': None,
                        'formal_score_impact': False, 'llm_calls': 0, 'writes_performed': False}
            target_id = resolved
        if not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', target_id):
            raise ValueError('exchange_qualified_stock_symbol_required')
        code, exchange = target_id.casefold().split('.')
        registry = {'sh': 'sse', 'sz': 'szse', 'bj': 'bse'}[exchange]
        matches = []
        for row in conn.execute("SELECT object_id,kind,identity_json,created_at FROM standard_object_v2 "
                                "WHERE kind IN ('organization','financial_asset')"):
            if published_instant(row['created_at']) > as_of:
                continue
            identity = json.loads(row['identity_json'])
            if row['kind'] == 'organization':
                match = (identity.get('registry') == registry and identity.get('registry_id') == code
                         and identity.get('jurisdiction') == 'cn')
            else:
                match = (identity.get('market') == registry and identity.get('instrument_type') == 'stock'
                         and identity.get('instrument_code') == code and identity.get('currency') == 'cny')
            if match:
                matches.append(row['object_id'])
        if len(matches) > 1:
            raise ValueError('ambiguous_stock_standard_identity')
        for object_id in matches:
            objects[object_id] = object_view(conn, object_id, as_of=as_of, intraday_strict=intraday_strict)
        if not matches:
            unresolved.append({'symbol': target_id, 'status': 'unbound'})
    else:
        raise ValueError('unsupported_text_target_type')
    for object_id, view in objects.items():
        row = conn.execute('SELECT name FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone()
        view['object_name'] = row['name']
    has_eod_only = any(
        item.get('intraday_usable') is False
        for view in objects.values()
        for item in view.get('items', [])
    )
    return {'target_type': target_type, 'target_id': target_id, 'domain_id': domain_id,
            'as_of': as_of.isoformat(), 'status': 'partial' if unresolved else 'ready',
            'objects': list(objects.values()), 'bindings': bindings, 'unresolved': unresolved,
            'object_count': len(objects), 'relation_count': sum(len(v['items']) for v in objects.values()),
            'navigation_contract': VERSION, 'intraday_strict': bool(intraday_strict),
            'has_eod_only_items': has_eod_only,
            'time_scope_notice': EOD_RESEARCH_NOTICE if has_eod_only else None,
            'formal_score_impact': False,
            'llm_calls': 0, 'writes_performed': False}


def shared_impacts(conn, *, as_of, market='CN_A'):
    return {'market': market, 'as_of': as_of.isoformat(),
            'impacts': list_impacts(conn, market=market, as_of=as_of),
            'numeric_evaluation': 'not_applicable', 'formal_score_impact': False,
            'llm_calls': 0, 'writes_performed': False}


def brief_impacts(conn, *, as_of, domain_id=None, intraday_strict=False):
    domains = [domain_id] if domain_id else [r[0] for r in conn.execute(
        'SELECT DISTINCT domain_id FROM domain_node_binding_v2 ORDER BY domain_id')]
    objects, unresolved = {}, []
    for domain in domains:
        try:
            result = target_impacts(conn, target_type='domain', target_id=domain, as_of=as_of, intraday_strict=intraday_strict)
        except FileNotFoundError as exc:
            unresolved.append({'domain_id': domain, 'status': 'unavailable', 'error': str(exc)})
            continue
        unresolved.extend(result['unresolved'])
        for view in result['objects']:
            objects.setdefault(view['object_id'], view)
    has_eod_only = any(
        item.get('intraday_usable') is False
        for view in objects.values()
        for item in view.get('items', [])
    )
    return {'version': 'daily_brief_standard_impacts_v1', 'as_of': as_of.isoformat(),
            'status': 'partial' if unresolved else 'ready', 'objects': list(objects.values()),
            'object_count': len(objects), 'unresolved': unresolved,
            'shared': shared_impacts(conn, as_of=as_of),
            'navigation_contract': VERSION,
            'intraday_strict': bool(intraday_strict),
            'has_eod_only_items': has_eod_only,
            'time_scope_notice': EOD_RESEARCH_NOTICE if has_eod_only else None,
            'policy': {'llm_calls': 0, 'formal_score_adjustment': False,
                       'cross_object_aggregation': False, 'propagation_mode': 'explicit_binding_only',
                       'source_tables': ['news_navigation_pair_v2', 'news_navigation_job_v2',
                                         'domain_node_binding_v2', 'market_driver_reading_v2']}}
