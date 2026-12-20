"""Read-only, compact projections. Never initialize, repair or execute a task."""
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.db.connection import get_project_root, get_v2_db_path
from app.domains.catalog import (
    flatten_chain_nodes,
    get_stock_exposure,
    list_domains,
    load_domain_chain,
    normalize_stock_weights,
)
from app.news_policy.processing_records import get_processing_record, list_processing_records
from app.news_policy.screening_store import get_run
from app.news_policy.traversal import digest
from app.object_graph.network import read_network
from app.object_graph.service import domain_context, is_structural_group

router = APIRouter(prefix='/workbench', tags=['workbench'])

_CODE6_RE = re.compile(r'(?<!\d)(\d{6})(?!\d)')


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


def _load_readonly_chain_exposures():
    """Read-only scan of configured domains and config/chains/*.json for M2 stock purity weights."""
    by_code6: dict[str, list[dict]] = {}
    node_meta: dict[tuple[str, str], dict] = {}
    visited_paths: set[str] = set()

    def _ingest_chain(domain_id: str, domain_name: str, chain: dict) -> None:
        cpath = str(chain.get('chain_path') or '')
        if cpath:
            visited_paths.add(str(Path(cpath).resolve()))
        for node in flatten_chain_nodes(chain):
            node_id = str(node.get('node_id') or '')
            node_name = str(node.get('name') or node_id)
            raw_node = node.get('raw_node') if isinstance(node.get('raw_node'), dict) else {}
            weights = normalize_stock_weights(node.get('stock_weights') or raw_node.get('stock_weights'))
            explicit_tickers = list(raw_node.get('a_share_tickers') or [])
            mapping_source = str(node.get('mapping_source') or 'explicit')
            tickers = explicit_tickers if explicit_tickers else (
                list(node.get('a_share_tickers') or []) if mapping_source == 'explicit' else []
            )
            node_meta[(domain_id, node_id)] = {
                'domain_id': domain_id,
                'domain_name': domain_name,
                'node_id': node_id,
                'node_name': node_name,
            }
            seen_codes: set[str] = set()
            for raw_ticker in tickers:
                match = _CODE6_RE.search(str(raw_ticker or ''))
                if not match:
                    continue
                code6 = match.group(1)
                if code6 in seen_codes:
                    continue
                seen_codes.add(code6)
                exp = get_stock_exposure(weights, code6)
                by_code6.setdefault(code6, []).append({
                    'domain_id': domain_id,
                    'domain_name': domain_name,
                    'node_id': node_id,
                    'node_name': node_name,
                    'exposure_weight': round(float(exp.get('weight', 1.0)), 4),
                    'exposure_tier': str(exp.get('tier') or 'core'),
                    'basis': exp.get('basis'),
                })

    try:
        for dom in list_domains():
            dom_id = str(dom.get('domain_id') or '').strip()
            if not dom_id:
                continue
            dom_name = str(dom.get('name') or dom_id)
            try:
                chain = load_domain_chain(dom_id)
            except (FileNotFoundError, ValueError, OSError):
                continue
            _ingest_chain(dom_id, dom_name, chain)
    except Exception:
        pass

    chains_dir = get_project_root() / 'config' / 'chains'
    if chains_dir.is_dir():
        for path in sorted(chains_dir.glob('*.json')):
            resolved = str(path.resolve())
            if resolved in visited_paths:
                continue
            try:
                raw_chain = json.loads(path.read_text(encoding='utf-8'))
            except Exception:
                continue
            if not isinstance(raw_chain, dict):
                continue
            raw_chain['chain_path'] = str(path)
            dom_id = str(raw_chain.get('chain_id') or path.stem)
            dom_name = str(raw_chain.get('chain_name') or dom_id)
            _ingest_chain(dom_id, dom_name, raw_chain)

    for items in by_code6.values():
        items.sort(key=lambda item: (-float(item['exposure_weight']), item['domain_id'], item['node_id']))
    return by_code6, node_meta


def _extract_profile_code6(profile: dict) -> str | None:
    identity = profile.get('identity') if isinstance(profile.get('identity'), dict) else {}
    for field in ('registry_id', 'stock_code', 'code6', 'symbol', 'ticker', 'name', 'definition'):
        raw = str(identity.get(field) or '')
        if not raw:
            continue
        match = _CODE6_RE.search(raw)
        if match:
            return match.group(1)
    for alias in (identity.get('aliases') or []):
        match = _CODE6_RE.search(str(alias or ''))
        if match:
            return match.group(1)
    return None


def project_graph(graph, profiles, bindings):
    by_code6, node_meta = _load_readonly_chain_exposures()
    bindings_by_obj: dict[str, list[dict]] = {}
    for b in bindings or []:
        oid = b.get('object_id')
        if oid:
            bindings_by_obj.setdefault(oid, []).append(b)

    nodes = []
    for node in graph['profiles']:
        oid = node['id']
        profile = profiles[oid]
        identity = profile['identity']
        code6 = _extract_profile_code6(profile)
        domain_exposures: list[dict] = []
        if code6 and code6 in by_code6:
            domain_exposures = list(by_code6[code6])
        else:
            seen_dom_node: set[tuple[str, str]] = set()
            for b in bindings_by_obj.get(oid, []):
                key = (str(b.get('domain_id') or ''), str(b.get('node_id') or ''))
                if not key[0] or key in seen_dom_node:
                    continue
                seen_dom_node.add(key)
                meta = node_meta.get(key) or {
                    'domain_id': key[0],
                    'domain_name': key[0],
                    'node_id': key[1],
                    'node_name': key[1],
                }
                domain_exposures.append({
                    **meta,
                    'exposure_weight': None,
                    'exposure_tier': None,
                    'basis': None,
                })
        weighted = [item for item in domain_exposures if item.get('exposure_weight') is not None]
        exposure_weight = weighted[0]['exposure_weight'] if weighted else None
        exposure_tier = weighted[0]['exposure_tier'] if weighted else None
        nodes.append(dict(
            id=oid,
            object_id=oid,
            terminal=node['terminal'],
            name=identity['name'],
            definition=identity['definition'],
            kind=identity['kind'],
            exposure_weight=exposure_weight,
            exposure_tier=exposure_tier,
            domain_exposures=domain_exposures,
        ))

    edges = [
        {
            **{key: edge[key] for key in ('id', 'source', 'target', 'kind', 'mechanism', 'condition')},
            'role_type': edge.get('role_type'),
            'polarity': edge.get('polarity'),
            'lag': edge.get('lag'),
        }
        for edge in graph['edges']
    ]
    return {
        'nodes': nodes,
        'edges': edges,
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
