"""Summary owner episodes anchored to actual internally issued evidence."""
from copy import deepcopy

from . import team_dispatch as dispatch, team_dispatch_summary as summary, team_rejection as rejection
from .planning import seal
from .owner_review_opinion_projection import review_opinion


def _project(db,version):
    rows=dispatch._history(db,version)
    if not rows or rows[0]['event']['op']!='prepare':
        raise ValueError('summary owner requires the actual prepared project')
    return rows[0]['event']['project']


def _owners(db,version):
    from . import team_owner_work as owner
    return [record for record in owner.records(db,version) if record['stage_origin']['stage']=='summary']


def _activation(db,version,origin):
    records=[record for record in _owners(db,version) if record['stage_origin']==origin]
    if len(records)!=1:
        raise ValueError('summary origin requires its exact saved owner activation')
    return records[0]['activation']


def require_origin(db,version,origin,activation=None):
    if not isinstance(origin,dict) or set(origin)!={'stage','request_binding'} or origin['stage']!='summary':
        raise ValueError('summary owner has no exact episode anchor')
    activation=_activation(db,version,origin) if activation is None else activation
    if (not isinstance(activation,dict) or set(activation)!={'stage','issued_binding','previous_summary_receipt'}
            or activation['stage']!='summary'):
        raise ValueError('summary owner activation requires its exact issued snapshot')
    issued=summary.require_issued(db,version,activation['issued_binding'],current=False)
    event=issued['event']
    if not event['eligible'] or event['evidence']['binding']!=origin['request_binding']:
        raise ValueError('summary activation was not the actual first eligible snapshot')
    previous=activation['previous_summary_receipt']
    if previous is not None:
        saved=summary._saved(db,version,receipt=previous)
        if saved is None or saved['event']['evidence']['binding']==origin['request_binding']:
            raise ValueError('summary episode does not follow an actual different saved version')
        summary.require_owner_summary(db,version,previous)
    return issued


def select_episode(db,version,project):
    if _project(db,version)!=project:
        raise ValueError('summary episode belongs to a different project')
    records=_owners(db,version)
    active=[record for record in records if record['state'] not in ('completed','superseded','interrupted')]
    if len(active)>1:
        raise ValueError('more than one active summary episode')
    if active:
        record=active[0]
        if record['project']!=project:
            raise ValueError('summary owner project changed')
        require_origin(db,version,record['stage_origin'],record['activation'])
        return {key:deepcopy(record[key]) for key in ('stage_origin','activation','owner_work_id')}
    if dispatch.status(db,version)['phase']!='primary_assigned':
        return None
    facts=summary.facts(db,version)
    if not facts['eligible']:
        return None
    saved=summary._saved(db,version)
    if saved is not None and (saved['event']['evidence']['binding']==facts['evidence']['binding']
            or 'review_scope' not in saved['event']['evidence']
                and summary.evidence_is_current(db, version, saved['event']['evidence'])):
        summary.require_owner_summary(db,version,saved['binding'])
        return None
    origin=dict(stage='summary',request_binding=facts['evidence']['binding'])
    if any(record['stage_origin']==origin for record in records):
        return None
    issued=summary.capture(db,version)
    if not issued['event']['eligible'] or issued['event']['evidence']!=facts['evidence']:
        raise ValueError('summary evidence changed during episode selection')
    activation=dict(stage='summary',issued_binding=issued['binding'],previous_summary_receipt=saved['binding'] if saved else None)
    require_origin(db,version,origin,activation)
    return dict(stage_origin=origin,activation=activation,owner_work_id=seal([project,version,origin]))


