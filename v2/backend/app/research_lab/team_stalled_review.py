"""Lead review of an exact terminal rejection; the original family stays immutable.

Primary terminal reviews can stop affected tasks or create one explicit successor.
Assistance terminal reviews can stop or explicitly reassign the exact helper.
Remaining stages need their own verified source adapter; authority is not inferred.
"""
from copy import deepcopy
import json
from typing import Annotated, Literal

from pydantic import Field, RootModel, ValidationError, model_validator

from . import specialist_rounds, team_coordination as coordination, team_dispatch as team
from . import team_action_repair as action_repair, team_assistance_repair as assistance, team_consultation as consultation
from . import team_primary_repair as primary, team_rejection as rejection, team_workspace as workspace
from .planning import Contract, canonical, seal


class Source(Contract):
    stage: Literal['primary', 'assistance', 'task_action', 'method_format']
    request_binding: str = Field(pattern=r'^[a-f0-9]{64}$')
    terminal_result_binding: str = Field(pattern=r'^[a-f0-9]{64}$')
    terminal_status: Literal['hold', 'no_progress']


class StopDecision(Contract):
    action: Literal['stop_affected']
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')
    affected_task_ids: list[str] = Field(min_length=1)

    @model_validator(mode='after')
    def distinct_tasks(self):
        if len(self.affected_task_ids) != len(set(self.affected_task_ids)) or any(not key.strip() for key in self.affected_task_ids):
            raise ValueError('stalled decision requires distinct concrete tasks')
        return self


def _distinct(values):
    if len(values) != len(set(values)) or any(not value.strip() for value in values):
        raise ValueError('successor scope requires distinct concrete references')
    return values


class SuccessorTask(Contract):
    role: str = Field(min_length=1, pattern=r'\S')
    goal: str = Field(min_length=1, pattern=r'\S')
    completion_criteria: str = Field(min_length=1, pattern=r'\S')
    refs: list[str] = Field(min_length=1)
    depends_on: list[str]
    approach: str | None = Field(default=None,min_length=1, pattern=r'\S')
    decision_use: str | None = Field(default=None,min_length=1, pattern=r'\S')

    @model_validator(mode='after')
    def known_role_and_scope(self):
        if self.role not in team.TARGET:
            raise ValueError('successor requires a registered role')
        _distinct(self.refs)
        _distinct(self.depends_on)
        return self


class Redirect(Contract):
    task_id: str = Field(min_length=1, pattern=r'\S')
    refs: list[str] = Field(min_length=1)

    @model_validator(mode='after')
    def distinct_refs(self):
        _distinct(self.refs)
        return self


class ReplaceDecision(Contract):
    action: Literal['replace_task']
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')
    new_task: SuccessorTask
    redirects: list[Redirect]

    @model_validator(mode='after')
    def distinct_redirects(self):
        _distinct([item.task_id for item in self.redirects])
        return self


class Decision(RootModel[Annotated[StopDecision | ReplaceDecision, Field(discriminator='action')]]):
    pass


class MethodSuccessorTask(SuccessorTask):
    method_delivery: Literal['candidate', 'validated_method'] | None

    @model_validator(mode='after')
    def require_method_delivery(self):
        if (self.role == 'method') != (self.method_delivery is not None):
            raise ValueError('method delivery is required exactly for method successors')
        return self


class MethodReplaceDecision(ReplaceDecision):
    new_task: MethodSuccessorTask


class MethodDecision(RootModel[Annotated[StopDecision | MethodReplaceDecision, Field(discriminator='action')]]):
    pass


def decision_contract(packet):
    from app.api.research_metadata_jobs import has_method_validation_policy

    return MethodDecision if has_method_validation_policy(packet.get('materials', {})) else Decision


def decision_options(packet):
    """Only current, real identifiers and reviewed lead-visible materials are advertised."""
    root = next(item['task_id'] for item in packet['tasks'] if item['source_task'])
    if packet['task_kind'] == 'assistance':
        return dict(allowed_roles=sorted(team.TARGET), allowed_refs=sorted(packet['peer_share_scope']['materials']),
                    allowed_dependency_task_ids=[item['task_id'] for item in packet['tasks']
                        if item['kind'] == 'primary' and item['state'] != 'stopped'], allowed_redirect_task_ids=[])
    affected = set(packet['affected_task_ids'])
    return dict(allowed_roles=sorted(team.TARGET), allowed_refs=sorted(packet['materials']),
        allowed_dependency_task_ids=[item['task_id'] for item in packet['tasks'] if item['task_id'] != root and item['kind']=='primary'],
        allowed_redirect_task_ids=[item['task_id'] for item in packet['tasks']
            if item['task_id'] != root and item['task_id'] in affected and root in item['depends_on']
            and item['state'] == 'blocked' and item['request_binding'] is None])


def decision_schema(packet):
    model = decision_contract(packet)
    schema = model.model_json_schema()
    options = decision_options(packet)
    definitions = schema['$defs']
    definitions['StopDecision']['properties']['affected_task_ids']['items'] = dict(type='string', enum=packet['affected_task_ids'])
    properties = definitions['MethodSuccessorTask' if model is MethodDecision else 'SuccessorTask']['properties']
    properties['role']['enum'] = options['allowed_roles']
    properties['refs']['items'] = dict(type='string', enum=options['allowed_refs'])
    properties['depends_on']['items'] = dict(type='string', enum=options['allowed_dependency_task_ids'])
    redirect = definitions['Redirect']['properties']
    redirect['task_id']['enum'] = options['allowed_redirect_task_ids']
    redirect['refs']['items'] = dict(type='string', enum=options['allowed_refs'])
    if packet['task_kind'] == 'assistance':
        definitions['MethodReplaceDecision' if model is MethodDecision else 'ReplaceDecision']['properties']['redirects']['maxItems'] = 0
    return schema


