"""Read-only, compact projections. Never initialize, repair or execute a task."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from app.db.connection import get_v2_db_path
from app.news_policy.processing_records import get_processing_record, list_processing_records
from app.news_policy.screening_store import get_run
from app.news_policy.traversal import digest
from app.object_graph.network import read_network
from app.object_graph.service import domain_context, is_structural_group

router = APIRouter(prefix='/workbench', tags=['workbench'])


@router.get('/live')
def live_news():
    from app.news_policy.live_snapshot import read_snapshot
    from app.news_policy.live_catalog import read_configured_topology
    try:
        snapshot = read_snapshot(get_v2_db_path().parent / 'news_observation.sqlite3')
        with read_connection() as conn:
            snapshot['topology'] = read_configured_topology(conn)
        return snapshot
    except (sqlite3.Error, ValueError):
        raise HTTPException(503, 'observation_unavailable')


@contextmanager
def read_connection():
    conn = sqlite3.connect(get_v2_db_path().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    try:
        yield conn
    finally:
        conn.close()


def project_graph(graph, profiles, bindings):
    return {
        'nodes': [dict(id=node['id'], object_id=node['id'], terminal=node['terminal'],
                       name=profiles[node['id']]['identity']['name'],
                       definition=profiles[node['id']]['identity']['definition'],
                       kind=profiles[node['id']]['identity']['kind']) for node in graph['profiles']],
        'edges': [{key: edge[key] for key in ('id', 'source', 'target', 'kind', 'mechanism', 'condition')}
                  for edge in graph['edges']],
        'bindings': bindings,
    }


def project_chain(domain_id, rows, config_hash, bindings):
    by_id = {row['node_id']: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError('duplicate_research_node_id')
    node_bindings = {b['node_id']: b['object_id'] for b in bindings}
    key = lambda node_id: json.dumps([domain_id, config_hash, node_id], ensure_ascii=False)
    nodes = []
    pairs = set()
    missing = set()
    for row in rows:
        node_id = row['node_id']
        structural = is_structural_group(row.get('raw_node', {}).get('object_identity'))
        nodes.append(dict(id=key(node_id), node_id=node_id, object_id=node_bindings.get(node_id),
                          name=row['name'], definition=row.get('description', ''),
                          kind='structure' if structural else 'research', terminal=False,
                          layer=row.get('layer'), layer_name=row.get('layer_name') or '',
                          binding_status='bound' if node_id in node_bindings else 'structural' if structural else 'unbound'))
        parents = row.get('parent') or []
        if not isinstance(parents, list):
            parents = [parents]
        for source, target in [(parent, node_id) for parent in parents] + [(node_id, child) for child in row.get('children', [])]:
            if source in by_id and target in by_id:
                pairs.add((source, target))
            else:
                missing.add((source, target))
    edges = [dict(id=json.dumps([domain_id, config_hash, source, target]), source=key(source), target=key(target),
                  kind='hierarchy', mechanism='', condition='') for source, target in sorted(pairs)]
    return dict(domain_id=domain_id, config_hash=config_hash, status='ready', nodes=nodes, edges=edges,
                missing_edge_count=len(missing))


def chain_views(bindings):
    chains = []
    for domain_id in sorted({b['domain_id'] for b in bindings}):
        selected = [b for b in bindings if b['domain_id'] == domain_id]
        try:
            rows, fingerprint = domain_context(domain_id)
            if {b['config_hash'] for b in selected} != {fingerprint}:
                raise ValueError('chain_config_version_unavailable')
            chains.append(project_chain(domain_id, rows, fingerprint, selected))
        except (ValueError, FileNotFoundError) as exc:
            chains.append(dict(domain_id=domain_id, status='unavailable', reason=str(exc),
                               nodes=[], edges=[], config_hash=None, missing_edge_count=0))
    return chains


def matching_snapshot(conn, network):
    # Bindings are only reusable when the entire frozen graph AND profiles match.
    hashes = {oid: digest({k: v for k, v in profile.items() if k != 'object_id'})
              for oid, profile in network['profiles'].items()}
    for row in conn.execute('SELECT * FROM matching_network_snapshot_v2 ORDER BY revision DESC'):
        payload = json.loads(row['payload_json'])
        if (payload['graph'] == network['graph'] and
                {oid: ref['profile_hash'] for oid, ref in payload['profile_versions'].items()} == hashes):
            if digest(payload) != row['network_id']:
                raise ValueError('matching_network_snapshot_changed')
            return {**payload, 'network_id': row['network_id'], 'revision': row['revision']}
    return None


@router.get('/articles')
def articles(offset: int = Query(0, ge=0, le=100000)):
    with read_connection() as conn:
        return list_processing_records(conn, limit=20, offset=offset)


@router.get('/graph')
def graph_view(run_key: str | None = Query(None, min_length=1, max_length=160)):
    with read_connection() as conn:
        try:
            article = None
            if run_key:
                run = get_run(conn, run_key)
                if run is None:
                    raise HTTPException(404, 'processing_record_not_found')
                network = run['input']['network']
                snapshot = matching_snapshot(conn, network)
                article = get_processing_record(conn, run_key)
                graph, profiles = network['graph'], network['profiles']
            else:
                snapshot = read_network(conn)
                graph, profiles = snapshot['graph'], snapshot['profiles']
            return {**project_graph(graph, profiles, snapshot['bindings'] if snapshot else []),
                    'chains': chain_views(snapshot['bindings']) if snapshot else [],
                    'network_id': snapshot['network_id'] if snapshot else None,
                    'revision': snapshot['revision'] if snapshot else None,
                    'scope': 'frozen_run' if run_key else 'published',
                    'bindings_recorded': snapshot is not None,
                    'as_of': datetime.now(timezone.utc).isoformat(),
                    'article': article, 'writes_performed': False}
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc


@router.get('/trace')
def article_trace(run_key: str = Query(min_length=1, max_length=160), offset: int = Query(0, ge=0, le=100000)):
    from app.news_policy.workbench_trace import read_trace
    from app.news_policy.workbench_activity import activity
    with read_connection() as conn:
        try:
            conn.execute('BEGIN')
            trace = read_trace(conn, run_key, offset)
            trace['activity'] = activity(conn, trace)
            trace['article'] = get_processing_record(conn, run_key)
            return trace
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
