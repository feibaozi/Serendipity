"""Frozen shared impacts to the existing human-approved knowledge workflow."""
from datetime import datetime, timezone
import json
import re

from app.db.connection import get_conn
from app.evidence.eligibility import evidence_timestamp
from app.news_policy.driver_repository import _hash, validate_packet_source
from app.news_policy.market_drivers import SCHEMA_VERSION, validate_answer
from app.news_policy.event_profile import make_material
from app.object_graph.market_drivers import Driver
from app.knowledge.standard_text_patch import _frontmatter, _observation, _operation, _source_content
from app.knowledge.change_set_repository import (
    decide_knowledge_change_set, get_knowledge_change_set,
    mark_knowledge_change_set_expired, register_knowledge_change_set,
)
from app.knowledge.knowledge_patch import (
    _accept_preview_result, _accepted_change_set_result, _base_fingerprint, _knowledge_page_operation,
    _manifest_markdown, _manifest_path, _root_document_operation, _stable_change_set_id, _vault_root,
)

SOURCE_KIND = 'market_driver_impact'
IMPACT_PATTERN = r'^driver_reading_[0-9a-f]{24}:(0|[1-9][0-9]*)$'


def _load(impact_id, cutoff):
    if not re.fullmatch(IMPACT_PATTERN, impact_id):
        raise ValueError('market_driver_impact_id_required')
    reading_id, index = impact_id.split(':')
    conn = get_conn()
    try:
        row = conn.execute('SELECT * FROM market_driver_reading_v2 WHERE reading_id=?', (reading_id,)).fetchone()
        if row is None or row['status'] != 'succeeded':
            raise ValueError('succeeded_shared_reading_required')
        row = dict(row)
        packet, answer = json.loads(row['input_json']), json.loads(row['answer_json'])
        if (packet.get('schema_version') != SCHEMA_VERSION or not packet.get('prompt_version')
                or _hash(packet) != row['input_hash']
                or validate_answer(row['raw_answer'], packet).model_dump() != answer):
            raise ValueError('frozen_shared_reading_changed')
        profile = Driver.model_validate(packet['driver']['profile'])
        news = packet['news']
        if (row['news_id'] != news['news_id'] or row['driver_object_id'] != packet['driver']['object_id']
                or row['driver_key'] != profile.key
                or reading_id != 'driver_reading_' + _hash([row['news_id'],row['driver_object_id']])[:24]):
            raise ValueError('shared_reading_identity_mismatch')
        publication = validate_packet_source(conn, packet, cutoff.timestamp())
        if publication != row['published_at'] or max(row['created_at'],row['decided_at'],publication) > cutoff.timestamp():
            raise ValueError('shared_reading_not_visible_at_observation')
        if int(index) >= len(answer['impacts']):
            raise ValueError('shared_impact_not_found')
        raw = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?', (row['news_id'],)).fetchone()
        intake = conn.execute('SELECT * FROM news_intake_state_v2 WHERE news_id=?', (row['news_id'],)).fetchone()
        if raw is None or intake is None or evidence_timestamp(intake['first_seen_at']) > cutoff:
            raise ValueError('shared_source_not_visible')
        raw = dict(raw)
        material = make_material(raw)
        if (material['source'] != news['source'] or material['material_kind'] != news['material_kind']
                or {value for value in material['fields'].values() if value} != set(news['spans'].values())):
            raise ValueError('shared_frozen_material_changed')
        if not re.fullmatch(r'[0-9a-f]{64}', row['news_id']) or not re.fullmatch(r'[A-Za-z0-9_-]+', row['driver_object_id']):
            raise ValueError('canonical_shared_source_identity_required')
        fingerprint = _hash({key:row[key] for key in ('reading_id','input_hash','raw_answer','answer_json',
                                                      'model','published_at','decided_at')})
        return raw, material, row, packet, answer, answer['impacts'][int(index)], fingerprint
    finally:
        conn.close()


