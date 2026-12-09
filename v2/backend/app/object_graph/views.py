"""Loss-aware retrieval and judgment projections of the same profile snapshot."""

from collections import defaultdict
import json

import numpy as np

from app.db.connection import get_conn
from app.news_policy.embeddings import MODEL_REVISION, news_embedder
from app.object_graph.profiles import _normalized, digest, get_profile, now
from app.object_graph.repository import json_value


def active_sources(content, claim):
    return [source for source in claim['sources']
            if content['source_status'].get(source['source_ref'], {}).get('status', 'active') == 'active']


def has_business_claims(content):
    return any(claim['stance'] == 'affirmed' and claim['aspect'] not in {'boundary', 'unknown'}
               and active_sources(content, claim) for claim in content['claims'])


def profile_coverage(content):
    expected = {
        'industry_segment': ['business', 'use_case', 'upstream', 'downstream', 'demand_driver', 'cost_driver', 'boundary'],
        'product_technology': ['product', 'use_case', 'upstream', 'downstream', 'demand_driver', 'cost_driver', 'boundary'],
        'organization': ['business', 'product', 'downstream', 'demand_driver', 'cost_driver', 'boundary'],
        'commodity': ['product', 'use_case', 'upstream', 'downstream', 'demand_driver', 'cost_driver', 'boundary'],
        'financial_asset': ['product', 'use_case', 'demand_driver', 'boundary'],
        'economic_variable': ['business', 'use_case', 'demand_driver', 'boundary'],
    }[content['identity']['kind']]
    present = {c['aspect'] for c in content['claims'] if c['stance'] == 'affirmed' and active_sources(content, c)}
    return {'expected_aspects': expected, 'present_aspects': sorted(present),
            'missing_aspects': [a for a in expected if a not in present],
            'meaning': 'structured_given_material_coverage_not_knowledge_completeness'}


def profile_conflicts(content):
    groups = defaultdict(list)
    for claim in content['claims']:
        if active_sources(content, claim) and claim['stance'] != 'unknown':
            group = _normalized({k: claim[k] for k in ('aspect', 'predicate', 'scope', 'conditions')})
            groups[json_value(group)].append(claim)
    conflicts = []
    for claims in groups.values():
        if len({c['exclusive'] for c in claims}) > 1:
            raise ValueError('profile_predicate_cardinality_conflict')
        for i, first in enumerate(claims):
            for second in claims[i + 1:]:
                same_value = _normalized(first['value']) == _normalized(second['value'])
                opposed = same_value and first['stance'] != second['stance']
                exclusive_values = first['exclusive'] and not same_value and first['stance'] == second['stance'] == 'affirmed'
                if opposed or exclusive_values:
                    conflicts.append({'claim_ids': sorted([first['claim_id'], second['claim_id']]),
                                      'reason': 'opposed_assertions' if opposed else 'exclusive_values'})
    return sorted(conflicts, key=json_value)


def _facet(object_id, key, text, claim_ids, aspect):
    return {'facet_id': 'facet_' + digest([object_id, key]), 'object_id': object_id,
            'facet_hash': digest(text), 'text': text, 'claim_ids': claim_ids, 'aspect': aspect}


def retrieval_facets(content):
    identity = content['identity']
    object_id = identity['object_id']
    core = json_value({k: identity[k] for k in ('kind', 'name', 'definition', 'identity', 'aliases')})
    facets = [_facet(object_id, 'identity', core, [], 'identity')]
    for claim in content['claims']:
        if claim['stance'] != 'affirmed' or claim['aspect'] in {'boundary', 'unknown'} or not active_sources(content, claim):
            continue
        # A facet is an extract with its own scope, not an invented summary.
        text = json_value({k: claim[k] for k in ('aspect', 'predicate', 'value', 'scope', 'conditions')})
        facets.append(_facet(object_id, claim['claim_id'], text, [claim['claim_id']], claim['aspect']))
    return facets


def read_views(object_id, version=None):
    profile = get_profile(object_id, version)
    if profile is None:
        raise LookupError('object_profile_not_found')
    return profile, retrieval_facets(profile['content'])


