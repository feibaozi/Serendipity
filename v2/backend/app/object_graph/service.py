from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from uuid import uuid4

from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config
from app.object_graph.models import BindingDraft
from app.object_graph.repository import binding_row, json_value, object_row


def domain_context(domain_id: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', domain_id):
        raise ValueError('domain_id_invalid')
    config = load_domain_config(domain_id)
    if config['domain_id'] != domain_id:
        raise ValueError('domain_identity_mismatch')
    chain = load_domain_chain(domain_id)
    # Keep a whole-config fingerprint: even an external edit must not silently
    # reuse a binding admitted under a different research scope.
    input_hashes = [hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    for path in (config['config_path'], chain['chain_path'])]
    fingerprint = hashlib.sha256(json_value(input_hashes).encode('utf-8')).hexdigest()
    return flatten_chain_nodes(chain), fingerprint


def node_context(domain_id: str, node_id: str):
    nodes, fingerprint = domain_context(domain_id)
    node = next((n for n in nodes if n['node_id'] == node_id), None)
    if node is None:
        raise ValueError('research_node_not_found')
    return node, fingerprint


def is_structural_group(identity):
    return (isinstance(identity, dict) and identity.get('role') == 'structural_group'
            and 'proposal' in identity and identity['proposal'] is None
            and bool(str(identity.get('unresolved_reason', '')).strip()))


def get_domain_binding_status(domain_id: str):
    """Report identity readiness only; never start a model or build the graph."""
    nodes, fingerprint = domain_context(domain_id)
    conn = get_conn()
    try:
        schema_ready = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_node_binding_v2'").fetchone())
        rows = conn.execute('SELECT node_id,object_id,config_hash FROM domain_node_binding_v2 '
                            'WHERE domain_id=? AND ended_at IS NULL', (domain_id,)).fetchall() if schema_ready else []
        bindings = {row['node_id']: row for row in rows}
        items = []
        for node in nodes:
            row = bindings.get(node['node_id'])
            state = 'unbound' if row is None else 'bound' if row['config_hash'] == fingerprint else 'stale'
            identity = node['raw_node'].get('object_identity')
            if row is None and is_structural_group(identity):
                state = 'structural_null'
            items.append({'node_id': node['node_id'], 'name': node['name'], 'status': state,
                          'object_id': row['object_id'] if state == 'bound' else None})
        bound = sum(item['status'] == 'bound' for item in items)
        structural = sum(item['status'] == 'structural_null' for item in items)
        return {'status': 'not_initialized' if not schema_ready else 'ready' if items and bound + structural == len(items) else 'pending',
                'schema_ready': schema_ready, 'expected_nodes': len(items), 'bound_nodes': bound,
                'pending_nodes': len(items) - bound - structural, 'structural_nodes': structural, 'nodes': items, 'llm_calls': 0}
    finally:
        conn.close()


def bind_node(draft: BindingDraft):
    _, config_hash = node_context(draft.domain_id, draft.node_id)
    init_db()
    conn = get_conn()
    try:
        conn.execute('BEGIN IMMEDIATE')
        result = bind_in_transaction(conn, draft, config_hash)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def bind_in_transaction(conn, draft: BindingDraft, config_hash: str):
    if not conn.execute('SELECT 1 FROM standard_object_v2 WHERE object_id=?', (draft.object_id,)).fetchone():
        raise LookupError('standard_object_not_found')
    current = conn.execute(
        'SELECT * FROM domain_node_binding_v2 WHERE domain_id=? AND node_id=? AND ended_at IS NULL',
        (draft.domain_id, draft.node_id),
    ).fetchone()
    profile_json = json_value(draft.research_profile.model_dump())
    evidence_json = json_value([item.model_dump() for item in draft.evidence])
    if current:
        if not (current['object_id'] == draft.object_id and current['config_hash'] == config_hash
                and current['research_profile_json'] == profile_json and current['reason'] == draft.reason
                and current['evidence_json'] == evidence_json):
            raise ValueError('active_binding_conflict')
        return {'created': False, 'binding': binding_row(current)}
    binding_id = 'binding_' + uuid4().hex
    conn.execute(
        'INSERT INTO domain_node_binding_v2 '
        '(binding_id,domain_id,node_id,object_id,config_hash,research_profile_json,reason,evidence_json,created_at) '
        'VALUES (?,?,?,?,?,?,?,?,?)',
        (binding_id, draft.domain_id, draft.node_id, draft.object_id, config_hash,
         profile_json, draft.reason, evidence_json, datetime.now(timezone.utc).isoformat()),
    )
    return {'created': True, 'binding': binding_row(conn.execute(
        'SELECT * FROM domain_node_binding_v2 WHERE binding_id=?', (binding_id,)).fetchone())}


def get_node_binding(domain_id: str, node_id: str):
    node, config_hash = node_context(domain_id, node_id)
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            'SELECT * FROM domain_node_binding_v2 WHERE domain_id=? AND node_id=? AND ended_at IS NULL',
            (domain_id, node_id),
        ).fetchone()
        if row is None:
            return {'status': 'unbound', 'domain_id': domain_id, 'node_id': node_id, 'binding': None, 'object': None}
        obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (row['object_id'],)).fetchone())
        current = row['config_hash'] == config_hash
        return {'status': 'bound' if current else 'stale',
                'domain_id': domain_id, 'node_id': node_id, 'node_name': node['name'],
                'binding': binding_row(row), 'object': obj if current else None}
    finally:
        conn.close()


def unbind_node(domain_id: str, node_id: str):
    """End this view's binding; never delete the shared object or other views."""
    init_db()
    conn = get_conn()
    try:
        cursor = conn.execute(
            'UPDATE domain_node_binding_v2 SET ended_at=? WHERE domain_id=? AND node_id=? AND ended_at IS NULL',
            (datetime.now(timezone.utc).isoformat(), domain_id, node_id),
        )
        conn.commit()
        return {'changed': cursor.rowcount == 1}
    finally:
        conn.close()
