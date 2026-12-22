"""Finish saved domains against one coherent, current global publication scope."""
import json
import numpy as np
from app.db.connection import get_conn
from app.news_policy.embeddings import MODEL_REVISION
from app.news_policy.screening_store import _transaction
from app.object_graph.market_drivers import load_catalog, load_required_driver_ids, register_catalog
from app.object_graph.network import (NetworkPublication, _bindings, _profile, publish_network,
                                      read_network, validate_current, validate_indexes)
from app.object_graph.relations import propose_relations
from app.object_graph.repository import json_value
from app.object_graph.service import domain_context, get_domain_binding_status
from app.object_graph.stock_preparation import mapped_tickers, prepare_domain_stocks, stock_record, stock_identity
from app.object_graph.views import index_profile, retrieval_facets


def domain_graph_readiness(domain_id, *, expected_config_hash=None):
    network_id = None
    try:
        nodes, fingerprint = domain_context(domain_id)
        if expected_config_hash is not None and fingerprint != expected_config_hash:
            raise ValueError('configuration_changed')
        if get_domain_binding_status(domain_id)['status'] != 'ready':
            raise ValueError('domain_identity_not_ready')
        conn = get_conn()
        try:
            snapshot = read_network(conn)
            network_id = snapshot['network_id']
            validate_current(conn, snapshot)
            validate_indexes(conn, snapshot)
            load_required_driver_ids(conn)
            bindings = {row['node_id'] for row in snapshot['bindings'] if row['domain_id'] == domain_id}
            state = get_domain_binding_status(domain_id)
            if any(item['status'] == 'bound' and item['node_id'] not in bindings for item in state['nodes']):
                raise ValueError('domain_outside_network')
            terminals = {node['id'] for node in snapshot['graph']['profiles'] if node['terminal']}
            for ticker in mapped_tickers(nodes):
                symbol, records = stock_record(conn, ticker)
                candidates = [profile for oid, profile in snapshot['profiles'].items()
                    if oid in terminals and profile['identity']['identity'] == stock_identity(symbol)]
                if len(candidates) != 1:
                    raise ValueError('stock_outside_network')
        finally:
            conn.close()
        if domain_context(domain_id)[1] != fingerprint:
            raise ValueError('configuration_changed')
        return {'status': 'ready', 'network_id': network_id, 'error_code': None, 'llm_calls': 0}
    except (ValueError, LookupError, FileNotFoundError) as exc:
        return {'status': 'blocked', 'network_id': network_id, 'error_code': str(exc), 'llm_calls': 0}


def _collect_domain_members_and_vectors(conn, profiles, bindings, scope_terminals):
    domain_members = {}
    for row in bindings:
        oid = str(row['object_id'])
        did = str(row['domain_id'])
        domain_members.setdefault(oid, set()).add(did)
    for scope, terminal_oids in (scope_terminals or {}).items():
        for oid in terminal_oids:
            domain_members.setdefault(str(oid), set()).add(str(scope))

    object_vectors = {}
    has_emb = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='object_facet_embedding_v2'"
    ).fetchone()
    if has_emb:
        for oid, content in profiles.items():
            vecs = []
            for facet in retrieval_facets(content):
                row = conn.execute(
                    'SELECT vector_json FROM object_facet_embedding_v2 WHERE facet_hash=? AND model_revision=?',
                    (facet['facet_hash'], MODEL_REVISION),
                ).fetchone()
                if row is not None:
                    vecs.append(json.loads(row['vector_json']))
            if vecs:
                object_vectors[oid] = np.asarray(vecs, dtype=np.float32)
    return domain_members, object_vectors