def _body(db,version,origin,issued,*,scope_memo=None,visiting=frozenset(),frozen_contract=None):
    initial=require_origin(db,version,origin)
    activation=_activation(db,version,origin)
    evidence=issued['event']['evidence']
    scope=summary.input_scope(db,version,issued['binding'],scope_memo=scope_memo,visiting=visiting)
    from app.api.research_team_round import summary_request
    request=summary_request(evidence)
    body=dict(stage='summary',project=_project(db,version),review_version=version,episode_binding=initial['event']['evidence']['binding'],
        issued_binding=issued['binding'],previous_summary_receipt=activation['previous_summary_receipt'],
        question=evidence['question'],minimum_delivery=evidence['first_reply']['minimum_delivery'],evidence=deepcopy(evidence),
        materials=deepcopy(scope['materials']),source_versions=deepcopy(scope['source_versions']),
        schema=deepcopy(request['schema']),instruction=request['instruction'])
    if evidence.get('review_scope'):
        body['instruction'] += (' 本次items仅为当前发布轮的应审正式主件，逐项判断且恰好覆盖；'
            'history_items是保留出处与原已应用评语的历史参考，不在本次items重复评审。'
            '可为后继计划明确引用仍适用的历史已采纳成果；无原采用或就绪依据不得自认为可用。')
    if evidence.get('user_delivery_intents'):
        intent = evidence['user_delivery_intents'][-1]
        body['minimum_delivery'] = intent['minimum_delivery']
        body['question_minimum_delivery'] = dict(binding=intent['binding'], text=intent['minimum_delivery'])
        body['stage_minimum_delivery'] = evidence['first_reply']['minimum_delivery']
        body['instruction'] += (' minimum_delivery与question_minimum_delivery是用户最新的本题交付目标；'
            'stage_minimum_delivery单独保留旧阶段安排，不限制后继工作，也不代表整题已完成。'
            '对照原题与最新用户要求决定续派、求助、修订、等待或提问，保留适用的旧成果。'
            '方法专员在已派任务和受控合成工具权限内试跑无需逐次批准。'
            '本次交付意图不授予正式数据或计算权限；正式计算仍须具体计划经用户批准并明确启动。')
    if evidence.get('technical_repairs'):
        body['instruction'] += (' technical_repairs是平台故障修复的已核事实，旧失败与停止决定保留。'
            '请核对原任务目标与修复证据，自行决定是否让原职责角色续办、调整或维持停止。'
            '若续办，使用正常assign_work派工并写明完成条件；技术修复本身不授予研究计算权限。')
    if evidence.get('platform_capability_reassessments'):
        body['instruction'] += (' platform_capability_reassessments说明与原材料请求时收到的声明相比，本次可核实的库内工具与用途有何变化。'
            '原请求和旧结论保持记录；请自己判断该变化能否解决原缺口，决定续派、自行调整或维持原材料请求。'
            '这不是用户答复，不授予新权限，也不指定来源、研究方法或结论。')
    if evidence.get('user_clarifications') or evidence.get('internal_reviews'):
        from .team_design_handoff import adopted

        saved = summary._saved(db, version, receipt=activation['previous_summary_receipt'])
        body['previous_design'] = adopted(saved['event']['evidence'], saved['event']['summary']) if saved else None
    if evidence.get('contract_continuations'):
        from . import team_contract_continuation
        permission = team_contract_continuation.require_permission(db, _project(db, version), version,
            evidence['contract_continuations'][0]['permission_binding'])
        previous = summary._saved(db, version, receipt=permission['event']['scope']['previous_summary'])
        body['previous_stage_summary'] = deepcopy(previous['event']['summary'])
    if summary.USER_REQUEST_PROTOCOL:
        body['user_request_protocol'] = summary.USER_REQUEST_PROTOCOL
    if frozen_contract is not None:
        # These fields come only from an exact saved claim below, never a caller flag.
        body['schema']=deepcopy(frozen_contract['schema'])
        body['instruction']=frozen_contract['instruction']
        if 'user_request_protocol' in frozen_contract:
            body['user_request_protocol']=frozen_contract['user_request_protocol']
        else:
            body.pop('user_request_protocol',None)
    return dict(body,binding=seal(body))


def frozen_business_contract(db,version,origin,packet):
    """Find the real claim which signed this business contract, if already issued."""
    from . import team_owner_work as owner
    found=[]
    for record in _owners(db,version):
        if record['stage_origin'] != origin:
            continue
        for row in owner.history(db,version,record['owner_work_id']):
            event=row['event']
            if event['op'] != 'claim':
                continue
            claim=event['packet']
            if (claim['current_business_request'] == packet
                    and claim['binding']==seal({k:v for k,v in claim.items() if k!='binding'})
                    and event['ticket']==owner.ticket(claim)):
                found.append(claim['current_business_request'])
    if not found:
        return None
    if any(value!=found[0] for value in found):
        raise ValueError('frozen business contract has conflicting actual claim sources')
    return found[0]