def require_decision(packet, raw):
    """Validate the chosen branch and lead scope; dispatch validates its actual graph."""
    decision = decision_contract(packet).model_validate(raw).model_dump()
    root = next(item['task_id'] for item in packet['tasks'] if item['source_task'])
    if decision['action'] == 'stop_affected':
        if root not in decision['affected_task_ids'] or set(decision['affected_task_ids']) - set(packet['affected_task_ids']):
            raise ValueError('stalled decision targets outside its actual affected scope')
        if packet['task_kind'] == 'assistance' and decision['affected_task_ids'] != [root]:
            raise ValueError('assistance stop requires exactly its original helper')
    else:
        options = decision_options(packet)
        new_task = decision['new_task']
        if packet['task_kind'] == 'assistance':
            if decision['redirects']:
                raise ValueError('assistance replacement cannot redirect primary dependencies')
            shared = packet['peer_share_scope']
            if (any(shared['materials'].get(ref) != value or shared['source_versions'].get(ref) != packet['source_versions'][ref]
                    for ref, value in packet['materials'].items())
                    or set(packet['materials']) - {'_question'} - set(new_task['refs'])):
                raise ValueError('assistance replacement cannot share its complete owner input; compare materials and peer_share_scope and explicitly cover the missing reviewed refs')
        if (set(new_task['refs']) - set(options['allowed_refs'])
                or set(new_task['depends_on']) - set(options['allowed_dependency_task_ids'])):
            raise ValueError('successor requires reviewed lead materials and actual existing dependencies')
        from .team_work_assignment import enabled
        if packet['task_kind'] == 'primary' and not enabled(packet['materials']):
            tasks = {item['task_id']: item for item in packet['tasks']}
            if any(set(tasks[key]['refs']) - {'_question'} - set(new_task['refs']) for key in new_task['depends_on']):
                raise ValueError('replacement prerequisites exceed its complete static material scope')
        if packet['task_kind'] == 'assistance':
            tasks = {item['task_id']: item for item in packet['tasks']}
            for key in new_task['depends_on']:
                required = set(tasks[key]['refs']) | set(tasks[key]['source_scope'])
                if required - {'_question'} - set(new_task['refs']):
                    raise ValueError('assistance replacement must cover the complete actual prerequisite input scope')
        for item in decision['redirects']:
            if (item['task_id'] not in options['allowed_redirect_task_ids']
                    or set(item['refs']) - set(options['allowed_refs'])):
                raise ValueError('successor redirect requires its direct, blocked, never dispatched dependent and reviewed scope')
    return decision


def _apply(db, version, packet, decision, producer):
    if packet['task_kind'] == 'assistance':
        if decision['action'] == 'stop_affected':
            return dict(kind='assistance_stop', binding=team.stop_stalled_assistance(db, version, packet, decision, producer))
        return dict(kind='assistance_replaced', binding=team.replace_stalled_assistance(db, version, packet, decision, producer))
    if decision['action'] == 'stop_affected':
        return dict(kind='stalled_stop', binding=team.stop_stalled(db, version, packet, decision, producer))
    return dict(kind='task_replaced', binding=team.replace_stalled(db, version, packet, decision, producer))


INSTRUCTION = ('你是本题负责人，接回原角色真实暂挂或客观合同无进展。safe_errors只说明合同问题，不能据此断言研究方法已穷尽。'
               '根据原题、最低交付、必要角色意见和当前任务范围，由你选择停止受影响分支，或用完整新任务收窄、换办法、改派。'
               '按 schema 只返回一个明确分支：stop_affected 必须包含 source_task=true 的原失败任务，其他目标只从 affected_task_ids 选。'
               'replace_task 的 new_task 只需承担角色、任务目标和完成判据；有必要时声明依赖、研究约束或附件，不自造内部任务ID。approach、decision_use仅在改变办法本身属于裁决时说明。'
               '新材料可选本次负责人已审全范围，不受原专员窄 refs 永久限制；依赖只选现有 task_id。'
               '需要调整依赖时才选直接依赖原失败任务且未派的阻塞任务；不重抄其附件，不改其他依赖边。'
               '不能修改独立、在途或已提交工作，不能扩大本题原授权材料。说明依据与保留缺口。'
               '本次停止不是研究结项；不代用户批准、启动计算或关闭课题。'
               '若本次决定被拒，原答和安全拒因会保留待你本人接回，不由平台替你改答。')


ASSISTANCE_INSTRUCTION = ('你是本题负责人，接回这条原协助请求的确切 helper 真实暂挂或客观合同无进展。'
    '核对原题、最低交付、已审材料、原求助的 question/decision_use、阶段意见及 peer_context。'
    'safe_errors 只说明合同问题，不代表研究方法已经穷尽。'
    '按 schema 选择 stop_affected 或 replace_task。停止只能恰为原helper，不自动停止父任务或独立工作。'
    '改派时 new_task 只需承担角色、任务目标和完成判据；不同办法和结果用途按实际裁决需要说明，不强制填写；协助不重定向主任务。'
    '新helper仍回答同一原求助，按PeerAnswer合同交件，不借职责名称变成primary或编出观测。'
    '可共享资料在peer_share_scope；本片必须保证你的全部输入materials及版本都在其中，除_question外由new_task.refs显式覆盖。'
    '若两者差集非空，具体缺项保留在materials与peer_share_scope中，需你选择可共享办法或提出明确范围变更，平台不默扩父权限或截断意见。'
    '在 reason 说明依据、保留缺口和下一步可再审条件。停止协助不产生 PeerAnswer 或新观察。'
    '父任务收到有出处的业务处置消息后自行决定后续，不改其在途原票或已交成果。'
    '不复述旧坏答或非法引用，不代用户批准计算、启动或结项。负责人决定被拒仍由本人接回。')


def _instruction(task_kind, materials=None):
    text = ASSISTANCE_INSTRUCTION if task_kind == 'assistance' else INSTRUCTION
    if decision_contract(dict(materials=materials or {})) is MethodDecision:
        text += ('\n本次改派还须在 new_task 明确 method_delivery。方法角色选择 candidate 或 validated_method，'
                 '其他角色填 null。candidate 提交候选设计，validated_method 自主试跑后推荐或提交具体受阻报告。')
    return text


def _source(source):
    return Source.model_validate(source).model_dump()