def build_market_driver_patch_preview(*, impact_id, vault_path, as_of=None):
    root = _vault_root(vault_path)
    _, cutoff = _observation(as_of)
    observation = cutoff.astimezone(timezone.utc).isoformat()
    raw, material, row, packet, answer, impact, fingerprint = _load(impact_id, cutoff)
    news_id, object_id = row['news_id'], row['driver_object_id']
    driver_name = packet['driver']['profile']['object']['name']
    source_path = f'01_Sources/News/{news_id}.md'
    card_path = f'02_Knowledge/MarketImpacts/{impact_id.replace(":", "__")}.md'
    content = _frontmatter(doc_id=impact_id, doc_type='market_driver_impact', source_kind=SOURCE_KIND,
        impact_id=impact_id, evidence_id=news_id, news_id=news_id, standard_object_id=object_id,
        reading_id=row['reading_id'], reading_hash=fingerprint, published_at=packet['news']['published_at'],
        decision_available_at=datetime.fromtimestamp(row['decided_at'], timezone.utc).isoformat(),
        prompt_version=packet['prompt_version'], schema_version=packet['schema_version'], model=row['model'],
        markets=impact['markets'], formal_score_impact=False)
    content += f"# {driver_name}：共享市场影响\n\n[[{source_path[:-3]}]]\n\n"
    content += f"## {impact['direction']}：{impact['outcome']}\n\n{impact['mechanism']}\n\n"
    content += '适用市场：' + '、'.join(impact['markets']) + f"\n\n期限：{impact['horizon']}\n\n"
    content += '## 成立条件\n\n' + '\n'.join('- '+value for value in impact['conditions'])
    content += '\n\n## 限制与待确认\n\n' + '\n'.join('- '+value for value in answer['limitations'])
    content += '\n\n## 原文依据\n\n' + '\n'.join(
        f"- `{ref}`：{packet['news']['spans'][ref]}" for ref in impact['news_refs']) + '\n'
    operations = [
        _operation(root,source_path,_source_content(raw,material,packet['news']['published_at']),
                   'source_page_sync',impact_id,news_id),
        _operation(root,card_path,content,SOURCE_KIND,impact_id,news_id),
        _knowledge_page_operation(root=root,source_path=card_path,page={
            'relative_path':f'02_Knowledge/Objects/{object_id}.md','page_type':'standard_object',
            'target_id':object_id,'title':driver_name,'relation_ids':[impact_id]}),
    ]
    for name in ('index.md','log.md'):
        operations.append(_root_document_operation(root=root,document_name=name,source_path=card_path,
            evidence_id=news_id,relation_id=impact_id,date_label=packet['news']['published_at'][:10]))
    conflicts = [op for op in operations if op['action']=='conflict']
    proposal = _stable_change_set_id(relation_id=impact_id,evidence_id=news_id,as_of=observation,operations=operations)
    change_id = 'kb_shared_' + _hash({'preview':proposal,'vault_root':str(root)})[:24]
    return dict(status='conflicted' if conflicts else 'previewed', preview_only=True, write_performed=False,
        scope_type='relation',source_kind=SOURCE_KIND,relation_id=impact_id,relation_ids=[impact_id],impact_id=impact_id,
        evidence_id=news_id,evidence_ids=[news_id],object_id=object_id,as_of=observation,
        source_policy='frozen_shared_market_explanation',change_set_id=change_id,
        base_fingerprint=_base_fingerprint(relation_id=impact_id,evidence_id=news_id,as_of=observation,operations=operations),
        operations=operations,conflicts=conflicts,llm_calls=0,formal_score_impact=False,
        counts=dict(operation_count=len(operations),conflict_count=len(conflicts),
            create_count=sum(op['action']=='create' for op in operations),
            link_proposal_count=sum(op['action'] in {'create_page_link','propose_page_link'} for op in operations),
            unchanged_count=sum(op['action'] in {'unchanged','link_present'} for op in operations)),
        policy=['仅导出当前单项共享影响，不创建对象关联或评分。','首次冻结解释保持不变，人工采纳后才写入。'])


def _decision(*, impact_id, vault_path, as_of, change_set_id):
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id,include_operations=True)
    if not existing or (existing['source_kind'] != SOURCE_KIND or existing['relation_id'] != impact_id
            or _vault_root(existing['vault_path']) != root
            or (as_of is not None and _observation(as_of)[1].astimezone(timezone.utc).isoformat() != existing['as_of'])):
        raise ValueError('shared_knowledge_scope_mismatch')
    if existing['status']=='accepted':
        return root,existing,None
    if existing['status'] not in {'previewed','conflicted'}:
        raise ValueError('knowledge_change_set_not_pending')
    result = build_market_driver_patch_preview(impact_id=impact_id,vault_path=str(root),as_of=existing['as_of'])
    if result['change_set_id'] != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError('knowledge_change_set_expired')
    return root,existing,result


def accept_market_driver_patch(*, impact_id, vault_path, as_of=None, change_set_id, confirm_write):
    if not confirm_write:
        raise ValueError('explicit_vault_write_confirmation_required')
    root,existing,result = _decision(impact_id=impact_id,vault_path=vault_path,as_of=as_of,change_set_id=change_set_id)
    if result is None:
        return _accepted_change_set_result(existing)
    if result['status'] != 'previewed':
        raise ValueError('knowledge_conflict_requires_new_preview')
    return _accept_preview_result(result=result,root=root,change_set_id=change_set_id)


def reject_market_driver_patch(*, impact_id, vault_path, as_of=None, change_set_id):
    root,existing,result = _decision(impact_id=impact_id,vault_path=vault_path,as_of=as_of,change_set_id=change_set_id)
    if result is None:
        raise ValueError('knowledge_change_set_not_pending')
    register_knowledge_change_set(result,str(root))
    manifest = _manifest_path(root,change_set_id)
    manifest.parent.mkdir(parents=True,exist_ok=True)
    manifest.write_text(_manifest_markdown(result=result,status='rejected',manifest_path=manifest),encoding='utf-8',newline='\n')
    decide_knowledge_change_set(change_set_id,status='rejected',manifest_path=str(manifest.relative_to(root)))
    return {**result,'status':'rejected','preview_only':False,'write_performed':False,
            'written_paths':[],'manifest_path':str(manifest.relative_to(root))}