def outbound_clarification_business(business):
    """Keep current opinions and the prior design, without retransmitting old role replies."""
    evidence = business['evidence']
    base_items = [{key: item[key] for key in ('role', 'task_id', 'work_id', 'state')} for item in evidence['items']]
    fresh = [dict(role=item['role'], task_id=item['task_id'], work_id=item['work_id'], reply=item['reply'])
             for item in evidence['peer_assistance'] if item['state'] == 'returned'
             and item['parent_origin']['kind'] == 'owner_stage'
             and item['parent_origin']['stage_origin']['request_binding'] == business['episode_binding']]
    essentials = {key: deepcopy(business[key]) for key in
                  ('stage', 'project', 'review_version', 'episode_binding', 'issued_binding', 'previous_summary_receipt',
                   'question', 'minimum_delivery', 'materials', 'source_versions', 'schema', 'instruction', 'binding',
                   'previous_design')}
    for key in ('question_minimum_delivery', 'stage_minimum_delivery'):
        if key in business:
            essentials[key] = deepcopy(business[key])
    current = _confirmed_summary_facts(evidence)
    if 'internal_reviews' in evidence:
        current['internal_reviews'] = deepcopy(evidence['internal_reviews'])
    if 'internal_reviews' in current:
        current['internal_reviews'] = [item for item in current['internal_reviews']
                                       if item['summary_receipt'] == business['previous_summary_receipt']]
    return dict(essentials, evidence=dict(items=base_items, peer_assistance=fresh, **current))


def outbound_supplement_business(business):
    """Send current work and necessary prior opinions, never the old raw replies."""
    evidence = business['evidence']
    fresh = {item['new_work_id'] for item in evidence['supplement_reviews'] if item['new_work_id'] is not None}
    items = []
    for item in evidence['items']:
        projected = {key: deepcopy(item[key]) for key in ('task_id', 'role', 'state', 'work_id')}
        projected['proposal'] = item.get('proposal')
        if item['work_id'] in fresh:
            if item.get('reply') is not None:
                projected['review_opinion'] = review_opinion(item['role'], item['reply'])
                projected['source_reply_hash'] = seal(item['reply'])
        items.append(projected)
    essentials = {key: deepcopy(value) for key, value in business.items() if key != 'evidence'}
    return dict(essentials, evidence=dict(items=items, supplement_reviews=deepcopy(evidence['supplement_reviews']),
        **_confirmed_summary_facts(evidence)))


def _confirmed_summary_facts(evidence):
    """Keep already proved research intent across every reduced summary packet."""
    return {key: deepcopy(evidence[key]) for key in
            ('user_clarifications', 'context_reassessments', 'method_capability_reassessments',
             'user_delivery_intents','technical_repairs','platform_capability_reassessments') if evidence.get(key)}


def outbound_assignment_business(business):
    """Current assigned work plus necessary earlier opinions; no archived raw replies."""
    evidence = business['evidence']
    fresh = {task for record in evidence['owner_assignments'] for task in record['task_ids']}
    items = []
    for item in evidence['items']:
        projected = {key: deepcopy(item[key]) for key in ('task_id','role','state','work_id')}
        projected['proposal'] = item.get('proposal')
        if item['task_id'] in fresh:
            if item.get('reply') is not None:
                projected['review_opinion'] = review_opinion(item['role'], item['reply'])
                projected['source_reply_hash'] = seal(item['reply'])
        items.append(projected)
    return dict({key:deepcopy(value) for key,value in business.items() if key != 'evidence'},
                evidence=dict(items=items,owner_assignments=deepcopy(evidence['owner_assignments']),
                    **_confirmed_summary_facts(evidence)))


def outbound_contract_business(business):
    """Reassess old stage opinions; only newly assigned work carries a current reply."""
    evidence = business['evidence']
    assignments = evidence.get('owner_assignments', [])
    fresh = {task for record in assignments for task in record['task_ids']}
    items = []
    for item in evidence['items']:
        projected = {key:deepcopy(item[key]) for key in ('task_id','role','state','work_id','goal','completion_criteria')}
        projected['proposal'] = deepcopy(item.get('proposal'))
        projected['error'] = item.get('error')
        if item['task_id'] in fresh:
            if item.get('reply') is not None:
                projected['review_opinion'] = review_opinion(item['role'], item['reply'])
                projected['source_reply_hash'] = seal(item['reply'])
        items.append(projected)
    facts = dict(items=items, contract_continuations=deepcopy(evidence['contract_continuations']),
        **_confirmed_summary_facts(evidence))
    if assignments:
        facts['owner_assignments'] = deepcopy(assignments)
    return dict({key:deepcopy(value) for key,value in business.items() if key != 'evidence'}, evidence=facts)