def _subject(version, source):
    source = _source(source)
    return ['team-stalled-review', version, source['stage'], source['request_binding'], source['terminal_result_binding']]


def _history(db, version, source):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, _subject(version, source))


def _append(db, version, source, event):
    rows = _history(db, version, source)
    subject = _subject(version, source)
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=subject), event=event)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', (seal(subject), len(rows) + 1, binding, canonical(body)))
    return binding


def ticket(packet):
    return seal(['precompute_team_stalled_review', packet['project'], packet['version'], packet['source'], packet['binding']])


def _family(db, version, source):
    source = _source(source)
    if source['stage']=='method_format':
        from . import method_format_stall
        return method_format_stall.family(db,version,source)
    family = rejection.replay(db, version, source['stage'], source['request_binding'])
    if (family is None or family['status'] != source['terminal_status'] or family['result'] is None
            or family['result']['binding'] != source['terminal_result_binding']
            or family['origin']['kind'] not in ('primary', 'assistance')
            or source['stage'] != 'task_action' and family['origin']['kind'] != source['stage']):
        raise ValueError('stalled review requires its exact terminal task rejection')
    job = team.status(db, version)['tasks'].get(family['origin']['task_id'])
    if job is None or job['kind'] != family['origin']['kind']:
        raise ValueError('stalled task kind differs from its actual source task')
    if source['stage'] == 'task_action':
        action_repair.require_base(db, version, family['origin'], current=False)
    elif source['stage'] == 'assistance':
        assistance.require_base(db, version, family['origin'], current=False)
    else:
        primary.require_base(db, version, family['origin'], current=False)
    return family


def _safe_family_errors(family):
    if family.get('stage')=='method_format':
        return deepcopy(family['safe_errors'])
    errors = family['result'].get('errors') or family['rejections'][-1]['errors']
    return rejection._errors(errors, evidence=family['origin'], stage=family['stage'])


def replay(db, version, source):
    source = _source(source)
    rows = _history(db, version, source)
    if not rows:
        return None
    if rows[0]['event']['op']=='owner_source':
        return None
    rows=rows[:next((i for i,row in enumerate(rows) if row['event']['op']=='owner_source'),len(rows))]
    state = dict(source=source, claim=None, ticket=None, status=None, raw=None, decision=None, producer=None,
                 safe_errors=None, application=None, repair_binding=None, effective_raw=None, effective_producer=None,
                 head=rows[-1]['binding'])
    for row in rows:
        event = row['event']
        if event['op'] == 'claim' and state['claim'] is None:
            packet = event['packet']
            if (packet['source'] != source or packet['version'] != version or packet['origin_kind'] != 'stalled_rejection'
                    or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
                    or event['ticket'] != ticket(packet)):
                raise ValueError('stalled review claim changed')
            state.update(claim=packet, ticket=event['ticket'], status='claimed')
        elif event['op'] in ('accepted', 'rejected') and state['status'] == 'claimed':
            if event['claim_binding'] != state['claim']['binding']:
                raise ValueError('stalled review response has no exact claim')
            rejection._producer(event['producer'], 'review_stalled', state['ticket'])
            if event['op'] == 'accepted':
                decision = decision_contract(state['claim']).model_validate(event['raw']).model_dump()
                if event['decision'] != decision:
                    raise ValueError('stalled decision differs from its actual raw response')
            state.update(status=event['op'], raw=event['raw'], decision=event.get('decision'), producer=event['producer'],
                         safe_errors=event.get('safe_errors'), effective_raw=event['raw'], effective_producer=event['producer'])
        elif event['op'] == 'repair_accepted' and state['status'] == 'rejected':
            family = rejection.replay(db, version, 'stalled_review', state['claim']['binding'])
            if (event['claim_binding'] != state['claim']['binding'] or family is None or family['status'] != 'accepted'
                    or family['claim']['binding'] != event['repair_binding']
                    or family['result']['raw'] != event['raw'] or family['result']['producer'] != event['producer']):
                raise ValueError('effective stalled decision has no exact accepted repair')
            decision = decision_contract(state['claim']).model_validate(event['raw']).model_dump()
            if decision != event['decision']:
                raise ValueError('effective stalled decision differs from its repaired raw')
            state.update(status='accepted', decision=decision, repair_binding=event['repair_binding'],
                         effective_raw=event['raw'], effective_producer=event['producer'])
        elif event['op'] == 'application' and state['status'] == 'accepted' and state['application'] is None:
            value = event['application']
            if (event['claim_binding'] != state['claim']['binding'] or set(value) != {'kind', 'binding'}
                    or value['kind'] != (('assistance_stop' if state['decision']['action'] == 'stop_affected' else 'assistance_replaced') if state['claim']['task_kind'] == 'assistance' else
                                          'stalled_stop' if state['decision']['action'] == 'stop_affected' else 'task_replaced')
                    or not isinstance(value['binding'], str) or len(value['binding']) != 64):
                raise ValueError('stalled application differs from its accepted review')
            state['application'] = value
        else:
            raise ValueError('invalid stalled review journal sequence')
    return state


