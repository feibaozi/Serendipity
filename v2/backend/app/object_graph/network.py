"""Publish registered graph scopes; daily consumers never discover experimental inputs."""
import json
import numpy as np
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.news_policy.embeddings import MODEL_REVISION
from app.news_policy.recall import TargetedRecall
from app.news_policy.screening_store import _transaction
from app.news_policy.traversal import Network, digest
from app.object_graph.market_drivers import load_catalog, load_required_driver_ids
from app.object_graph.identity import identity_fingerprint
from app.object_graph.models import Key, StrictModel, Text
from app.object_graph.profiles import now
from app.object_graph.repository import json_value, object_row
from app.object_graph.service import domain_context
from app.object_graph.views import active_sources, has_business_claims, retrieval_facets


class NetworkNode(StrictModel):
    id: Key
    terminal: bool


class ClaimReference(StrictModel):
    object_id: Key
    claim_id: Key


EDGE_ROLE_TYPES = ('demand_pull', 'cost_input', 'substitute', 'bottleneck', 'company_exposure', 'other')
EDGE_LAG_TYPES = ('intraday_theme', 'short_1_5d', 'fundamental_quarter')


class NetworkEdge(StrictModel):
    id: Key
    source: Key
    target: Key
    kind: Literal['horizontal', 'vertical', 'company']
    mechanism: Text
    condition: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)]
    evidence_refs: list[ClaimReference] = Field(min_length=1)
    role_type: Literal['demand_pull', 'cost_input', 'substitute', 'bottleneck', 'company_exposure', 'other'] | None = None
    polarity: Literal[-1, 0, 1] | None = None
    lag: Literal['intraday_theme', 'short_1_5d', 'fundamental_quarter'] | None = None


class NetworkPublication(StrictModel):
    expected_network_id: Key | None
    nodes: list[NetworkNode] = Field(min_length=1)
    edges: list[NetworkEdge]
    expected_profile_versions: dict | None = None
    expected_config_hashes: dict[str, str] = Field(default_factory=dict)
    expected_bindings: list[dict] | None = None


def _profile(conn, object_id, version=None):
    row = conn.execute('SELECT * FROM object_profile_snapshot_v2 WHERE object_id=? '
                       + ('AND version=?' if version is not None else 'ORDER BY version DESC LIMIT 1'),
                       (object_id, version) if version is not None else (object_id,)).fetchone()
    if row is None:
        raise ValueError('network_profile_missing: ' + object_id)
    content = json.loads(row['content_json'])
    if digest(content) != row['profile_hash']:
        raise ValueError('network_profile_changed: ' + object_id)
    if not has_business_claims(content):
        raise ValueError('network_business_materials_missing: ' + object_id)
    if version is None:
        obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone())
        if obj is None or content['identity'] != {key: obj[key] for key in
                ('object_id', 'kind', 'name', 'definition', 'identity', 'aliases', 'evidence')}:
            raise ValueError('network_profile_identity_stale: ' + object_id)
    return {'object_id': object_id, **content}, {'version': row['version'], 'profile_hash': row['profile_hash']}


def read_network(conn, network_id=None):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='matching_network_snapshot_v2'").fetchone():
        raise LookupError('matching_network_not_published')
    row = conn.execute('SELECT * FROM matching_network_snapshot_v2 '
        + ('WHERE network_id=?' if network_id is not None else 'ORDER BY revision DESC LIMIT 1'),
        (network_id,) if network_id is not None else ()).fetchone()
    if row is None:
        raise LookupError('matching_network_not_published')
    payload = json.loads(row['payload_json'])
    if digest(payload) != row['network_id']:
        raise ValueError('matching_network_snapshot_changed')
    profiles = {}
    for object_id, reference in payload['profile_versions'].items():
        profiles[object_id], stored = _profile(conn, object_id, reference['version'])
        if stored != reference:
            raise ValueError('network_profile_reference_changed: ' + object_id)
    return {'network_id': row['network_id'], 'revision': row['revision'],
            'created_at': row['created_at'], **payload, 'profiles': profiles}


def _bindings(conn, profiles, *, scoped_domains: set[str] | None = None):
    contexts = {}
    bindings = []
    for row in conn.execute('SELECT binding_id,domain_id,node_id,object_id,config_hash FROM domain_node_binding_v2 '
                            'WHERE ended_at IS NULL ORDER BY binding_id'):
        if scoped_domains is not None and row['domain_id'] not in scoped_domains:
            continue
        if row['domain_id'] not in contexts:
            try:
                nodes, fingerprint = domain_context(row['domain_id'])
            except (ValueError, FileNotFoundError) as exc:
                raise ValueError('network_binding_stale: ' + row['domain_id']) from exc
            contexts[row['domain_id']] = ({node['node_id'] for node in nodes}, fingerprint)
        nodes, fingerprint = contexts[row['domain_id']]
        if row['config_hash'] != fingerprint or row['node_id'] not in nodes:
            raise ValueError('network_binding_stale: ' + row['domain_id'] + '/' + row['node_id'])
        if row['object_id'] not in profiles:
            raise ValueError('network_binding_outside_scope: ' + row['object_id'])
        bindings.append(dict(row))
    return bindings


def validate_edge(edge, profiles):
    endpoints = {edge['source'], edge['target']}
    supported = set()
    for ref in edge['evidence_refs']:
        content = profiles.get(ref['object_id'])
        claim = next((c for c in content['claims'] if c['claim_id'] == ref['claim_id']), None) if content else None
        if (ref['object_id'] not in endpoints or claim is None or claim['stance'] != 'affirmed'
                or claim['aspect'] in {'boundary', 'unknown'} or not active_sources(content, claim)):
            raise ValueError('network_edge_reference_invalid')
        supported.add(ref['object_id'])
    if len(endpoints) != 2 or supported != endpoints:
        raise ValueError('network_edge_two_endpoint_support_required')
    if edge['kind'] == 'vertical' and profiles[edge['source']]['identity']['kind'] != profiles[edge['target']]['identity']['kind']:
        raise ValueError('network_vertical_kind_mismatch')


