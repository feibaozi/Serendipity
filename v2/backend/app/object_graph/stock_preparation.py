"""Prepare company endpoints only from exact security records and supplied materials."""
import re

from pydantic import ValidationError

from app.db.connection import get_conn, get_market_db_path
from app.domains.catalog import load_domain_chain
from app.llm.prompts import get_prompt_contract
from app.object_graph import building
from app.object_graph.creation import StockProfileInput
from app.object_graph.models import ObjectDraft
from app.object_graph.profiles import digest, now
from app.object_graph.repository import create_object, json_value
from app.object_graph.repository import object_row
from app.object_graph.identity import identity_fingerprint
from app.object_graph.service import domain_context


def mapped_tickers(nodes):
    return sorted({ticker for node in nodes for ticker in node['raw_node'].get('a_share_tickers', [])})


def stock_identity(symbol):
    if not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', symbol):
        raise ValueError('stock_record_symbol_invalid')
    code, exchange = symbol.split('.')
    return {'registry': {'SH': 'sse', 'SZ': 'szse', 'BJ': 'bse'}[exchange],
            'registry_id': code, 'jurisdiction': 'cn'}


def _qdc_stock_record(ticker):
    market_db = get_market_db_path(configured_only=True)
    if market_db is None:
        return None
    from app.platform_data.market_store import connect_ro

    code = ticker.split('.')[0]
    conn = connect_ro(market_db)
    try:
        rows = conn.execute(
            """
            SELECT instrument_id, code6, market, name, listing_date, status, is_a_share, publication_id
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
                WHERE code6=?
            ) WHERE rn = 1 AND is_a_share = 1
            ORDER BY instrument_id
            """,
            (code,),
        ).fetchall()
    finally:
        conn.close()
    if len(rows) != 1:
        raise ValueError('stock_record_missing_or_ambiguous')
    row = dict(rows[0])
    mkt = str(row.get('market') or '').upper()
    if mkt not in {'SH', 'SZ', 'BJ'}:
        raise ValueError('stock_record_symbol_invalid')
    symbol = f"{row['code6']}.{mkt}"
    if '.' in ticker and ticker != symbol:
        raise ValueError('stock_record_symbol_mismatch')
    name = str(row.get('name') or '').strip()
    if not name:
        raise ValueError('stock_record_name_missing_or_ambiguous')
    expected_exchange = {'SH': 'SSE', 'SZ': 'SZSE', 'BJ': 'BSE'}[mkt]
    normalized = {
        'stock_code': str(row['code6']),
        'ts_code': symbol,
        'stock_name': name,
        'exchange': expected_exchange,
        'list_date': row.get('listing_date'),
        'instrument_id': row['instrument_id'],
        'publication_id': row['publication_id'],
        'source_id': 'qdc/instrument_identity',
    }
    return symbol, [normalized]


def stock_record(conn, ticker):
    if not isinstance(ticker, str) or not re.fullmatch(r'\d{6}(?:\.(?:SH|SZ|BJ))?', ticker):
        raise ValueError('stock_mapping_symbol_invalid')
    qdc_hit = _qdc_stock_record(ticker)
    if qdc_hit is not None:
        return qdc_hit
    code = ticker.split('.')[0]
    rows = [dict(row) for row in conn.execute('SELECT * FROM stock_basic_v2 WHERE stock_code=? ORDER BY source_id', (code,))]
    symbols = {row['ts_code'] for row in rows}
    if len(symbols) != 1 or not rows:
        raise ValueError('stock_record_missing_or_ambiguous')
    symbol = next(iter(symbols))
    if not isinstance(symbol, str) or not re.fullmatch(re.escape(code) + r'\.(SH|SZ|BJ)', symbol):
        raise ValueError('stock_record_symbol_invalid')
    if '.' in ticker and ticker != symbol:
        raise ValueError('stock_record_symbol_mismatch')
    names = {row['stock_name'] for row in rows}
    if len(names) != 1 or not next(iter(names)) or not str(next(iter(names))).strip():
        raise ValueError('stock_record_name_missing_or_ambiguous')
    expected_exchange = {'SH': 'SSE', 'SZ': 'SZSE', 'BJ': 'BSE'}[symbol[-2:]]
    if any(row.get('exchange') and row['exchange'] != expected_exchange for row in rows):
        raise ValueError('stock_record_exchange_mismatch')
    return symbol, rows