def pending_sources(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() or not team._history(db, version):
        return []
    state, result = team.status(db, version), []
    from . import method_format_stall
    for source in method_format_stall.pending_sources(db,version):
        saved=replay(db,version,source)
        if saved is None or saved['status']=='claimed':
            result.append(source)
    for row in db.execute('SELECT body FROM specialist_rounds WHERE seq=1 ORDER BY rowid').fetchall():
        subject = json.loads(row[0])['decision']['subject']
        if len(subject) != 4 or subject[:2] != ['team_rejection_v1', version] or subject[2] not in ('primary', 'assistance', 'task_action'):
            continue
        family = rejection.replay(db, version, subject[2], subject[3])
        if family['status'] not in ('hold', 'no_progress'):
            continue
        source = dict(stage=subject[2], request_binding=subject[3], terminal_result_binding=family['result']['binding'],
                      terminal_status=family['status'])
        origin = family['origin']
        job = state['tasks'].get(origin['task_id'])
        if job is None or job['kind'] != origin['kind'] or job['state'] != 'failed' or job.get('binding') != origin['request_binding']:
            continue
        if origin['kind']=='assistance':
            parent=consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
            if parent['kind']=='owner_stage':
                request=consultation.view(db,version,origin['request_id'])
                terminals=[message for message in request['messages'] if message['op']=='repair_terminal'
                    and message['result_binding']==family['result']['binding']]
                if len(terminals)!=1:raise ValueError('owner helper terminal is awaiting its actual owner notification')
                consultation.require_repair_terminal(db,version,origin['request_id'],terminals[0]['message_id'])
                if consultation.require_terminal_resolution(db,version,origin['request_id'],terminals[0]['message_id']) is not None:
                    continue
        saved = replay(db, version, source)
        if saved is None or saved['status'] == 'claimed':
            _family(db, version, source)
            result.append(source)
    return result


def _affected(db, version, source, origin):
    if origin['kind'] == 'primary':
        return team.stalled_targets(db, version, origin['task_id'])
    job = team.status(db, version)['tasks'].get(origin['task_id'])
    if (job is None or job['kind'] != 'assistance' or job['state'] != 'failed'
            or job.get('binding') != origin['request_binding'] or job['request_id'] != origin['request_id']
            or job['parent_task_id'] != origin['parent_task_id']):
        raise ValueError('stalled assistance source no longer identifies its exact failed helper')
    consultation.require_assignee(db, version, origin['request_id'], origin['task_id'], current=True)
    return [origin['task_id']]


def _peer_context(db, version, source, origin, frozen_state, rows, *, scope_memo=None, visiting=frozenset()):
    if origin['kind'] == 'primary':
        return None
    parent_origin=consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
    if parent_origin['kind']=='owner_stage':
        inputs=_owner_parent_inputs(db,version,source,scope_memo={} if scope_memo is None else scope_memo,visiting=visiting)
        parent=inputs['parent_ask'];terminal=inputs['terminal']['message'];receipt=parent['receipt']
        return dict(protocol='owner_helper_parent_v1',request_id=origin['request_id'],helper_task_id=origin['task_id'],
            parent_origin=parent_origin,parent_ask=dict(step_binding=receipt['step_binding'],result_binding=receipt['result_binding'],
                application_binding=receipt['application']['binding'],ask_role=receipt['value']),
            failure_message_id=terminal['failure_message_id'],terminal={key:deepcopy(terminal[key]) for key in
                ('message_id','family','claim_binding','result_binding','status','producer','hold_opinion','safe_errors')})
    request = consultation.view(db, version, origin['request_id'])
    assignee = consultation.require_assignee(db, version, origin['request_id'], origin['task_id'], current=False)
    if (request is None or assignee['parent_task_id'] != origin['parent_task_id'] or assignee['task_id'] != origin['task_id']):
        raise ValueError('stalled helper has no exact original peer request')
    failure = consultation.require_failure(db, version, origin['request_id'], origin['task_id'], origin['request_binding'])
    if source['stage'] == 'assistance' and failure['message_id'] != origin['repair_of_failure']:
        raise ValueError('stalled helper has no exact published failure')
    parent = frozen_state['tasks'][origin['parent_task_id']]
    sent = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == origin['parent_task_id'] and row['event']['request']['binding'] == parent.get('binding')), None)
    seen = None
    if sent is not None:
        messages = json.loads(sent['task']['assignment'])['peer_messages'].get(origin['request_id'], [])
        if any(message['message_id'] == failure['message_id'] and message['op'] == 'peer_failure' for message in messages):
            seen = failure['message_id']
    return dict(request_id=origin['request_id'], parent_task_id=origin['parent_task_id'], helper_task_id=origin['task_id'],
        question=request['request']['question'], decision_use=request['request']['decision_use'], failure_message_id=failure['message_id'],
        parent_state=parent['state'], parent_request_binding=parent.get('binding'), seen_failure_message_id=seen)


def _peer_share_scope(db, version, source, origin, frozen_state, rows, materials, versions):
    if origin['kind'] == 'primary':
        return None
    parent_origin=consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
    if parent_origin['kind']=='owner_stage':
        request=consultation.view(db,version,origin['request_id'])
        if any(materials.get(ref)!=value or versions.get(ref)!=request['material_versions'][ref]
               for ref,value in request['materials'].items()):
            raise ValueError('owner helper shared original material values changed')
        return dict(materials=deepcopy(request['materials']),source_versions=deepcopy(request['material_versions']))
    request = consultation.view(db, version, origin['request_id'])
    parent = frozen_state['tasks'][origin['parent_task_id']]
    sent = next((row['event'] for row in reversed(rows) if row['event']['op'] == 'dispatch'
                 and row['event']['task_id'] == origin['parent_task_id'] and row['event']['request']['binding'] == parent.get('binding')), None)
    if sent is None:
        raise ValueError('assistance shared scope has no actual parent input')
    parent_materials, parent_versions, _ = consultation.origin_scope(db, version, sent)
    refs = [ref for ref, value in materials.items() if ref in request['materials'] and ref in parent_materials
            and value == request['materials'][ref] == parent_materials[ref]
            and versions[ref] == request['material_versions'][ref] == parent_versions[ref]]
    return dict(materials={ref: materials[ref] for ref in refs}, source_versions={ref: versions[ref] for ref in refs})