def complete_domain_graph(domain_id, *, expected_config_hash=None):
    calls, diagnostics = 0, []
    try:
        _, fingerprint = domain_context(domain_id)
        if expected_config_hash is not None and expected_config_hash != fingerprint:
            raise ValueError('configuration_changed')
        if get_domain_binding_status(domain_id)['status'] != 'ready':
            raise ValueError('domain_identity_not_ready')
        conn = get_conn()
        try:
            domains = {row[0] for row in conn.execute('SELECT DISTINCT domain_id FROM domain_node_binding_v2 WHERE ended_at IS NULL')}
            with _transaction(conn):
                register_catalog(conn, load_catalog())
        finally:
            conn.close()
        configs, stock_results, scope_terminals = {}, [], {}
        for scope in sorted(domains | {domain_id}):
            configs[scope] = domain_context(scope)[1]
            if scope == domain_id and configs[scope] != fingerprint:
                raise ValueError('configuration_changed')
            if get_domain_binding_status(scope)['status'] != 'ready':
                raise ValueError('domain_identity_not_ready: ' + scope)
            stocks = prepare_domain_stocks(scope, expected_config_hash=configs[scope])
            stock_results.extend(stocks['results'])
            scope_terminals[scope] = {r['object_id'] for r in stocks['results'] if r.get('object_id')}
            calls += stocks['llm_calls']
            if stocks['status'] != 'passed':
                return {'status': 'partial', 'domain_id': domain_id, 'llm_calls': calls,
                        'diagnostics': stocks['diagnostics'], 'stocks': stocks}
        ready = domain_graph_readiness(domain_id, expected_config_hash=fingerprint)
        if ready['status'] == 'ready':
            return {'status': 'passed', 'domain_id': domain_id, 'network_id': ready['network_id'],
                    'created': False, 'llm_calls': calls, 'diagnostics': []}
        conn = get_conn()
        try:
            try:
                previous = read_network(conn)
            except LookupError:
                previous = None
            nodes = {node['id']: node for node in previous['graph']['profiles']} if previous else {}
            for row in conn.execute('SELECT object_id FROM domain_node_binding_v2 WHERE ended_at IS NULL'):
                nodes.setdefault(row['object_id'], {'id': row['object_id'], 'terminal': False})
            for result in stock_results:
                nodes[result['object_id']] = {'id': result['object_id'], 'terminal': True}
            if not nodes:
                raise ValueError('network_scope_empty')
            profiles, versions = {}, {}
            for oid in sorted(nodes):
                profiles[oid], versions[oid] = _profile(conn, oid)
            bindings = _bindings(conn, profiles)
        finally:
            conn.close()
        from concurrent.futures import ThreadPoolExecutor
        from app.object_graph.cards import ensure_card

        version_items = list(versions.items())
        card_workers = max(1, min(16, len(version_items))) if version_items else 1
        if card_workers <= 1:
            card_results = [(oid, version, ensure_card(oid)) for oid, version in version_items]
        else:
            with ThreadPoolExecutor(max_workers=card_workers, thread_name_prefix='obj-card') as pool:
                card_results = list(pool.map(lambda item: (item[0], item[1], ensure_card(item[0])), version_items))
        for oid, version, card in card_results:
            calls += card['llm_calls']
            if card['status'] != 'passed':
                return {'status': 'partial', 'domain_id': domain_id, 'llm_calls': calls,
                        'diagnostics': [{'stage': 'navigation_card', 'code': card.get('error', 'card_not_ready'), 'object_id': oid}]}
            index_profile(oid, version=version['version'])
        conn = get_conn()
        try:
            domain_members, object_vectors = _collect_domain_members_and_vectors(
                conn, profiles, bindings, scope_terminals
            )
        finally:
            conn.close()
        relation = propose_relations(
            profiles,
            list(nodes.values()),
            domain_members=domain_members,
            object_vectors=object_vectors,
            cross_domain_min_cosine=0.50,
        )
        calls += relation['llm_calls']
        diagnostics.extend(relation['diagnostics'])
        if relation['status'] != 'passed':
            return {'status': 'partial', 'domain_id': domain_id, 'llm_calls': calls, 'diagnostics': diagnostics}
        conn = get_conn()
        try:
            # Pin all inputs after the external work, before the atomic publication.
            if _bindings(conn, profiles) != bindings:
                raise ValueError('network_bindings_changed')
            for oid, version in versions.items():
                if _profile(conn, oid)[1] != version:
                    raise ValueError('network_profiles_changed_during_build')
            validate_indexes(conn, {'profiles': profiles})
            edges = {edge['id']: dict(edge) for edge in relation['edges']}
            if previous:
                prev_by_id = {edge['id']: edge for edge in previous['graph']['edges']}
                for eid, edge in edges.items():
                    prev_edge = prev_by_id.get(eid)
                    if prev_edge:
                        for role_field in ('role_type', 'polarity', 'lag'):
                            if edge.get(role_field) is None and prev_edge.get(role_field) is not None:
                                edge[role_field] = prev_edge[role_field]
                for edge in previous['graph']['edges']:
                    if all(previous['profile_versions'][oid] == versions[oid] for oid in (edge['source'], edge['target'])):
                        edges.setdefault(edge['id'], edge)
            result = publish_network(conn, NetworkPublication(
                expected_network_id=previous['network_id'] if previous else None,
                nodes=list(nodes.values()), edges=list(edges.values()), expected_profile_versions=versions,
                expected_config_hashes=configs, expected_bindings=bindings))
            validate_current(conn, result['snapshot'])
        finally:
            conn.close()
        return {'status': 'passed', 'domain_id': domain_id, 'network_id': result['snapshot']['network_id'],
                'created': result['created'], 'llm_calls': calls, 'diagnostics': diagnostics}
    except (ValueError, LookupError, FileNotFoundError) as exc:
        return {'status': 'partial', 'domain_id': domain_id, 'llm_calls': calls,
                'diagnostics': [*diagnostics, {'stage': 'publication', 'code': str(exc)}]}