def publish_network(conn, request: NetworkPublication):
    with _transaction(conn):
        shared_identities = {identity_fingerprint(driver.object) for driver in load_catalog().drivers}
        nodes = sorted((node.model_dump() for node in request.nodes), key=lambda node: node['id'])
        profiles, versions = {}, {}
        for node in nodes:
            profiles[node['id']], versions[node['id']] = _profile(conn, node['id'])
            identity_hash = conn.execute('SELECT identity_hash FROM standard_object_v2 WHERE object_id=?',
                                         (node['id'],)).fetchone()['identity_hash']
            if identity_hash in shared_identities:
                raise ValueError('shared_driver_in_targeted_network')
            if node['terminal'] and profiles[node['id']]['identity']['kind'] != 'organization':
                raise ValueError('network_terminal_requires_organization')
        if request.expected_profile_versions is not None and versions != request.expected_profile_versions:
            raise ValueError('network_profiles_changed_during_build')
        validate_cards(conn, profiles, versions)
        for domain_id, fingerprint in request.expected_config_hashes.items():
            if domain_context(domain_id)[1] != fingerprint:
                raise ValueError('configuration_changed')
        edges = sorted((edge.model_dump(exclude_none=True) for edge in request.edges), key=lambda edge: edge['id'])
        for edge in edges:
            validate_edge(edge, profiles)
        graph = {'profiles': nodes, 'edges': edges}
        # Reuse the traversal's topology checks; this sentinel is never stored as news or sent to a model.
        Network(graph, profiles, {'news_id':'topology', 'spans':{'scope':'topology'}},
                [{'event_id':'topology', 'evidence_ids':['scope']}])
        bindings = _bindings(conn, profiles)
        if request.expected_bindings is not None and bindings != request.expected_bindings:
            raise ValueError('network_bindings_changed')
        payload = {'graph': graph, 'profile_versions': versions, 'bindings': bindings}
        network_id = digest(payload)
        current = conn.execute('SELECT network_id FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1').fetchone()
        if current and current['network_id'] == network_id:
            return {'created': False, 'snapshot': read_network(conn, network_id)}
        if request.expected_network_id != (current['network_id'] if current else None):
            raise ValueError('network_publication_conflict')
        if conn.execute('SELECT 1 FROM matching_network_snapshot_v2 WHERE network_id=?', (network_id,)).fetchone():
            raise ValueError('network_reactivation_requires_new_scope')
        conn.execute('INSERT INTO matching_network_snapshot_v2 (network_id,payload_json,created_at) VALUES (?,?,?)',
                     (network_id, json_value(payload), now()))
        return {'created': True, 'snapshot': read_network(conn, network_id)}


def validate_current(conn, snapshot):
    if digest({key: snapshot[key] for key in ('graph', 'profile_versions', 'bindings')}) != snapshot['network_id']:
        raise ValueError('matching_network_scope_changed')
    if read_network(conn)['network_id'] != snapshot['network_id']:
        raise ValueError('network_scope_replaced')
    for object_id, expected in snapshot['profile_versions'].items():
        content, version = _profile(conn, object_id)
        if version != expected or content != snapshot['profiles'][object_id]:
            raise ValueError('network_profile_stale: ' + object_id)
    snapshot_domains = {row['domain_id'] for row in snapshot.get('bindings') or []}
    scoped = snapshot_domains if snapshot_domains else None
    if _bindings(conn, snapshot['profiles'], scoped_domains=scoped) != snapshot['bindings']:
        raise ValueError('network_bindings_changed')
    validate_cards(conn, snapshot['profiles'], snapshot['profile_versions'])


def validate_cards(conn, profiles, versions):
    from app.object_graph.cards import require_card
    for oid, profile in profiles.items():
        content = {key: value for key, value in profile.items() if key != 'object_id'}
        require_card(conn, oid, content, versions[oid]['version'])


def prepare_runtime(conn, *, tagger):
    snapshot = read_network(conn)
    validate_current(conn, snapshot)
    vectors = validate_indexes(conn, snapshot)
    index = TargetedRecall(snapshot['profiles'], vectors, model_revision=MODEL_REVISION, tagger=tagger)
    catalog = load_catalog()
    driver_ids = dict(zip((driver.key for driver in catalog.drivers), load_required_driver_ids(conn), strict=True))
    return {**snapshot, 'index': index, 'catalog': catalog, 'driver_ids': driver_ids}


def validate_indexes(conn, snapshot):
    vectors = {}
    for content in snapshot['profiles'].values():
        for facet in retrieval_facets(content):
            row = conn.execute('SELECT vector_json FROM object_facet_embedding_v2 '
                               'WHERE facet_hash=? AND model_revision=?', (facet['facet_hash'], MODEL_REVISION)).fetchone()
            if row is None:
                raise ValueError('network_index_not_ready: ' + facet['object_id'])
            vectors[facet['facet_hash']] = json.loads(row['vector_json'])
    if vectors:
        try:
            matrix = np.asarray(list(vectors.values()), dtype=np.float32)
            valid = (matrix.ndim == 2 and matrix.shape[1] > 0 and np.isfinite(matrix).all()
                     and np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=0.002))
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise ValueError('invalid_cached_facet_embeddings')
    return vectors
