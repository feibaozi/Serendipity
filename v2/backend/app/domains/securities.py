"""Bind generated security identifiers; never infer a company's business identity."""
from copy import deepcopy
from contextlib import closing
import re
import sqlite3

from app.object_graph.stock_preparation import stock_record


def bind_generated_securities(chain):
    from app.db.connection import get_market_db_path, get_v2_db_path

    result = deepcopy(chain)
    nodes = [node for layer in result.get('layers', []) if isinstance(layer, dict)
             for node in layer.get('nodes', []) if isinstance(node, dict)]
    if not any(node.get('a_share_tickers') for node in nodes):
        return result
    symbols = {}
    use_qdc = get_market_db_path(configured_only=True) is not None
    try:
        conn_ctx = closing(sqlite3.connect(':memory:')) if use_qdc else closing(
            sqlite3.connect(get_v2_db_path().resolve().as_uri() + '?mode=ro', uri=True)
        )
        with conn_ctx as conn:
            conn.row_factory = sqlite3.Row
            for node in nodes:
                codes = node.get('a_share_tickers') or []
                stocks = node.get('stocks') or {}
                if not isinstance(stocks, dict):
                    raise ValueError('stock_binding_stocks_invalid')
                names = stocks.get('a_share') or []
                if not isinstance(codes, list) or not isinstance(names, list):
                    raise ValueError('stock_binding_arrays_required')
                if len(codes) != len(names):
                    raise ValueError('stock_binding_pair_length_invalid')
                for code, name in zip(codes, names):
                    if not isinstance(code, str) or not re.fullmatch(r'\d{6}', code):
                        raise ValueError('stock_binding_code_invalid')
                    symbol, rows = stock_record(conn, code)
                    if name != rows[0]['stock_name']:
                        raise ValueError(f'stock_binding_name_mismatch: {code}, expected={rows[0]["stock_name"]}, actual={name}')
                    symbols[code] = symbol
            profiles = result.get('stock_profiles', [])
            if not isinstance(profiles, list):
                raise ValueError('stock_binding_profiles_invalid')
            for profile in profiles:
                if not isinstance(profile, dict):
                    raise ValueError('stock_binding_profile_invalid')
                symbol = profile.get('symbol')
                if not isinstance(symbol, str) or not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', symbol):
                    raise ValueError('stock_binding_profile_symbol_invalid')
                code = symbol.split('.')[0]
                if code not in symbols:
                    raise ValueError('stock_binding_unmapped_profile')
                # Only the exchange suffix is program-owned. Never move material to another company.
                profile['symbol'] = symbols[code]
    except sqlite3.Error:
        raise ValueError('stock_binding_registry_unavailable') from None
    return result


def generation_security_candidates(chain):
    """Read only exact names requested by this draft, never export the whole registry."""
    from app.db.connection import get_market_db_path, get_v2_db_path

    names = {name for layer in chain.get('layers', []) if isinstance(layer, dict)
             for node in layer.get('nodes', []) if isinstance(node, dict)
             for name in (node.get('stocks') if isinstance(node.get('stocks'), dict) else {}).get('a_share', [])
             if isinstance(name, str)}
    candidates = {}
    market_db = get_market_db_path(configured_only=True)
    try:
        if market_db is not None:
            from app.platform_data.market_store import connect_ro

            with closing(connect_ro(market_db)) as qconn:
                for name in sorted(names):
                    rows = qconn.execute(
                        """
                        SELECT code6 FROM (
                            SELECT code6, name, is_a_share,
                                   ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                            FROM instrument_identity
                        ) WHERE rn = 1 AND is_a_share = 1 AND name = ?
                        """,
                        (name,),
                    ).fetchall()
                    codes = {str(r[0]) for r in rows}
                    if len(codes) != 1:
                        continue
                    try:
                        symbol, rec = stock_record(None, codes.pop())
                    except ValueError:
                        continue
                    candidates[symbol] = {'symbol': symbol, 'name': rec[0]['stock_name']}
            return list(candidates.values())
        with closing(sqlite3.connect(get_v2_db_path().resolve().as_uri() + '?mode=ro', uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            for name in sorted(names):
                codes = {row[0] for row in conn.execute(
                    'SELECT stock_code FROM stock_basic_v2 WHERE stock_name=?', (name,))}
                if len(codes) != 1:
                    continue
                try:
                    symbol, rows = stock_record(conn, codes.pop())
                except ValueError:
                    continue
                candidates[symbol] = {'symbol': symbol, 'name': rows[0]['stock_name']}
    except sqlite3.Error:
        raise ValueError('stock_binding_registry_unavailable') from None
    return list(candidates.values())
