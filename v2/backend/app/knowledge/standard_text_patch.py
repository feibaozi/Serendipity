"""Frozen standard-text results to the existing human-approved knowledge workflow."""
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from app.db.connection import get_conn
from app.evidence.eligibility import evidence_timestamp
from app.news_policy.event_profile import make_material
from app.news_policy.event_profile_store import get_profile
from app.news_policy.market_drivers import published_instant
from app.news_policy.standard_relations import _validated
from app.news_policy.traversal import digest
from app.scoring.context import analysis_cutoff_for_date
from app.knowledge.change_set_repository import (
    decide_knowledge_change_set, get_knowledge_change_set,
    mark_knowledge_change_set_expired, register_knowledge_change_set,
)
from app.knowledge.knowledge_patch import (
    _accept_preview_result, _accepted_change_set_result, _base_fingerprint,
    _knowledge_page_operation, _manifest_markdown, _manifest_path,
    _read_page, _root_document_operation, _sha256, _stable_change_set_id, _vault_root,
)

SCOPE = 'standard_text_relation'


def _observation(value):
    label = value or datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
    if len(label) == 10:
        return label, datetime.fromisoformat(analysis_cutoff_for_date(label))
    cutoff = datetime.fromisoformat(label.replace('Z', '+00:00'))
    if cutoff.tzinfo is None or cutoff > datetime.now(timezone.utc):
        raise ValueError('knowledge_observation_must_be_aware_and_not_future')
    return cutoff.astimezone(timezone.utc).isoformat(), cutoff


def _frontmatter(**values):
    return '---\n' + '\n'.join(f'{key}: {json.dumps(value, ensure_ascii=False)}' for key, value in values.items()) + '\n---\n\n'


def _references(item):
    news = ', '.join(f'`{ref}`' for ref in item['news_refs']) or '无'
    facts = ', '.join(f'`{ref}`' for ref in item['fact_refs']) or '无'
    return f'原文片段：{news}；对象业务资料：{facts}。\n\n'


def _load(relation_id, cutoff):
    if not re.fullmatch(r'stdrel_[0-9a-f]{24}', relation_id):
        raise ValueError('standard_relation_id_required')
    conn = get_conn()
    try:
        relation = conn.execute('SELECT * FROM standard_text_relation_v2 WHERE relation_id=?', (relation_id,)).fetchone()
        if relation is None:
            raise ValueError('standard_relation_not_admitted')
        reading, fingerprint = _validated(conn, relation['reading_id'])
        if fingerprint is None or fingerprint != relation['reading_hash']:
            raise ValueError('admitted_reading_changed')
        answer = reading['answer']
        if reading['relation_level'] not in {'ordinary', 'strong'} or any(
                answer[key]['status'] == 'insufficient_information' for key in ('a', 'b')):
            raise ValueError('standard_relation_not_knowledge_eligible')
        available = max(relation['admitted_at'], reading['decided_at'], published_instant(reading['published_at']).timestamp())
        if available > cutoff.timestamp():
            raise ValueError('standard_relation_not_visible_at_observation')
        raw = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (reading['news_id'],)).fetchone()
        intake = conn.execute('SELECT * FROM news_intake_state_v2 WHERE news_id=?', (reading['news_id'],)).fetchone()
        source = get_profile(conn, reading['news_id'], as_of=cutoff)
        if raw is None or intake is None or source is None or source['status'] != 'succeeded':
            raise ValueError('frozen_source_required')
        if evidence_timestamp(intake['first_seen_at']) > cutoff:
            raise ValueError('source_not_visible_at_observation')
        material = make_material(dict(raw))
        if digest(material) != source['input_hash'] or source['material'] != material:
            raise ValueError('frozen_source_changed')
        spans = {key: value['text'] for key, value in material['spans'].items()}
        if reading['input']['packet']['news'] != spans:
            raise ValueError('reading_source_mismatch')
        obj = reading['input']['packet']['object']
        if obj['object_id'] != reading['object_id'] or not re.fullmatch(r'[A-Za-z0-9_-]+', obj['object_id']):
            raise ValueError('standard_object_identity_mismatch')
        if not re.fullmatch(r'[0-9a-f]{64}', reading['news_id']):
            raise ValueError('canonical_news_identity_required')
        return dict(raw), material, reading, fingerprint, available
    finally:
        conn.close()