def _body(db, version, source, project):
    family = _family(db, version, source)
    origin = family['origin']
    if origin['project'] != project:
        raise ValueError('stalled review belongs to another project')
    state = team.status(db, version)
    notebook = workspace.view(db, state['notebook'])
    affected = _affected(db, version, source, origin)
    if state['tasks'][origin['task_id']]['binding'] != origin['request_binding']:
        raise ValueError('stalled source task has advanced to another step')
    needed = set(origin['materials'])
    for job in state['tasks'].values():
        progress = notebook['progress'].get('task/' + job['task_id'])
        work = notebook['work'].get(job.get('work_id'))
        if progress:
            needed.update(progress['source_versions'])
            needed.update(progress['source_scope'])
        if work:
            needed.update(coordination._scope_of_work(work))
    scope = coordination._lead_scope(db, version, state, needed)
    materials, versions = ({ref: item['value'] for ref, item in scope.items()}, {ref: item['version'] for ref, item in scope.items()})
    tasks = []
    for key in state['task_order']:
        job = state['tasks'][key]
        item = coordination._task_projection(db, state, notebook, key, materials, versions)
        item.update(kind=job['kind'], completion_criteria=job['completion_criteria'], source_task=key == origin['task_id'])
        if item['source_task'] and source['terminal_status'] == 'hold':
            item['hold_opinion'] = rejection.Hold.model_validate(family['result']['raw']).model_dump(exclude={'hold'})
        tasks.append(item)
    body = dict(project=project, version=version, origin_kind='stalled_rejection', source=dict(source), dispatch_binding=state['head'],
        task_kind=origin['kind'], action_kind=origin['action_kind'] if source['stage'] == 'task_action' else None,
        question=notebook['question'], minimum_delivery=state['first_reply']['minimum_delivery'],
        materials=materials, source_versions=versions, tasks=tasks, affected_task_ids=affected,
        safe_errors=_safe_family_errors(family), instruction=_instruction(origin['kind'], materials),
        peer_context=_peer_context(db, version, source, origin, state, team._history(db, version)),
        peer_share_scope=_peer_share_scope(db, version, source, origin, state, team._history(db, version), materials, versions))
    return dict(body, schema=decision_schema(body))


def _require_frozen_facts(db, version, packet, family):
    state = team.status(db, version)
    rows = team._history(db, version)
    index = next((index for index, row in enumerate(rows) if row['binding'] == packet['dispatch_binding']), None)
    if index is None:
        raise ValueError('stalled frozen dispatch state has no exact journal prefix')
    frozen_state = team._state(rows[:index + 1])
    notebook = workspace.view(db, state['notebook'])
    origin = family['origin']
    source_job = frozen_state['tasks'].get(origin['task_id'])
    if (source_job is None or packet['task_kind'] != origin['kind'] or packet['task_kind'] != source_job['kind']
            or packet['action_kind'] != (origin['action_kind'] if packet['source']['stage'] == 'task_action' else None)
            or packet['project'] != origin['project'] or packet['question'] != notebook['question']
            or packet['minimum_delivery'] != state['first_reply']['minimum_delivery']
            or packet['safe_errors'] != _safe_family_errors(family) or packet['instruction'] != _instruction(packet['task_kind'], packet['materials'])
            or packet['peer_context'] != _peer_context(db, version, packet['source'], origin, frozen_state, rows[:index + 1])
            or packet['peer_share_scope'] != _peer_share_scope(db, version, packet['source'], origin, frozen_state, rows[:index + 1], packet['materials'], packet['source_versions'])):
        raise ValueError('stalled lead inputs differ from their actual question and safe source')
    needed = set(origin['materials'])
    for item in packet['tasks']:
        needed.update(item['source_scope'])
    scope = coordination._lead_scope(db, version, state, needed)
    if ({ref: value['value'] for ref, value in scope.items()} != packet['materials']
            or {ref: value['version'] for ref, value in scope.items()} != packet['source_versions']):
        raise ValueError('stalled lead material scope changed')
    journal = specialist_rounds.history(db, workspace._subject(state['notebook']))
    for item in packet['tasks']:
        key = item['task_id']
        job = frozen_state['tasks'].get(key)
        if job is None or any(item[name] != job[name] for name in ('role', 'goal', 'refs', 'kind', 'completion_criteria')):
            raise ValueError('stalled task metadata differs from its real task')
        frozen = dict(frozen_state, tasks=dict(frozen_state['tasks']))
        frozen['tasks'][key] = dict(job, state=item['state'], binding=item['request_binding'],
                                   depends_on=item['depends_on'], work_id=item['returned']['work_id'] if item['returned'] else None)
        history_notebook = dict(notebook, progress=dict(notebook['progress']))
        target = 'task/' + key
        history_notebook['progress'].pop(target, None)
        if item['progress']:
            row = next((row for row in journal if row['binding'] == item['progress']['progress_binding']
                        and row['event']['op'] == 'progress' and row['event']['task_id'] == key), None)
            if row is None:
                raise ValueError('stalled task progress has no real saved event')
            history_notebook['progress'][target] = dict(binding=row['binding'], **row['event'])
        if item['returned']:
            work = notebook['work'].get(item['returned']['work_id'])
            if work is None or work['target'] != target:
                raise ValueError('stalled returned opinion belongs to another task')
        expected = coordination._task_projection(db, frozen, history_notebook, key, packet['materials'], packet['source_versions'])
        expected.update(kind=job['kind'], completion_criteria=job['completion_criteria'], source_task=key == origin['task_id'])
        if expected['source_task'] and packet['source']['terminal_status'] == 'hold':
            expected['hold_opinion'] = rejection.Hold.model_validate(family['result']['raw']).model_dump(exclude={'hold'})
        if item != expected:
            raise ValueError('stalled task stage projection differs from its exact saved work and progress')
    return packet


def require_claim(db, version, packet, *, current=True):
    source = _source(packet['source'])
    saved = replay(db, version, source)
    if saved is None or saved['claim'] != packet or packet['version'] != version:
        raise ValueError('stalled packet differs from its exact saved claim')
    family = _family(db, version, source)
    _require_frozen_facts(db, version, packet, family)
    if current:
        _require_editable(db, version, packet, family)
    return packet