def business_request(db,version,origin):
    require_origin(db,version,origin)
    if not ready(db, version):
        raise ValueError('summary evidence is not current and eligible')
    return _body(db,version,origin,summary.capture(db,version))


def ready(db, version):
    """The summary action waits for its own reviewable dispatch evidence."""
    state = dispatch.status(db, version)
    if state['phase'] != 'primary_assigned' or state['state'] != 'awaiting_summary':
        return False
    return summary.facts(db, version)['eligible']


def require_business_request(db,version,origin,packet,*,current,scope_memo=None,visiting=frozenset()):
    require_origin(db,version,origin)
    issued=summary.require_issued(db,version,packet['issued_binding'],current=False)
    frozen=frozen_business_contract(db,version,origin,packet)
    actual=_body(db,version,origin,issued,scope_memo=scope_memo,visiting=visiting,frozen_contract=frozen)
    if packet!=actual:
        raise ValueError('summary business differs from its exact issued facts and complete scope')
    if current:
        latest = summary.facts(db, version, frozen_legacy='review_scope' not in issued['event']['evidence'])
        if not latest['eligible'] or latest['evidence'] != issued['event']['evidence']:
            raise ValueError('summary evidence is not current and eligible')
        active=[record for record in _owners(db,version) if record['state'] not in ('completed','superseded')]
        if len(active)!=1 or active[0]['stage_origin']!=origin or active[0]['project']!=packet['project']:
            raise ValueError('summary owner episode is no longer active')
        notebook=dispatch.ws.view(db,dispatch.status(db,version)['notebook'])
        if any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=packet['source_versions'][ref]
               for ref,value in packet['materials'].items()):
            raise ValueError('summary owner input source changed')
    return actual


def safe_errors(packet,value,error):
    from .team_confirmed_intent import ConfirmedIntentRejected
    if isinstance(error, ConfirmedIntentRejected):
        return [dict(path=['business_decision', *issue['path']], rule=issue['rule']) for issue in error.issues]
    if isinstance(error, summary.DesignRevisionRejected):
        return [dict(path=['business_decision', *issue['path']], rule=issue['rule']) for issue in error.issues]
    projected=rejection.safe_errors(packet['current_business_request']['evidence'],value,error)
    issues=projected['issues']
    if str(error)=='summary evidence is not current and eligible':
        issues=[dict(path=[],rule='summary_evidence_not_current')]
    return [dict(path=['business_decision',*issue['path']],rule=issue['rule']) for issue in issues]


def signature(packet,value,errors):
    projected=rejection.safe_errors(packet['current_business_request']['evidence'],value,ValueError())
    projected['issues']=[dict(issue,path=issue['path'][1:]) for issue in errors['issues']
                         if issue['path'][:1]==['business_decision']]
    return rejection._signature(value,projected,stage='summary')


def _evidence_state(db,version,evidence):
    rows=dispatch._history(db,version)
    index=next((index for index,row in enumerate(rows) if row['binding']==evidence['round_head']),None)
    if index is None or evidence['project']!=version:
        raise ValueError('summary work facts require their exact research dispatch prefix')
    prefix=rows[:index+1]
    return prefix,dispatch._state(prefix)