def _operation(root, path, content, kind, relation_id, news_id):
    existing, base_hash = _read_page(root, path)
    return {'operation_id': kind + ':' + path, 'operation_type': kind,
        'action': 'unchanged' if existing == content else 'create' if base_hash is None else 'conflict',
        'path': path, 'base_sha256': base_hash, 'proposed_sha256': _sha256(content),
        'relation_id': relation_id, 'evidence_id': news_id, 'content': content, 'write_allowed': False}


def _source_content(raw, material, published_at):
    news_id = material['material_id']
    source = _frontmatter(doc_id='news_' + news_id, doc_type='source', source_kind='standard_news',
        evidence_id=news_id, news_id=news_id, source_id=raw['source_id'],
        published_at=published_at, material_kind=material['material_kind'],
        content_sha256=material['content_sha256'], relation_status='source_material',
        quality_status='provided_material_not_independently_verified', sync_status='exported')
    source += '# ' + (raw['title'] or news_id) + '\n\n'
    url = raw.get('url') or ''
    if urlsplit(url).scheme in {'http', 'https'}:
        source += f'原始链接：<{url}>\n\n'
    source += f"材料等级：{material['material_kind']}；仅保存已提供材料。\n\n## 来源文本\n\n{material['text']}\n"
    return source


def build_standard_text_patch_preview(*, relation_id, vault_path, as_of=None):
    root = _vault_root(vault_path)
    label, cutoff = _observation(as_of)
    raw, material, reading, fingerprint, available = _load(relation_id, cutoff)
    news_id, object_id = reading['news_id'], reading['object_id']
    obj, answer = reading['input']['packet']['object'], reading['answer']
    source_path = f'01_Sources/News/{news_id}.md'
    card_path = f'02_Knowledge/Objects/{object_id}/Evidence/{relation_id}.md'
    source = _source_content(raw, material, reading['published_at'])
    card = _frontmatter(doc_id=relation_id, doc_type='standard_text_impact',
        relation_id=relation_id, relation_ids=[relation_id], evidence_id=news_id,
        standard_object_id=object_id, reading_id=reading['reading_id'], reading_hash=fingerprint,
        published_at=reading['published_at'], decision_available_at=datetime.fromtimestamp(available, timezone.utc).isoformat(),
        prompt_version=reading['prompt_version'], schema_version=reading['schema_version'], model=reading['model'])
    card += f"# {obj['name']}：文本影响记录\n\n[[{source_path[:-3]}]]\n\n"
    card += f"对象定义：{obj.get('definition', '')}\n\n关联等级：{reading['relation_level']}；依据置信度：{answer['confidence']}。不是投资评分。\n\n"
    for key in ('a', 'b'):
        item = answer[key]
        card += f"## 条件{key.upper()}：{item['status']}\n\n{item['reason']}\n\n"
        card += _references(item)
    card += '## 独立影响\n\n'
    for item in answer['evaluations']:
        card += f"### {item['direction']}：{item['outcome']}\n\n{item['explanation']}\n\n"
        card += _references(item)
    card += '## 全局信息边界\n\n' + '\n'.join('- ' + s for s in answer['limitations']) + '\n\n'
    items = [answer['a'], answer['b'], *answer['evaluations']]
    card += '## 原文依据\n\n'
    for sid in sorted({sid for item in items for sid in item['news_refs']}):
        card += f"- `{sid}`：{reading['citations'][sid]['text']}\n"
    card += '\n## 对象业务资料（非本次新闻事实）\n\n'
    claims = reading['input']['packet']['profile_claims']
    for cid in sorted({cid for item in items for cid in item['fact_refs']}):
        claim = claims[cid]
        card += f"- `{cid}`：{claim['value']}\n"
        for ref in claim.get('sources', []):
            card += f"  - 出处 `{ref['source_ref']}`：{ref['statement']}\n"
    operations = [_operation(root, source_path, source, 'source_page_sync', relation_id, news_id),
                  _operation(root, card_path, card, 'standard_text_impact', relation_id, news_id)]
    operations.append(_knowledge_page_operation(root=root, source_path=card_path, page={
        'relative_path': f'02_Knowledge/Objects/{object_id}.md', 'page_type': 'standard_object',
        'target_id': object_id, 'title': obj['name'], 'relation_ids': [relation_id]}))
    for name in ('index.md', 'log.md'):
        operations.append(_root_document_operation(root=root, document_name=name,
            source_path=card_path if name == 'index.md' else source_path,
            evidence_id=news_id, relation_id=relation_id, date_label=reading['published_at'][:10]))
    conflicts = [op for op in operations if op['action'] == 'conflict']
    proposal_id = _stable_change_set_id(relation_id=relation_id, evidence_id=news_id, as_of=label,
                                      operations=operations)
    change_id = 'kb_standard_' + digest({'proposal': proposal_id, 'vault_root': str(root)})[:24]
    return {'status': 'conflicted' if conflicts else 'previewed', 'preview_only': True,
        'write_performed': False, 'scope_type': 'relation', 'source_kind': SCOPE, 'relation_id': relation_id, 'relation_ids': [relation_id],
        'evidence_id': news_id, 'evidence_ids': [news_id], 'object_id': object_id, 'as_of': label,
        'source_policy': 'frozen_admitted_standard_text', 'change_set_id': change_id,
        'base_fingerprint': _base_fingerprint(relation_id=relation_id, evidence_id=news_id, as_of=label, operations=operations),
        'operations': operations, 'conflicts': conflicts, 'llm_calls': 0, 'formal_score_impact': False,
        'counts': {'operation_count': len(operations), 'conflict_count': len(conflicts),
            'create_count': sum(op['action'] == 'create' for op in operations),
            'link_proposal_count': sum(op['action'] in {'create_page_link', 'propose_page_link'} for op in operations),
            'unchanged_count': sum(op['action'] in {'unchanged', 'link_present'} for op in operations)},
        'policy': ['只引用首次冻结解释，不重新判断或计分。', '人工采纳后才写入；沿用已有快照回退，不推进Vault内部迭代。']}