def _require_editable(db, version, packet, family):
    from .team_dispatch_summary import _saved
    if _saved(db, version) is not None:
        from .team_work_assignment import continues_current_summary as owner_continues
        from .team_supplement_dispatch import continues_current_summary as supplement_continues
        items = {item['task_id']: item for item in packet['tasks']}
        for task_id in packet['affected_task_ids']:
            item = items.get(task_id)
            if (item is None or not (owner_continues(db, version, task_id, item['request_binding'])
                    or supplement_continues(db, version, task_id, item['request_binding']))):
                raise ValueError('stalled review cannot edit summarized tasks')
    state = team.status(db, version)
    allowed = _affected(db, version, packet['source'], family['origin'])
    if set(packet['affected_task_ids']) - set(allowed):
        raise ValueError('stalled affected task is no longer editable')
    for item in packet['tasks']:
        if item['task_id'] in packet['affected_task_ids']:
            job = state['tasks'][item['task_id']]
            if (item['state'] != job['state'] or item['request_binding'] != job.get('binding')
                    or item['depends_on'] != job['depends_on'] or item['refs'] != job['refs']):
                raise ValueError('stalled affected task facts changed')
    if state['tasks'][family['origin']['task_id']]['binding'] != family['origin']['request_binding']:
        raise ValueError('stalled source task advanced')
    if packet['task_kind'] == 'assistance':
        current = _peer_share_scope(db, version, packet['source'], family['origin'], state,
                                   team._history(db, version), packet['materials'], packet['source_versions'])
        if current != packet['peer_share_scope']:
            raise ValueError('assistance shared parent scope changed before application')


def repair_base(db, version, source):
    source = _source(source)
    record = replay(db, version, source)
    if record is None or record['status'] != 'rejected' or record['repair_binding'] is not None:
        raise ValueError('stalled repair requires its rejected original review')
    return dict(_body(db, version, source, record['claim']['project']), original_claim_binding=record['claim']['binding'])


def require_repair_base(db, version, base, *, current=True):
    record = replay(db, version, base['source'])
    if (record is None or base['version'] != version or base['original_claim_binding'] != record['claim']['binding']):
        raise ValueError('stalled repair base differs from its original review')
    expected_schema = decision_schema(base)
    if (set(base) != set(record['claim']) - {'binding'} | {'original_claim_binding'}
            or base['origin_kind'] != 'stalled_rejection' or base['schema'] != expected_schema):
        raise ValueError('stalled repair base changed its exact safe fields or decision schema')
    family = rejection.replay(db, version, 'stalled_review', record['claim']['binding'])
    frozen = family is not None and any(item['packet']['evidence'] == base for item in family['claims'])
    if not frozen:
        if not current or base != repair_base(db, version, base['source']):
            raise ValueError('stalled repair base has no exact frozen claim')
    _require_frozen_facts(db, version, base, _family(db, version, base['source']))
    if current:
        applying = (record['status'] == 'accepted' and record['application'] is None and family is not None
                    and family['status'] == 'accepted' and record['repair_binding'] == family['claim']['binding']
                    and family['claim']['evidence'] == base)
        if record['status'] != 'rejected' and not applying:
            raise ValueError('stalled original review is no longer awaiting repair')
        _require_editable(db, version, base, _family(db, version, base['source']))
    return base