def returned_work_facts(db,version,evidence):
    """Every actual returned primary/helper work in this precise evidence snapshot."""
    from .team_peer_update_review import work_record,work_projection,work_scope
    rows,state=_evidence_state(db,version,evidence)
    prefix={row['binding'] for row in rows}
    items=[*evidence['items'],*evidence['peer_assistance']]
    expected={(key,job['work_id']) for key,job in state['tasks'].items() if job['state']=='returned'}
    actual=[(item['task_id'],item['work_id']) for item in items if item['state']=='returned']
    if len(actual)!=len(set(actual)) or set(actual)!=expected:
        raise ValueError('summary returned work facts do not cover the exact snapshot tasks')
    facts=[]
    for item in items:
        if item['state']!='returned':
            continue
        task_id,work_id=item['task_id'],item['work_id']
        job=state['tasks'][task_id]
        if item['role']!=job['role']:
            raise ValueError('summary returned work role differs from its actual task')
        record=work_record(db,version,task_id,work_id)
        projection=work_projection(db,version,task_id,work_id)
        if record['completion']['binding'] not in prefix or projection['source_scope']!=work_scope(db,version,work_id):
            raise ValueError('summary work completion is outside its exact snapshot')
        facts.append(dict(task_id=task_id,role=job['role'],work_id=work_id,
            completion_binding=record['completion']['binding'],work={key:value for key,value in projection.items() if key!='source_scope'}))
    return facts


def _purpose(db,version,evidence,fresh,*,decisions=()):
    from . import team_consultation as peer
    _,state=_evidence_state(db,version,evidence)
    uses=[]
    for fact in fresh:
        task_id,work_id=fact['task_id'],fact['work_id']
        job=state['tasks'][task_id]
        if job['kind']=='primary':
            uses.append(dict(kind='primary',task_id=task_id,work_id=work_id,
                goal=job['goal'],completion_criteria=job['completion_criteria']))
        elif job['kind']=='assistance':
            request=peer.view(db,version,job['request_id'])
            assignee=peer.require_assignee(db,version,job['request_id'],task_id,current=False)
            if assignee['parent_origin']!=job['parent_origin'] or request['parent_origin']!=job['parent_origin']:
                raise ValueError('summary work use has a different actual peer origin')
            uses.append(dict(kind='assistance',task_id=task_id,work_id=work_id,request_id=job['request_id'],
                parent_origin=deepcopy(job['parent_origin']),decision_use=request['request']['decision_use']))
        else:
            raise ValueError('summary work use has an unsupported task kind')
    purpose=dict(minimum_delivery=evidence['first_reply']['minimum_delivery'],work_uses=uses)
    if decisions and not fresh:
        purpose['decision_uses']=deepcopy(decisions)
        if evidence.get('user_delivery_intents'):
            purpose['minimum_delivery']=evidence['user_delivery_intents'][-1]['minimum_delivery']
    return purpose



def _decision_facts(evidence):
    """Project stable research decisions from already verified issued evidence.

    The caller proves the complete issued snapshot (including each application
    and paid producer). Transport/job notices and dispatch heads never appear.
    """
    facts=[]
    for item in evidence.get('technical_repairs',[]):
        facts.append(dict(kind='technical_repair',reference=dict(binding=item['binding']),decision=deepcopy(item)))
    for item in evidence.get('stalled_reviews',[]):
        reference={key:deepcopy(item[key]) for key in
            ('source','source_binding','owner_result_binding','claim_binding','repair_binding','application') if key in item}
        facts.append(dict(kind='stalled_review',reference=reference,decision=deepcopy(item['decision'])))
    for item in evidence.get('coordination_decisions',[]):
        reference={key:deepcopy(item[key]) for key in
            ('case_id','request_binding','claim_binding','repair_binding','continuation_binding','owner_work_id','owner_step_binding') if key in item}
        if item.get('owner_receipt') is not None:
            reference['application']=deepcopy(item['owner_receipt']['application'])
        facts.append(dict(kind='coordination_decision',reference=reference,decision=deepcopy(item['decision'])))
    return facts


def fresh_decision_facts(old_evidence,evidence):
    """Both inputs must first pass their original issued snapshot proof."""
    seen={(fact['kind'],seal(fact['reference'])) for fact in _decision_facts(old_evidence)}
    return [fact for fact in _decision_facts(evidence) if (fact['kind'],seal(fact['reference'])) not in seen]


def _library_research_context(db):
    from pathlib import Path
    from . import library_qualification as library, specialist_rounds
    context=dict(protocol='library_research_purpose_v1',metadata_scope='full_library_candidates',
        registered_catalogue_scope='registered_snapshots_only',local_qualification_permission='standing_purpose',
        purpose_status='unavailable',policy_ref=None,external_transfer_authorized=False,formal_execution_authorized=False)
    if db is None:
        return context
    file=(db.source_path if isinstance(db,specialist_rounds._ReadSnapshot) else
          next((row[2] for row in db.execute('PRAGMA database_list') if row[1]=='main'),''))
    if not file:
        return context
    try:
        policy=library._policy(Path(file).parent,None)
        if policy.get('namespace')=='qdc.local' and policy.get('authority_ref'):
            context.update(purpose_status='installed',policy_ref=seal(policy))
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return context


