"""Research inputs from admitted, immutable standard text; never old scoring data."""
from app.db.connection import get_conn
from app.knowledge.standard_text_patch import _load, _observation
from app.news_policy.projections import target_impacts


def collect_research_evidence(*, target_type, target_id, as_of, domain_id=None):
    target_type, target_id = target_type.strip(), target_id.strip()
    if target_type not in {'domain', 'theme', 'chain_node', 'stock'} or not target_id:
        raise ValueError('explicit_research_target_required')
    if target_type in {'theme', 'chain_node'} and not domain_id:
        raise ValueError('domain_id_required')
    if target_type == 'domain':
        if domain_id and domain_id != target_id:
            raise ValueError('domain_scope_mismatch')
        domain_id = target_id
    elif target_type == 'stock':
        if domain_id:
            raise ValueError('stock_research_is_global')
    _, cutoff = _observation(as_of)
    conn = get_conn()
    try:
        projection = target_impacts(conn, target_type=target_type, target_id=target_id,
                                    domain_id=domain_id, as_of=cutoff)
        items = {}
        for obj in projection['objects']:
            for relation in obj['relations']:
                relation_id = relation['relation_id']
                if relation_id in items:
                    continue
                raw, material, reading, fingerprint, available = _load(relation_id, cutoff)
                items[relation_id] = {
                    **relation, 'evidence_id': reading['news_id'], 'reading_hash': fingerprint,
                    'title': raw['title'], 'object_name': obj['object_name'],
                    'object': reading['input']['packet']['object'],
                    'source_material': material, 'model': reading['model'],
                    'prompt_version': reading['prompt_version'], 'schema_version': reading['schema_version'],
                    'available_at': available,
                }
        ordered = sorted(items.values(), key=lambda i: (i['published_at'], i['relation_id']))
        return dict(target_type=target_type, target_id=target_id, domain_id=domain_id,
                    as_of=cutoff.isoformat(), source_kind='standard_text_relation',
                    items=ordered, relation_ids=[i['relation_id'] for i in ordered],
                    evidence_ids=sorted({i['evidence_id'] for i in ordered}),
                    usable_relation_count=len(ordered), unresolved=projection['unresolved'],
                    status=projection['status'], formal_score_impact=False)
    finally:
        conn.close()


def validate_evidence_pack(pack):
    """Recheck frozen inputs at the pinned point without inference or rematching."""
    _, cutoff = _observation(pack['as_of'])
    for item in pack['items']:
        _, _, _, fingerprint, _ = _load(item['relation_id'], cutoff)
        if fingerprint != item['reading_hash']:
            raise ValueError('research_evidence_changed')