def _decision(relation_id, vault_path, as_of, change_set_id):
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id, include_operations=True)
    if existing:
        if (existing['source_kind'] != SCOPE or existing['relation_id'] != relation_id
                or _vault_root(existing['vault_path']) != root
                or (as_of is not None and _observation(as_of)[0] != existing['as_of'])):
            raise ValueError('knowledge_change_scope_mismatch')
        if existing['status'] == 'accepted':
            return root, existing, None
        if existing['status'] not in {'previewed', 'conflicted'}:
            raise ValueError('knowledge_change_set_not_pending')
    result = build_standard_text_patch_preview(relation_id=relation_id, vault_path=str(root),
        as_of=existing['as_of'] if existing else as_of)
    if result['change_set_id'] != change_set_id:
        if existing:
            mark_knowledge_change_set_expired(change_set_id)
        raise ValueError('knowledge_change_set_expired')
    return root, existing, result


def accept_standard_text_patch(*, relation_id, vault_path, as_of=None, change_set_id, confirm_write):
    if not confirm_write:
        raise ValueError('explicit_vault_write_confirmation_required')
    root, existing, result = _decision(relation_id, vault_path, as_of, change_set_id)
    if result is None:
        return _accepted_change_set_result(existing)
    if result['status'] != 'previewed':
        raise ValueError('knowledge_conflict_requires_new_preview')
    return _accept_preview_result(result=result, root=root, change_set_id=change_set_id)


def reject_standard_text_patch(*, relation_id, vault_path, as_of=None, change_set_id):
    root, existing, result = _decision(relation_id, vault_path, as_of, change_set_id)
    if result is None:
        raise ValueError('knowledge_change_set_not_pending')
    register_knowledge_change_set(result, str(root))
    manifest = _manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(_manifest_markdown(result=result, status='rejected', manifest_path=manifest), encoding='utf-8', newline='\n')
    decide_knowledge_change_set(change_set_id, status='rejected', manifest_path=str(manifest.relative_to(root)))
    return {**result, 'status': 'rejected', 'preview_only': False, 'write_performed': False,
            'written_paths': [], 'manifest_path': str(manifest.relative_to(root))}