def platform_tool_guidance(manifest):
    from .specialist_pilot import METADATA_SEARCH_GUIDANCE
    installed=manifest['library_research']['purpose_status']=='installed'
    return (' 能力声明中registered_role_operations仅表示框架注册；role_operations只表示当前负责人材料范围内可提供的任务菜单。'
        'conditional_operations列明缺失条件。派工仍须自行选择refs，已有专员只拥有其冻结refs/schema，不因负责人拥有材料而自动获得。'
        '菜单存在不证明数据覆盖或执行获准；实际动作仍核已选目录、参数和当前权限。'
        '公共库能力：catalogue_discover只列已登记快照，不代表全库已穷尽；'
        'library_metadata可发现全库候选元数据与字段，元数据不证明当前覆盖。'
        '键形态不明时可用library_key_diagnostics按候选、两键列和窗口做有界匿名取证，'
        '由角色决定如何解释或修订查询；整数位数不单独确定时间单位，样本不证明全库覆盖。'
        '角色可自行选择候选、字段、对象和期间，用library_qualify受控核资格，完整非空后用library_register登记，'
        '再inspect/adopt；负责人可通过正常派工或同事协助承接，不指定来源或方法。'
        + ('当前同源库内研究用途已安装，无需逐源重复批准；具体动作仍核当前链、真实访问限制与撤权。'
           if installed else '当前库内研究用途未安装或当前不可用，操作声明不等于已获准读取；不得假称已安装或要求用户重复批准已有用途。')
        + 'research_allowed控制本地研究，external_allowed控制原内容外传；后者false不否定前者。'
        '原始序列不外发；正式研究统计仍须具体计划经用户真实批准并明确启动，未知单位、日历与时点语义保持未知。'
        + METADATA_SEARCH_GUIDANCE)


PLATFORM_CAPABILITIES_PROTOCOL = 'research_role_capabilities_v2'


def platform_capabilities(db=None, materials=None):
    """Compact declared operation contracts; descriptions are not capabilities."""
    from app.api import research_team_tools as tools,research_internal_check as checks
    from .specialist_pilot import tool_operation_selection
    materials = {} if materials is None else materials
    def structural(value):
        if isinstance(value,dict):return {k:structural(v) for k,v in value.items() if k not in ('title','description','examples')}
        if isinstance(value,list):return [structural(v) for v in value]
        return value
    registered={role:sorted(set(operations)&set(checks._INTENTS)) for role,operations in sorted(tools.ALLOWED.items())}
    selected={role:tool_operation_selection(role, materials) for role in registered}
    allowed={role:sorted(set(registered[role]) & set(selection['operations'])) for role,selection in selected.items()}
    conditional={role:{op:dict(missing=list(selected[role]['intraday_missing']),
        execution_requires='selected_directory_registered_parameters_and_current_permission')
        for op in registered[role] if op not in allowed[role]} for role in registered}
    operations=sorted({op for items in registered.values() for op in items})
    return dict(protocol=PLATFORM_CAPABILITIES_PROTOCOL,owner_user_request=summary.USER_REQUEST_PROTOCOL,
        operation_domain='catalogue_and_intraday_contracts',registered_role_operations=registered,
        role_operations=allowed,conditional_operations=conditional,
        material_scope=dict(refs=sorted(materials),fingerprint=seal(materials)),authorized_to_execute=False,
        metadata_search=dict(scope='metadata_text_only',entity_value_search=False,zero_hits_establish_entity_absence=False),
        operation_hashes={op:seal(structural(checks._INTENTS[op].model_json_schema())) for op in operations},
        library_research=_library_research_context(db))


def platform_contract_capability(packet, current):
    """Bind a declaration correction to this exact original material scope."""
    previous=packet.get('platform_capabilities')
    if (not isinstance(previous,dict) or not isinstance(current,dict) or previous==current
            or current.get('material_scope') != dict(refs=sorted(packet['materials']),fingerprint=seal(packet['materials']))):
        return None
    return dict(kind='owner_contract_capability',reference=dict(protocol=current['protocol'],
        previous_manifest_hash=seal(previous),manifest_hash=seal(current)),
        decision=dict(capability='role_tool_scope',authorized_to_execute=False),declaration=deepcopy(current))


