"""Curated navigation research -> existing human acceptance and rollback workflow."""
from datetime import datetime, timezone
import re
import json

from app.db.connection import get_conn
from app.news_policy.research import get_research, context
from app.news_policy.traversal import digest
from app.object_graph.profiles import get_profile
from app.knowledge.change_set_repository import get_knowledge_change_set, register_knowledge_change_set, mark_knowledge_change_set_expired
from app.knowledge.change_set_repository import decide_knowledge_change_set
from app.knowledge.knowledge_patch import (_vault_root, _read_page, _sha256, _base_fingerprint,
    _stable_change_set_id, _accept_preview_result, _accepted_change_set_result, _knowledge_page_operation,
    _root_document_operation)
from app.knowledge.knowledge_patch import _manifest_path, _manifest_markdown
from app.knowledge.knowledge_rollback import _rollback_row


def preview(*, research_id, vault_path):
    if not re.fullmatch(r'navresearch_[0-9a-f]{64}', research_id):
        raise ValueError('navigation_research_id_required')
    root = _vault_root(vault_path)
    conn = get_conn()
    accepted_id = None
    try:
        item = get_research(conn, research_id)
        if item is None or item['status'] != 'succeeded':
            raise ValueError('research_not_succeeded')
        ctx = item['input']['context']
        current = context(conn,item['news_id'],item['object_id'],datetime.now(timezone.utc))
        pinned = get_profile(item['object_id'],ctx['profile_version'])
        if (current['news'] != ctx['news'] or current['navigation'] != ctx['navigation'] or pinned is None
                or pinned['content'] != ctx['object'] or pinned['profile_hash'] != ctx['profile_hash']):
            raise ValueError('research_frozen_context_changed')
        accepted_row = conn.execute("SELECT change_set_id FROM knowledge_change_set_v2 WHERE relation_id=? AND vault_path=? AND status IN ('accepted','rejected') ORDER BY decided_at DESC LIMIT 1",(research_id,str(root))).fetchone()
        accepted_id = accepted_row[0] if accepted_row else None
    finally:
        conn.close()
    if accepted_id:
        previous=get_knowledge_change_set(accepted_id,include_operations=True)
        if previous['status']=='rejected':
            return {**previous,'preview_only':False,'write_performed':False,'conflicts':[],
                    'policy':['本次提案已拒绝，不重复处理。']}
        result={**_accepted_change_set_result(previous),'source_kind':'navigation_research'}
        rollback=_rollback_row(accepted_id)
        if rollback and rollback['status']=='rolled_back':
            result.update(status='rolled_back',rollback_available=False)
        return result
    news, pair = ctx['news'], ctx['navigation']
    source_path = f'01_Sources/News/{item["news_id"]}.md'
    # Flat, full-identity filenames avoid Windows path overflow without truncating IDs.
    card_path = f'02_Knowledge/Research/{research_id}.md'
    def header(**values):
        return '---\n'+'\n'.join(f'{k}: {json.dumps(v,ensure_ascii=False)}' for k,v in values.items())+'\n---\n\n'
    content = header(doc_id=research_id,doc_type='navigation_research',source_kind='navigation_research',
        evidence_id=item['news_id'],standard_object_id=item['object_id'],research_id=research_id,
        profile_version=ctx['profile_version'],published_at=news['published_at'],sync_status='exported')
    content += f'# {ctx["object"]["identity"]["name"]}：文本研究\n\n[[{source_path[:-3]}]]\n\n'
    content += f'新闻发布日期：{news["published_at"]}\n\n导航处置：{pair["disposition"]}。待研究不表示已确认关联。\n\n'
    content += '## 冻结导航\n\n' + '\n\n'.join(g['direction']+'：'+g['path']+'\n\n条件：'+g['condition'] for g in pair['groups'])
    content += '\n\n## 研究问答（模型分析，非独立核实事实）\n\n'
    for turn in item['input']['history']:
        content += turn['question']+'\n\n'+turn['answer']+'\n\n'
    content += item['input']['question']+'\n\n'+item['answer']+'\n\n'
    content += f'研究记录：`{research_id}`；画像版本：{ctx["profile_version"]}。研究不会改写首次导航或正式评分。\n'
    source = header(doc_id='news_'+item['news_id'],doc_type='source',source_kind='standard_news',
        evidence_id=item['news_id'],news_id=item['news_id'],published_at=news['published_at'],
        content_sha256=news['content_sha256'],material_kind=news['material_kind'],sync_status='exported')
    source += f'# {news["fields"]["title"]}\n\n材料类别：{news["material_kind"]}；仅已提供内容。\n\n'+news['text']+'\n'
    operations = []
    for path,text,kind in [(source_path,source,'source_page_sync'),(card_path,content,'navigation_research')]:
        old,sha = _read_page(root,path)
        operations.append({'operation_id':kind+':'+path,'operation_type':kind,
            'action':'unchanged' if old==text else 'create' if sha is None else 'conflict',
            'path':path,'base_sha256':sha,'proposed_sha256':_sha256(text),'content':text,'write_allowed':False})
    operations.append(_knowledge_page_operation(root=root,source_path=card_path,page={
        'relative_path':f'02_Knowledge/Objects/{item["object_id"]}.md','page_type':'standard_object',
        'target_id':item['object_id'],'title':ctx['object']['identity']['name'],'relation_ids':[research_id]}))
    for name in ('index.md','log.md'):
        operations.append(_root_document_operation(root=root,document_name=name,source_path=card_path,
            evidence_id=item['news_id'],relation_id=research_id,date_label=news['published_at'][:10]))
    label = datetime.fromtimestamp(item['decided_at'],timezone.utc).isoformat()
    stable = _stable_change_set_id(relation_id=research_id,evidence_id=item['news_id'],as_of=label,operations=operations)
    key = 'kb_navigation_'+digest([stable,str(root)])[:24]
    conflicts = [op for op in operations if op['action']=='conflict']
    result = {'status':'conflicted' if conflicts else 'previewed','preview_only':True,'write_performed':False,
        'scope_type':'relation','source_kind':'navigation_research','relation_id':research_id,'relation_ids':[research_id],
        'evidence_id':item['news_id'],'evidence_ids':[item['news_id']],'as_of':label,'change_set_id':key,
        'base_fingerprint':_base_fingerprint(relation_id=research_id,evidence_id=item['news_id'],as_of=label,operations=operations),
        'operations':operations,'conflicts':conflicts,'llm_calls':0,'formal_score_impact':False,
        'policy':['只引用已保存研究与首次导航。','人工采纳后才写入；不倒灌评分。']}
    register_knowledge_change_set(result,str(root))
    return result