def prepare_domain_stocks(domain_id, *, expected_config_hash):
    nodes, fingerprint = domain_context(domain_id)
    if fingerprint != expected_config_hash:
        raise ValueError('configuration_changed')
    supplied = load_domain_chain(domain_id).get('stock_profiles', [])
    if not isinstance(supplied, list):
        return {'status': 'partial', 'results': [], 'llm_calls': 0,
                'diagnostics': [{'stage': 'stocks', 'code': 'stock_profiles_invalid'}]}
    materials, diagnostics = {}, []
    for source_index, item in enumerate(supplied):
        try:
            profile = StockProfileInput.model_validate(item)
            if profile.symbol in materials:
                raise ValueError('stock_profile_duplicate')
            materials[profile.symbol] = (source_index, profile)
        except (ValidationError, ValueError):
            diagnostics.append({'stage': 'stocks', 'code': 'stock_profile_invalid_or_duplicate'})
    tickers = list(mapped_tickers(nodes))

    def _process_one_ticker(ticker):
        try:
            conn = get_conn()
            try:
                symbol, records = stock_record(conn, ticker)
            finally:
                conn.close()
            if symbol not in materials:
                raise ValueError('stock_profile_materials_missing')
            source_index, profile = materials[symbol]
            record_hash = digest(stock_identity(symbol))

            def current():
                if domain_context(domain_id)[1] != fingerprint:
                    raise ValueError('configuration_changed')
                conn = get_conn()
                try:
                    if digest(stock_identity(stock_record(conn, ticker)[0])) != record_hash:
                        raise ValueError('stock_record_changed')
                finally:
                    conn.close()

            current()
            code, exchange = symbol.split('.')
            draft = ObjectDraft(kind='organization', name=records[0]['stock_name'],
                definition=f'Listed company identified by {symbol}',
                identity=stock_identity(symbol),
                evidence=[{'source_kind': 'registry',
                           'source_ref': (
                               f"qdc/instrument_identity/{row['stock_code']}"
                               if str(row.get('source_id') or '') == 'qdc/instrument_identity'
                               else 'stock_basic_v2/' + row['stock_code'] + '/' + row['source_id']
                           ),
                           'statement': json_value(row)} for row in records])
            conn = get_conn()
            try:
                obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE identity_hash=?',
                                             (identity_fingerprint(draft),)).fetchone())
            finally:
                conn.close()
            # Refreshing source observations does not mutate an accepted identity.
            if obj is None:
                obj = create_object(draft)['object']
            packet = {'identity': {k: obj[k] for k in ('object_id', 'kind', 'name', 'definition', 'identity')},
                      'segments': {f'S{i + 1}': {'text': text, 'source_kind': 'domain_config',
                          'source_ref': f'config/chains/{domain_id}.json#/stock_profiles/{source_index}/profile_materials/{i}'}
                          for i, text in enumerate(profile.profile_materials)}, 'observed_at': now()}
            contract = get_prompt_contract(building.TASK)
            if len(json_value(packet)) > contract.max_text_chars:
                raise ValueError('stock_profile_material_budget_exceeded')
            input_hash = digest([{k: packet[k] for k in ('identity', 'segments')}, record_hash,
                                 contract.prompt_version, contract.schema_version])
            result = building.build_prepared_profile(packet, input_hash, check_current=current)
            item_res = {'symbol': symbol, **result}
            diag = (
                {'stage': 'stocks', 'symbol': symbol, 'code': result.get('error') or result.get('reason')}
                if result['status'] != 'passed'
                else None
            )
            return item_res, diag
        except (ValueError, LookupError) as exc:
            return None, {'stage': 'stocks', 'symbol': ticker, 'code': str(exc)}

    results = []
    worker_count = max(1, min(16, len(tickers))) if tickers else 1
    if worker_count <= 1:
        outcomes = [_process_one_ticker(t) for t in tickers]
    else:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix='obj-stock') as pool:
            outcomes = list(pool.map(_process_one_ticker, tickers))
    for item_res, diag in outcomes:
        if item_res is not None:
            results.append(item_res)
        if diag is not None:
            diagnostics.append(diag)
    return {'status': 'partial' if diagnostics else 'passed', 'results': results,
            'llm_calls': sum(r['llm_calls'] for r in results), 'diagnostics': diagnostics}