def receive_repair(db, version, source, *, packet, raw, producer):
    source = _source(source)
    with team._write(db):
        record = replay(db, version, source)
        if (record is None or packet.get('stage') != 'stalled_review' or packet.get('version') != version
                or packet.get('request_binding') != record['claim']['binding'] or packet.get('evidence', {}).get('source') != source):
            raise ValueError('stalled repair has no exact original source and review')
        key = record['claim']['binding']
        family = rejection.replay(db, version, 'stalled_review', key)
        if family is None or not any(item['packet'] == packet for item in family['claims']):
            raise ValueError('stalled repair differs from its exact saved claim')
        rejection._producer(producer, 'repair_stalled_review', rejection.ticket(packet['project'], packet))
        previous = next((row['event'] for row in rejection.history(db, version, 'stalled_review', key)
                         if row['event']['op'] == 'result' and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            rejection.receive(db, version, 'stalled_review', key, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected' if previous['status'] == 'no_progress' else previous['status'], errors=previous.get('errors'))
            return replay(db, version, source)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('stalled repair has no outstanding exact claim')
        base = packet['evidence']
        holding = isinstance(raw, dict) and raw.get('hold') is True
        try:
            with team._write(db):
                require_repair_base(db, version, base, current=True)
                if holding:
                    rejection.Hold.model_validate(raw)
                    decision = None
                else:
                    decision = require_decision(base, raw)
                rejection.receive(db, version, 'stalled_review', key, binding=packet['binding'], raw=raw, producer=producer,
                    status='hold' if holding else 'accepted')
                if not holding:
                    _append(db, version, source, dict(op='repair_accepted', claim_binding=key, repair_binding=packet['binding'],
                        raw=raw, decision=decision, producer=producer))
                    application = _apply(db, version, record['claim'], decision, producer)
                    _append(db, version, source, dict(op='application', claim_binding=key, application=application))
        except (ValueError, KeyError, TypeError) as error:
            rejection.receive(db, version, 'stalled_review', key, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected', errors=rejection.safe_stalled_review_errors(base, raw, error))
        return replay(db, version, source)


def receive(db, version, source, *, binding, raw, producer):
    source = _source(source)
    with team._write(db):
        saved = replay(db, version, source)
        if saved is None or saved['claim']['binding'] != binding:
            raise ValueError('stalled response has no exact claimed request')
        packet = saved['claim']
        rejection._producer(producer, 'review_stalled', ticket(packet))
        if saved['status'] != 'claimed':
            if saved['raw'] != raw or saved['producer'] != producer:
                raise ValueError('conflicting response for the same stalled review')
            return saved
        try:
            decision = require_decision(packet, raw)
            require_claim(db, version, packet, current=True)
            with team._write(db):
                _append(db, version, source, dict(op='accepted', claim_binding=binding, raw=raw, decision=decision, producer=producer))
                application = _apply(db, version, packet, decision, producer)
                _append(db, version, source, dict(op='application', claim_binding=binding, application=application))
        except (ValueError, KeyError, TypeError) as error:
            _append(db, version, source, dict(op='rejected', claim_binding=binding, raw=raw, producer=producer,
                                            safe_errors=rejection.safe_stalled_review_errors(packet, raw, error)))
        return replay(db, version, source)


def _owner_sources(db,version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    found=[]
    for value in specialist_rounds.subject_heads(db, 'team-stalled-review', version):
        subject=value['decision']['subject']
        found.extend(row for row in specialist_rounds.history(db,subject) if row['event']['op']=='owner_source')
    return found


def require_legacy_debt(db,version,source,debt):
    """Only original local facts; actual model attempts remain transport's proof."""
    original=replay(db,version,source)
    expected=[]
    if original is not None:
        if original['status']=='accepted' and original['application'] is not None:
            raise ValueError('settled legacy stalled source cannot be asked again')
        rows=_history(db,version,source)
        result=next((row for row in rows if row['event']['op'] in ('accepted','rejected')),None)
        expected.append(dict(kind='review',subject=_subject(version,source),claim_binding=original['claim']['binding'],
            ticket=ticket(original['claim']),status='accepted' if result and result['event']['op']=='accepted' else 'rejected' if result else 'claimed',
            result_binding=result['binding'] if result else None,safe_errors=result['event'].get('safe_errors') if result else None,hold_opinion=None))
        family=rejection.replay(db,version,'stalled_review',original['claim']['binding'])
        if family:
            history_rows=rejection.history(db,version,'stalled_review',original['claim']['binding'])
            for item in family['claims']:
                packet=item['packet']
                result=next((row for row in history_rows if row['event']['op']=='result' and row['event']['claim_binding']==packet['binding']),None)
                event=result['event'] if result else {}
                expected.append(dict(kind='repair',subject=['team_rejection_v1',version,'stalled_review',original['claim']['binding']],
                    claim_binding=packet['binding'],ticket=item['ticket'],status=event.get('status','claimed'),
                    result_binding=result['binding'] if result else None,safe_errors=event.get('errors'),
                    hold_opinion=(rejection.Hold.model_validate(event['raw']).model_dump(exclude={'hold'}) if event.get('status')=='hold' else None)))
    if not isinstance(debt,list) or len(debt)!=len(expected):
        raise ValueError('stalled owner handoff differs from actual legacy debt')
    for actual,wanted in zip(debt,expected):
        if (set(actual)!=set(wanted)|{'model_status'} or any(actual[k]!=v for k,v in wanted.items())
                or actual['model_status'] not in ('unattempted','unknown','returned','rejected')
                or actual['model_status']=='unknown' or actual['model_status']=='returned' and actual['status']=='claimed'):
            raise ValueError('stalled source has unresolved or conflicting actual legacy debt')
    return deepcopy(debt)


def _owner_parent_inputs(db,version,source,*,scope_memo,visiting):
    from . import team_owner_work as owner
    if not db.in_transaction:
        raise ValueError('stalled parent proof requires an existing database snapshot')
    key=('stalled_parent',version,seal(_source(source)))
    if key in visiting:
        raise ValueError('cyclic stalled parent ancestry')
    family=_family(db,version,source);origin=family['origin']
    if origin['kind']!='assistance':raise ValueError('owner parent inputs require an actual helper family')
    parent=consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])
    if parent['kind']!='owner_stage':raise ValueError('helper source has no actual owner parent')
    request=consultation.view(db,version,origin['request_id'])
    messages=[message for message in request['messages'] if message['op']=='repair_terminal'
        and message['family']==dict(stage=source['stage'],request_binding=source['request_binding'])
        and message['result_binding']==source['terminal_result_binding']]
    if len(messages)!=1:raise ValueError('owner helper source has no exact original terminal')
    terminal=consultation.require_repair_terminal(db,version,origin['request_id'],messages[0]['message_id'])
    if terminal['message']['status']!=source['terminal_status']:raise ValueError('owner helper terminal status changed')
    receipt=owner.require_result(db,version,parent['owner_work_id'],parent['step_binding'])
    packet=owner.require_known_result(db,version,parent['owner_work_id'],parent['step_binding'])['packet']
    if (receipt['output_kind']!='ask_role' or receipt['value']!=request['request']
            or receipt['application']!=dict(kind='ask_role',binding=request['request_binding'])):
        raise ValueError('owner helper source has no actual accepted parent AskRole')
    original=dict(parent=parent,packet=packet,receipt=receipt,terminal=terminal)
    if key in scope_memo:
        saved,value=scope_memo[key]
        if saved!=original:
            raise ValueError('cached stalled parent differs from its exact persisted original')
        return deepcopy(value)
    scope=owner._require_input_scope(db,version,packet,memo=scope_memo,visiting=visiting|{key})
    value=dict(parent_ask=dict(packet=packet,receipt=receipt,input_scope=scope),terminal=terminal)
    scope_memo[key]=(deepcopy(original),deepcopy(value))
    return deepcopy(value)


def _owner_body(db,version,source,project,*,dispatch_binding=None,workspace_binding=None,legacy_debt,scope_memo,visiting):
    """Actual per-step graph at two concrete journal prefixes, never caller facts."""
    from . import team_peer_update_review as peer_review
    family=_family(db,version,source);origin=family['origin']
    rows=team._history(db,version)
    if dispatch_binding is not None:
        matches=[i for i,row in enumerate(rows) if row['binding']==dispatch_binding]
        if len(matches)!=1:raise ValueError('stalled business has no exact dispatch prefix')
        rows=rows[:matches[0]+1]
    state=team._state(rows)
    notebook=(workspace.view_at(db,state['notebook'],workspace_binding) if workspace_binding is not None else workspace.view(db,state['notebook']))
    if origin['project']!=project or state['tasks'][origin['task_id']]['binding']!=origin['request_binding']:
        raise ValueError('stalled owner source differs from its actual failed task step')
    owner_parent=(origin['kind']=='assistance' and consultation.require_parent_origin(db,version,origin['task_id'],origin['request_binding'])['kind']=='owner_stage')
    job=state['tasks'][origin['task_id']]
    if job['state']!='failed':raise ValueError('stalled business requires its actual failed task')
    affected=team._stalled_targets(state['tasks'],state['task_order'],origin['task_id']) if origin['kind']=='primary' else [origin['task_id']]
    needed=set(origin['materials'])
    parent_inputs=_owner_parent_inputs(db,version,source,scope_memo=scope_memo,visiting=visiting) if owner_parent else None
    if parent_inputs:
        needed.update(parent_inputs['parent_ask']['input_scope']['materials'])
        needed.update(parent_inputs['terminal']['source_scope']['materials'])
    require_legacy_debt(db,version,source,legacy_debt)
    debt_scopes=[]
    legacy=replay(db,version,source)
    if legacy is not None:
        debt_scopes.append(legacy['claim'])
        family_debt=rejection.replay(db,version,'stalled_review',legacy['claim']['binding'])
        if family_debt:debt_scopes.extend(item['packet']['evidence'] for item in family_debt['claims'])
    for prior in debt_scopes:needed.update(prior['materials'])
    for job in state['tasks'].values():
        progress=notebook['progress'].get('task/'+job['task_id']);work=notebook['work'].get(job.get('work_id'))
        if progress:needed.update(progress['source_versions']);needed.update(progress['source_scope'])
        if work:needed.update(coordination._scope_of_work(work))
    scope=peer_review._scope_at(db,version,state,notebook,needed)
    materials={ref:item['value'] for ref,item in scope.items()};versions={ref:item['version'] for ref,item in scope.items()}
    if parent_inputs:
        for original in (parent_inputs['parent_ask']['input_scope'],parent_inputs['terminal']['source_scope']):
            if any(materials.get(ref)!=value or versions.get(ref)!=original['source_versions'][ref] for ref,value in original['materials'].items()):
                raise ValueError('owner helper source changed its full parent or terminal input')
    if any(materials.get(ref)!=value or versions.get(ref)!=prior['source_versions'][ref]
           for prior in debt_scopes for ref,value in prior['materials'].items()):
        raise ValueError('stalled owner omits or changes the complete actual legacy input scope')
    tasks=[]
    for key in state['task_order']:
        job=state['tasks'][key]
        item=coordination._task_projection(db,state,notebook,key,materials,versions)
        item.update(kind=job['kind'],completion_criteria=job['completion_criteria'],source_task=key==origin['task_id'])
        if item['source_task'] and source['terminal_status']=='hold':
            item['hold_opinion']=rejection.Hold.model_validate(family['result']['raw']).model_dump(exclude={'hold'})
        tasks.append(item)
    body=dict(project=project,version=version,origin_kind='stalled_rejection',source=_source(source),dispatch_binding=state['head'],
        workspace_binding=notebook['head'],task_order=list(state['task_order']),task_kind=origin['kind'],
        action_kind=origin['action_kind'] if source['stage']=='task_action' else None,question=notebook['question'],
        minimum_delivery=(state['first_reply']['minimum_delivery'] if state['first_reply'] is not None else None),materials=materials,source_versions=versions,tasks=tasks,
        affected_task_ids=affected,safe_errors=_safe_family_errors(family),instruction=_instruction(origin['kind'], materials),
        peer_context=_peer_context(db,version,source,origin,state,rows,scope_memo=scope_memo,visiting=visiting),
        peer_share_scope=_peer_share_scope(db,version,source,origin,state,rows,materials,versions))
    return dict(body,schema=decision_schema(body))


def capture_owner_source(db,version,source,project,*,legacy_debt):
    source=_source(source)
    with team._write(db):
        existing=[row for row in _owner_sources(db,version) if row['event']['packet']['source']==source]
        if existing:
            if len(existing)!=1:raise ValueError('duplicate stalled owner source')
            return require_owner_source(db,version,existing[0]['binding'])
        debt=require_legacy_debt(db,version,source,legacy_debt)
        body=_owner_body(db,version,source,project,legacy_debt=debt,scope_memo={},visiting=frozenset());packet=dict(body,binding=seal(body))
        event=dict(op='owner_source',episode_binding=seal(['team_stalled_owner_episode',project,version,source]),packet=packet,legacy_debt=debt)
        binding=_append(db,version,source,event)
        return require_owner_source(db,version,binding)


def require_owner_source(db,version,source_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_owner_source(db,version,source_binding,memo={},visiting=frozenset())


def _require_owner_source(db,version,source_binding,*,memo,visiting):
    if not db.in_transaction:
        raise ValueError('stalled source proof requires an existing database snapshot')
    key=('stalled_source',version,source_binding)
    if key in visiting:
        raise ValueError('cyclic stalled source ancestry')
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        raise ValueError('stalled owner requires its actual source snapshot')
    located=db.execute('SELECT target.subject,target.body FROM specialist_rounds AS target '
        'JOIN specialist_rounds AS head ON head.subject=target.subject AND head.seq=1 '
        'WHERE target.binding=?',(source_binding,)).fetchone()
    if located is None:
        raise ValueError('stalled owner requires its actual source snapshot')
    subject=json.loads(located[1])['decision']['subject']
    if (not isinstance(subject,list) or subject[:2]!=['team-stalled-review',version]
            or located[0]!=seal(subject)):
        raise ValueError('stalled owner source belongs to another subject or version')
    # The unique binding only locates the subject. Its complete original chain
    # must still be verified, including on a caller's memo hit.
    found=[row for row in specialist_rounds.history(db,subject)
           if row['binding']==source_binding and row['event']['op']=='owner_source']
    if len(found)!=1:raise ValueError('stalled owner requires its actual source snapshot')
    row,=found;e=row['event'];packet=e['packet']
    if key in memo:
        if memo[key]!=row:
            raise ValueError('cached stalled source differs from its exact persisted original')
        return deepcopy(row)
    body=_owner_body(db,version,packet['source'],packet['project'],dispatch_binding=packet['dispatch_binding'],workspace_binding=packet['workspace_binding'],legacy_debt=e['legacy_debt'],scope_memo=memo,visiting=visiting|{key})
    from . import team_owner_work as owner
    frozen=owner.frozen_business_contract(db,version,dict(stage='stalled_review',request_binding=e['episode_binding']),
        packet['project'],source_binding=source_binding,source_packet=packet)
    if frozen is not None:body.update(frozen)
    if packet!=dict(body,binding=seal(body)) or e['episode_binding']!=seal(['team_stalled_owner_episode',packet['project'],version,packet['source']]):
        raise ValueError('stalled source snapshot changed its complete real prefix')
    require_legacy_debt(db,version,packet['source'],e['legacy_debt'])
    memo[key]=deepcopy(row)
    return deepcopy(row)