def accept(*, research_id, vault_path, change_set_id, confirm_write):
    if not confirm_write:
        raise ValueError('explicit_vault_write_confirmation_required')
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id,include_operations=True)
    if existing is None or existing['relation_id'] != research_id or existing['source_kind'] != 'navigation_research' or _vault_root(existing['vault_path']) != root:
        raise ValueError('knowledge_change_scope_mismatch')
    if existing['status']=='accepted':
        return _accepted_change_set_result(existing)
    if existing['status']!='previewed':
        raise ValueError('knowledge_change_set_not_pending')
    result = preview(research_id=research_id,vault_path=str(root))
    if result['change_set_id'] != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError('knowledge_change_set_expired')
    if result['status'] != 'previewed':
        raise ValueError('knowledge_conflict_requires_new_preview')
    return _accept_preview_result(result=result,root=root,change_set_id=change_set_id)


def reject(*, research_id, vault_path, change_set_id, confirm):
    if not confirm:
        raise ValueError('explicit_rejection_confirmation_required')
    root=_vault_root(vault_path)
    existing=get_knowledge_change_set(change_set_id)
    if (existing is None or existing['relation_id']!=research_id or existing['source_kind']!='navigation_research'
            or _vault_root(existing['vault_path'])!=root or existing['status'] not in {'previewed','conflicted'}):
        raise ValueError('knowledge_change_scope_not_pending')
    result=preview(research_id=research_id,vault_path=str(root))
    if result['change_set_id']!=change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError('knowledge_change_set_expired')
    manifest=_manifest_path(root,change_set_id)
    manifest.parent.mkdir(parents=True,exist_ok=True)
    manifest.write_text(_manifest_markdown(result=result,status='rejected',manifest_path=manifest),encoding='utf-8',newline='\n')
    decide_knowledge_change_set(change_set_id,status='rejected',manifest_path=str(manifest.relative_to(root)))
    return {**result,'status':'rejected','preview_only':False,'write_performed':False,'manifest_path':str(manifest.relative_to(root))}