def platform_capability_change(old_packet,current):
    previous=old_packet.get('platform_capabilities')
    if previous is None or current is None or previous==current:return None
    return dict(kind='role_tool_capability',reference=dict(previous_manifest_hash=seal(previous),manifest_hash=seal(current)),
        declaration=deepcopy(current),authorized_to_execute=False)


def contract_capability(old,evidence,*,target=None):
    """A declared new output capability, not research evidence or a send permit."""
    protocol=target.get('user_request_protocol') if target is not None else summary.USER_REQUEST_PROTOCOL
    if not protocol or old.get('user_request_protocol')==protocol:
        return None
    current=target['schema'] if target is not None else summary.output_schema(evidence)
    if 'user_request' not in current['properties'] or current==old['schema']:
        return None
    return dict(kind='owner_contract_capability',reference=dict(protocol=protocol,
        previous_schema_hash=seal(old['schema']),schema_hash=seal(current)),
        decision=dict(capability='direct_owner_user_request',authorized_to_execute=False))

def _resume_facts(db,version,previous,evidence,*,target_business=None,target_manifest=None):
    from . import team_owner_work as owner
    if previous is None or previous['status']!='no_progress':
        return None
    known=owner.require_known_result(db,version,previous['packet']['owner_work_id'],previous['packet']['binding'])
    if (known['status']!='no_progress' or known['packet']!=previous['packet'] or known['result_binding']!=previous['result_binding']):
        raise ValueError('summary work resumption requires its exact known no-progress result')
    old=known['packet']['current_business_request']
    old_issued=summary.require_issued(db,version,old['issued_binding'],current=False)
    if old_issued['event']['evidence']!=old['evidence']:
        raise ValueError('summary no-progress input differs from its actual issued evidence')
    seen={(fact['task_id'],fact['work_id']) for fact in returned_work_facts(db,version,old['evidence'])}
    fresh=[fact for fact in returned_work_facts(db,version,evidence) if (fact['task_id'],fact['work_id']) not in seen]
    decisions=fresh_decision_facts(old['evidence'],evidence) if not fresh else []
    capability=contract_capability(old,evidence,target=target_business)
    if capability is not None:
        decisions.append(capability)
    tools=platform_capability_change(previous['packet'],target_manifest if target_business is not None else
        platform_capabilities(db,previous['packet']['materials']))
    if tools is not None:decisions.append(tools)
    if not fresh and not decisions:
        return None
    return dict(works=fresh,purpose=_purpose(db,version,evidence,fresh,decisions=decisions))


def resume_candidate(db,version,state):
    """Read-only readiness; packet issuance belongs exclusively to prepare's write."""
    if state['stage_origin']['stage']!='summary' or state['state']!='no_progress' or not state['steps']:
        return None
    previous=state['steps'][-1]
    if previous['packet']['owner_work_id']!=state['owner_work_id'] or previous['packet']['stage_origin']!=state['stage_origin']:
        raise ValueError('summary resume candidate names another owner episode')
    facts=summary.facts(db,version)
    if not facts['eligible']:
        return None
    return _resume_facts(db,version,previous,facts['evidence'])


def resume_context(db,version,previous,business,*,target_manifest=None):
    if previous is None or previous['status']!='no_progress':
        return None
    old=previous['packet']['current_business_request']
    if (business['stage']!='summary' or any(business[key]!=old[key] for key in ('project','review_version','episode_binding'))):
        raise ValueError('summary work resumption crosses an owner episode')
    issued=summary.require_issued(db,version,business['issued_binding'],current=False)
    if issued['event']['evidence']!=business['evidence']:
        raise ValueError('summary resumption changed its new issued evidence')
    candidate=_resume_facts(db,version,previous,business['evidence'],target_business=business,target_manifest=target_manifest)
    if candidate is None:
        return None
    return dict(candidate,**{'from':dict(step_binding=previous['packet']['binding'],result_binding=previous['result_binding'],
        status='no_progress',safe_errors=deepcopy(previous['safe_errors']))})