def judgment_package(object_id, *, version=None, facet_ids=(), claim_ids=(), max_chars=24000):
    profile, facets = read_views(object_id, version)
    content = profile['content']
    by_facet = {f['facet_id']: f for f in facets}
    by_claim = {c['claim_id']: c for c in content['claims']}
    if set(facet_ids) - set(by_facet) or set(claim_ids) - set(by_claim):
        raise ValueError('profile_selection_not_in_version')
    conflicts = profile_conflicts(content)
    required = {cid for conflict in conflicts for cid in conflict['claim_ids']}
    required.update(c['claim_id'] for c in content['claims']
                    if c['aspect'] in {'boundary', 'unknown'} or c['stance'] != 'affirmed' or not active_sources(content, c))
    selected = required | set(claim_ids) | {cid for fid in facet_ids for cid in by_facet[fid]['claim_ids']}
    claims = []
    for cid in sorted(selected):
        claim = by_claim[cid]
        active = active_sources(content, claim)
        claims.append({**claim, 'active_sources': active, 'source_state': 'active' if active else 'retracted'})
    omitted = [{'facet_id': f['facet_id'], 'claim_ids': f['claim_ids'], 'aspect': f['aspect']}
               for f in facets if f['claim_ids'] and not set(f['claim_ids']) <= selected]
    result = {'object_id': object_id, 'version': profile['version'], 'profile_hash': profile['profile_hash'],
              'identity': content['identity'], 'claims': claims, 'conflicts': conflicts,
              'coverage': profile_coverage(content),
              'source_status': content['source_status'], 'omitted_facets': omitted,
              'selection_complete': not omitted,
              'supplement': {'object_id': object_id, 'version': profile['version'], 'select_by': 'facet_ids_or_claim_ids'}}
    if len(json_value(result)) > max_chars:
        raise ValueError('judgment_package_budget_exceeded_no_truncation')
    return result


def index_profile(object_id, *, version=None, embedder=None, model_revision=MODEL_REVISION):
    profile, facets = read_views(object_id, version)
    if not model_revision.strip():
        raise ValueError('embedding_model_revision_required')
    unique = {f['facet_hash']: f['text'] for f in facets}
    conn = get_conn()
    try:
        cached = {}
        for key in unique:
            row = conn.execute('SELECT vector_json FROM object_facet_embedding_v2 WHERE facet_hash=? AND model_revision=?',
                               (key, model_revision)).fetchone()
            if row:
                cached[key] = json.loads(row['vector_json'])
    finally:
        conn.close()
    if cached:
        matrix = np.asarray(list(cached.values()), dtype=np.float32)
        if (matrix.ndim != 2 or matrix.shape[1] == 0 or not np.isfinite(matrix).all()
                or not np.allclose(np.linalg.norm(matrix, axis=1), 1, atol=0.002)):
            raise ValueError('invalid_cached_facet_embeddings')
    missing = [key for key in unique if key not in cached]
    if missing:
        vectors = np.asarray((embedder or news_embedder).encode([unique[key] for key in missing]), dtype=np.float32)
        if (vectors.ndim != 2 or vectors.shape[0] != len(missing) or vectors.shape[1] == 0
                or not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=0.002)):
            raise ValueError('invalid_facet_embeddings')
        if any(len(vector) != vectors.shape[1] for vector in cached.values()):
            raise ValueError('embedding_revision_dimension_conflict')
        conn = get_conn()
        try:
            conn.execute('BEGIN IMMEDIATE')
            dimensions = {row[0] for row in conn.execute(
                'SELECT DISTINCT json_array_length(vector_json) FROM object_facet_embedding_v2 WHERE model_revision=?',
                (model_revision,))}
            if dimensions and dimensions != {vectors.shape[1]}:
                raise ValueError('embedding_revision_dimension_conflict')
            for key, vector in zip(missing, vectors):
                conn.execute('INSERT OR IGNORE INTO object_facet_embedding_v2 VALUES (?,?,?,?)',
                             (key, model_revision, json_value(vector.tolist()), now()))
                cached[key] = vector.tolist()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return {'object_id': object_id, 'version': profile['version'], 'profile_hash': profile['profile_hash'],
            'model_revision': model_revision, 'encoded': len(missing), 'reused': len(unique) - len(missing),
            'facets': [{**f, 'vector': cached[f['facet_hash']]} for f in facets]}
