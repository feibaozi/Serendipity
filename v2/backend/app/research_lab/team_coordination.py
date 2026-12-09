"""Lead decisions over existing tasks, recorded in the existing append-only journals."""
from copy import deepcopy
from graphlib import TopologicalSorter
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from . import specialist_rounds, team_dispatch as team, team_workspace as workspace
from .planning import Contract, canonical, seal


class CoordinationRequest(Contract):
    kind: Literal['dependency', 'priority', 'no_progress']
    requirement: str = Field(min_length=1, max_length=2000)
    impact: str = Field(min_length=1, max_length=2000)
    related_task_ids: list[str] = Field(min_length=1)
    refs: list[str]

    @model_validator(mode='after')
    def concrete_request(self):
        if (not self.requirement.strip() or not self.impact.strip()
                or any(not value.strip() for value in self.related_task_ids)
                or len(set(self.related_task_ids)) != len(self.related_task_ids)
                or len(set(self.refs)) != len(self.refs)):
            raise ValueError('coordination requires distinct existing tasks and a concrete requirement')
        return self


class Dependency(Contract):
    task_id: str = Field(min_length=1)
    depends_on: list[str]

    @model_validator(mode='after')
    def distinct_dependencies(self):
        if len(set(self.depends_on)) != len(self.depends_on) or self.task_id in self.depends_on:
            raise ValueError('duplicate or self task dependency')
        return self


class Decision(Contract):
    action: Literal['revise_dependencies', 'set_order', 'stop_affected']
    reason: str = Field(min_length=1, max_length=2000)
    dependencies: list[Dependency]
    task_order: list[str]
    stopped_task_ids: list[str]

    @model_validator(mode='after')
    def one_action(self):
        fields = dict(revise_dependencies=self.dependencies, set_order=self.task_order,
                      stop_affected=self.stopped_task_ids)
        if (not self.reason.strip() or not fields[self.action]
                or any(value for action, value in fields.items() if action != self.action)
                or len({item.task_id for item in self.dependencies}) != len(self.dependencies)
                or len(set(self.task_order)) != len(self.task_order)
                or len(set(self.stopped_task_ids)) != len(self.stopped_task_ids)):
            raise ValueError('coordination decision requires exactly one explicit action')
        return self


from .team_execution_errors import RoleContractRejected

def _subject(version, case_id):
    return ['team_coordination_v1', version, case_id]


def _append(db, version, case_id, rows, event):
    subject = _subject(version, case_id)
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=subject), event=event)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)',
               (seal(subject), len(rows) + 1, seal(body), canonical(body)))


def _origin(db, version, case_id):
    matches = [row for row in team._history(db, version)
               if row['event']['op'] == 'coordination_request' and row['event']['case_id'] == case_id]
    if len(matches) != 1:
        raise ValueError('coordination case has no unique original request')
    return matches[0]


def replay(db, version, case_id):
    origin = _origin(db, version, case_id)
    result = dict(case_id=case_id, request=origin['event'], request_binding=origin['binding'],
                  claim=None, raw=None, decision=None, reason=None, status='pending',
                  repair_binding=None, effective_raw=None, effective_producer=None, repairs=[],
                  continuation_binding=None, effective_origin=None, continuations=[], owner_start=None)
    for row in specialist_rounds.history(db, _subject(version, case_id)):
        event = row['event']
        if event['op'] == 'claim' and result['claim'] is None:
            packet = event['packet']
            if packet['binding'] != seal({k: v for k, v in packet.items() if k != 'binding'}):
                raise ValueError('coordination claim changed')
            result.update(claim=packet, status='claimed')
        elif event['op'] == 'owner_started' and result['status'] == 'claimed' and result['owner_start'] is None:
            expected_origin = dict(stage='coordination', case_id=case_id, request_binding=result['request_binding'])
            expected_activation = dict(stage='coordination', request_binding=result['claim']['binding'], entry='initial')
            project = team._history(db, version)[0]['event']['project']
            if (set(event) != {'op', 'claim_binding', 'owner_work_id', 'stage_origin', 'activation'}
                    or event['claim_binding'] != result['claim']['binding']
                    or event['stage_origin'] != expected_origin or event['activation'] != expected_activation
                    or event['owner_work_id'] != seal([project, version, expected_origin])):
                raise ValueError('initial coordination owner differs from its actual local claim')
            result['owner_start'] = dict(event, binding=row['binding'])
        elif event['op'] == 'owner_applied' and result['status'] == 'claimed' and result['owner_start'] is not None:
            if (event['original_claim_binding'] != result['claim']['binding']
                    or event['owner_work_id'] != result['owner_start']['owner_work_id']
                    or event['effective_origin'] != 'owner_work'):
                raise ValueError('initial coordination owner decision differs from its actual episode')
            result['continuations'].append(dict(event, binding=row['binding']))
            result.update(status='applied', decision=event['decision'], effective_raw=event['decision'],
                effective_producer=event['producer'], continuation_binding=event['continuation_binding'], effective_origin='owner_work')
        elif event['op'] in ('applied', 'rejected') and result['status'] == 'claimed':
            if event['claim_binding'] != result['claim']['binding']:
                raise ValueError('coordination reply differs from its original claim')
            result.update(raw=event['raw'], decision=event.get('decision'), reason=event.get('reason'),
                          status=event['op'])
            if event['op'] == 'applied':
                result['effective_raw'] = event['raw']
                result['effective_origin'] = 'original'
        elif event['op'] == 'repair_applied' and result['status'] == 'rejected':
            if (event['original_claim_binding'] != result['claim']['binding']
                    or not event['repair_binding'] or event['raw'] != event['decision']):
                raise ValueError('coordination repair differs from its original case')
            result['repairs'].append(dict(event, binding=row['binding']))
            result.update(status='applied', decision=event['decision'], effective_raw=event['raw'],
                          effective_producer=event['producer'], repair_binding=event['repair_binding'], effective_origin='repair')
        elif event['op'] == 'continuation_applied' and result['status'] == 'rejected':
            if event['original_claim_binding'] != result['claim']['binding'] or event['effective_origin'] != 'owner_continuation':
                raise ValueError('coordination continuation changed its original case')
            result['continuations'].append(dict(event, binding=row['binding']))
            result.update(status='applied', decision=event['decision'], effective_raw=event['decision'],
                effective_producer=event['producer'], continuation_binding=event['continuation_binding'], effective_origin='owner_continuation')
        else:
            raise ValueError('invalid coordination journal event')
    state = team.status(db, version)
    requester = state['tasks'][result['request']['task_id']]
    result['superseded'] = result['status'] != 'applied' and (
        requester['state'] != 'awaiting_coordination' or requester.get('coordination_case') != case_id)
    result['superseded_reason'] = 'requester_no_longer_waiting_for_case' if result['superseded'] else None
    return result


def pending(db, version):
    state = team.status(db, version)
    return [case_id for case_id, case in state['coordinations'].items()
            if case['decision'] is None and not case.get('rejected')
            and state['tasks'][case['request']['task_id']]['state'] == 'awaiting_coordination'
            and replay(db, version, case_id)['status'] in ('pending', 'claimed')]


def submit(db, version, task_id, *, binding, request, action_receipt=None):
    request = CoordinationRequest.model_validate(request).model_dump()
    case_id = seal([version, task_id, binding, request])
    with team._write(db):
        rows = team._history(db, version)
        previous = next((row['event'] for row in rows if row['event']['op'] == 'coordination_request'
                         and row['event']['case_id'] == case_id), None)
        if previous is not None:
            if previous['action_receipt'] != action_receipt:
                raise ValueError('coordination request differs from its actual action receipt')
            return dict(case_id=case_id, task_id=task_id)
        state = team._state(rows)
        sent = team._sent(rows, task_id)
        job = state['tasks'].get(task_id)
        if not sent or not job or job['state'] != 'dispatched' or sent['request']['binding'] != binding:
            raise ValueError('coordination request has no current original task step')
        if set(request['related_task_ids']) - state['tasks'].keys():
            raise RoleContractRejected('coordination request names an unregistered task')
        from .team_consultation import origin_scope
        materials, versions, turn = origin_scope(db, version, sent)
        if set(request['refs']) - materials.keys():
            raise RoleContractRejected('coordination request cites outside its actual visible scope')
        team.roles._require_current(db, sent['task'])
        event = dict(op='coordination_request', task_id=task_id, binding=binding, case_id=case_id,
                     request=request, materials=materials, source_versions=versions, origin_tool_turn=turn,
                     action_receipt=action_receipt)
        team._append(db, version, rows, event)
    return dict(case_id=case_id, task_id=task_id)


def _scope_of_work(work):
    scope = {ref: dict(value=value, version=work['packet']['material_versions'][ref])
             for ref, value in work['packet']['materials'].items()}
    scope.update(work['source_scope'])
    return scope


def _lead_scope(db, version, state, needed):
    """The lead's reviewed seed is the upper bound for every derived source root."""
    from app.api import research_team_tools as tools
    from . import team_consultation

    journal = specialist_rounds.history(db, workspace._subject(state['notebook']))
    seed = journal[0]
    notebook = workspace.view(db, state['notebook'])
    scope = {ref: dict(value=value, version=seed['binding']) for ref, value in seed['event']['sources'].items()}
    dispatches = [row['event'] for row in team._history(db, version) if row['event']['op'] == 'dispatch']

    def include(ref, visiting):
        if ref in visiting:
            raise ValueError('cyclic coordination evidence')
        if ref in scope:
            return
        if ref.startswith(('tool:', 'prototype:')):
            source = tools.validate_source(db, version, ref)
            origin = next((event for event in dispatches if event['task_id'] == source['task_id']
                           and event['request']['binding'] == source['request_binding']), None)
            if origin is None:
                raise ValueError('coordination tool source has no original task')
            values, versions = origin['task']['materials'], origin['source_versions']
        elif ref.startswith('peer:'):
            record = team_consultation.view(db, version, ref.removeprefix('peer:'))
            if record is None or record['answer'] is None or notebook['sources'].get(ref) != canonical(record['answer']['reply']):
                raise ValueError('coordination peer source has no original answer')
            actual = team_consultation.answer_scope(db, version, ref.removeprefix('peer:'))
            values, versions = actual['materials'], actual['source_versions']
        else:
            raise ValueError('coordination evidence is outside the lead reviewed seed')
        for key, value in values.items():
            include(key, visiting | {ref})
            if scope[key] != dict(value=value, version=versions[key]):
                raise ValueError('coordination derived source root changed')
        scope[ref] = dict(value=notebook['sources'][ref], version=notebook['source_versions'][ref])

    for ref in needed:
        include(ref, set())
    for ref, source in scope.items():
        if (notebook['sources'].get(ref) != source['value']
                or notebook['source_versions'].get(ref) != source['version']):
            raise ValueError('coordination reviewed source version changed')
    return scope


def _task_projection(db, state, notebook, task_id, materials, versions):
    job = state['tasks'][task_id]
    item = {key: job[key] for key in ('task_id', 'role', 'goal', 'state', 'depends_on', 'refs')}
    item.update(request_binding=job.get('binding'), progress=None, returned=None, source_scope={}, evidence_visibility='visible')
    progress = notebook['progress'].get('task/' + task_id)
    work = notebook['work'].get(job.get('work_id'))
    sources = {}
    if progress:
        sources.update({ref: dict(value=notebook['sources'][ref], version=value)
                        for ref, value in progress['source_versions'].items()})
        sources.update(progress['source_scope'])
    if work:
        sources.update(_scope_of_work(work))
    visible = all(materials.get(ref) == source['value'] and versions.get(ref) == source['version']
                  for ref, source in sources.items())
    if not visible:
        item.update(evidence_visibility='outside_request_scope',
                    evidence_scope_hash=seal(sources), work_id=job.get('work_id'))
        return item
    item['source_scope'] = sources
    if progress:
        item['progress'] = dict(progress_binding=progress['binding'], **progress['progress'])
    if work:
        reply = work['raw']['proposal']
        item['returned'] = dict(work_id=work['id'], proposal=work['proposal'],
                                limits=reply.get('limits', []), evidence_refs=work['refs'])
    return item


def _base(db, version, record, state, *, notebook=None):
    request = record['request']
    case_id = record['case_id']
    notebook = workspace.view(db, state['notebook']) if notebook is None else notebook
    keys = set(request['request']['related_task_ids']) | {request['task_id']}
    needed = set(request['materials'])
    for key in keys:
        progress = notebook['progress'].get('task/' + key)
        work = notebook['work'].get(state['tasks'][key].get('work_id'))
        if progress:
            needed.update(progress['source_versions'])
            needed.update(progress['source_scope'])
        if work:
            needed.update(_scope_of_work(work))
    scope = _lead_scope(db, version, state, needed)
    materials = {ref: source['value'] for ref, source in scope.items()}
    source_versions = {ref: source['version'] for ref, source in scope.items()}
    tasks = [_task_projection(db, state, notebook, key, materials, source_versions)
             for key in state['task_order'] if key in keys]
    schema = Decision.model_json_schema()
    editable = [item['task_id'] for item in tasks if item['state'] in ('waiting', 'ready', 'awaiting_coordination')]
    dependencies = sorted(keys | {parent for item in tasks if item['task_id'] in editable for parent in item['depends_on']})
    schema['properties']['task_order']['items'] = {'type': 'string', 'enum': editable}
    schema['properties']['stopped_task_ids']['items'] = {'type': 'string', 'enum': editable}
    schema['$defs']['Dependency']['properties']['task_id']['enum'] = editable
    schema['$defs']['Dependency']['properties']['depends_on']['items'] = {'type': 'string', 'enum': dependencies}
    body = dict(version=version, case_id=case_id, question=notebook['question'],
                minimum_delivery=state['first_reply']['minimum_delivery'],
                requester=dict(task_id=request['task_id'], role=state['tasks'][request['task_id']]['role'],
                               binding=request['binding']), origin_request_binding=record['request_binding'],
                request=request['request'], materials=materials, source_versions=source_versions,
                origin_tool_turn=request['origin_tool_turn'], tasks=tasks,
                task_order=[key for key in state['task_order'] if key in keys],
                instruction='只协调既有相关任务。保留在途与已提交结果；不批准计算，不替用户结项。只返回Decision JSON。',
                schema=schema)
    return body


def prepare(db, version, case_id):
    with team._write(db):
        record = replay(db, version, case_id)
        if record['claim'] is not None:
            return record['claim']
        if case_id not in pending(db, version):
            raise ValueError('coordination case is not pending')
        body = _base(db, version, record, team.status(db, version))
        packet = dict(body, binding=seal(body))
        rows = specialist_rounds.history(db, _subject(version, case_id))
        _append(db, version, case_id, rows, dict(op='claim', packet=packet))
        return packet



def select_owner_episode(db, version, project, case_id):
    """Start normal coordination in durable owner work; legacy claims are read-only."""
    with team._write(db):
        if team._history(db, version)[0]['event']['project'] != project:
            raise ValueError('coordination owner belongs to another project')
        record = replay(db, version, case_id)
        if record['status'] == 'applied' or record['superseded']:
            return None
        started = record['owner_start']
        if started is not None:
            return {key: deepcopy(started[key]) for key in ('stage_origin', 'activation', 'owner_work_id')}
        if record['status'] != 'pending':
            return None
        claim = prepare(db, version, case_id)
        origin = dict(stage='coordination', case_id=case_id, request_binding=record['request_binding'])
        activation = dict(stage='coordination', request_binding=claim['binding'], entry='initial')
        episode = dict(stage_origin=origin, activation=activation, owner_work_id=seal([project, version, origin]))
        rows = specialist_rounds.history(db, _subject(version, case_id))
        _append(db, version, case_id, rows, dict(op='owner_started', claim_binding=claim['binding'], **episode))
        return episode

def _require_requester(state, record):
    requester = state['tasks'].get(record['request']['task_id'])
    if (requester is None or requester['state'] != 'awaiting_coordination'
            or requester.get('coordination_case') != record['case_id']):
        raise ValueError('coordination requester is no longer waiting for this case')


def repair_base(db, version, case_id):
    record = replay(db, version, case_id)
    if record['status'] != 'rejected' or record['claim'] is None:
        raise ValueError('coordination repair requires its rejected original claim')
    state = team.status(db, version)
    _require_requester(state, record)
    body = _base(db, version, record, state)
    return dict(body, original_claim_binding=record['claim']['binding'])


def require_repair_base(db, version, base, *, current=True):
    from . import team_rejection

    record = replay(db, version, base['case_id'])
    if record['claim'] is None or base.get('original_claim_binding') != record['claim']['binding']:
        raise ValueError('repair base does not match its original coordination claim')
    if current:
        if base != repair_base(db, version, base['case_id']):
            raise ValueError('coordination repair facts changed before send')
    else:
        family = team_rejection.replay(db, version, 'coordination', record['claim']['binding'])
        if family is None or not any(item['packet']['evidence'] == base for item in family['claims']):
            raise ValueError('coordination repair base has no exact frozen claim')
        _require_facts(db, version, record, base)
    return base


def require_current_claim(db, version, packet, *, current=True):
    record = replay(db, version, packet['case_id'])
    if record['claim'] != packet:
        raise ValueError('coordination packet differs from its original claim')
    if current and record['status'] == 'claimed':
        _require_requester(team.status(db, version), record)
    return _require_facts(db, version, record, packet)


def _require_facts(db, version, record, packet):
    state = team.status(db, version)
    requester = state['tasks'][record['request']['task_id']]
    notebook = workspace.view(db, state['notebook'])
    needed = set(record['request']['materials'])
    for item in packet['tasks']:
        job = state['tasks'].get(item['task_id'])
        if job is None or any(item[key] != job[key] for key in ('role', 'goal', 'refs')):
            raise ValueError('coordination task metadata differs from the registered task')
        needed.update(item['source_scope'])
    scope = _lead_scope(db, version, state, needed)
    if ({ref: source['value'] for ref, source in scope.items()} != packet['materials']
            or {ref: source['version'] for ref, source in scope.items()} != packet['source_versions']):
        raise ValueError('coordination lead materials differ from the authorized seed and stage sources')
    for ref, value in packet['materials'].items():
        if (notebook['sources'].get(ref) != value
                or notebook['source_versions'].get(ref) != packet['source_versions'][ref]):
            raise ValueError('coordination origin source changed')
    for item in packet['tasks']:
        actual_scope = {}
        for ref, source in item['source_scope'].items():
            if (notebook['sources'].get(ref) != source['value']
                    or notebook['source_versions'].get(ref) != source['version']):
                raise ValueError('coordination task evidence source changed')
        if item['returned']:
            work = notebook['work'].get(item['returned']['work_id'])
            if (work is None or work['target'] != 'task/' + item['task_id']
                    or any(item['source_scope'].get(ref) != source for ref, source in _scope_of_work(work).items())
                    or item['returned'] != dict(work_id=work['id'], proposal=work['proposal'],
                        limits=work['raw']['proposal'].get('limits', []), evidence_refs=work['refs'])):
                raise ValueError('coordination returned-work projection changed')
            actual_scope.update(_scope_of_work(work))
        if item['progress']:
            rows = specialist_rounds.history(db, workspace._subject(notebook['project']))
            progress = next((row for row in rows if row['binding'] == item['progress']['progress_binding']
                             and row['event']['op'] == 'progress'), None)
            if (progress is None or progress['event']['task_id'] != item['task_id']
                    or item['progress'] != dict(progress_binding=progress['binding'], **progress['event']['progress'])):
                raise ValueError('coordination progress projection changed')
            for ref, value in progress['event']['source_versions'].items():
                actual_scope[ref] = dict(value=notebook['sources'][ref], version=value)
            actual_scope.update(progress['event']['source_scope'])
        if item['source_scope'] != actual_scope:
            raise ValueError('coordination stage scope differs from the exact saved work and progress')
    return packet


def apply_decision(jobs, order, request, decision):
    """Pure replay of scheduling effects; the caller validates notebook visibility first."""
    decision = Decision.model_validate(decision).model_dump()
    requester = request['task_id']
    scope = set(request['request']['related_task_ids']) | {requester}
    edited = ({item['task_id'] for item in decision['dependencies']} if decision['action'] == 'revise_dependencies'
              else set(decision['task_order']) if decision['action'] == 'set_order' else set(decision['stopped_task_ids']))
    if edited - scope or any(key not in jobs or jobs[key]['state'] not in
                             ('waiting', 'ready', 'awaiting_coordination') for key in edited):
        raise ValueError('coordination cannot edit unrelated, in-flight or submitted tasks')
    graph = {key: list(job['depends_on']) for key, job in jobs.items()}
    for item in decision['dependencies']:
        if set(item['depends_on']) - jobs.keys():
            raise ValueError('coordination dependency names an unregistered task')
        if set(item['depends_on']) - set(graph[item['task_id']]) - scope:
            raise ValueError('coordination dependency names a task outside this case')
        graph[item['task_id']] = item['depends_on']
        for parent in item['depends_on']:
            if set(jobs[parent]['refs']) - {'_question'} - set(jobs[item['task_id']]['refs']):
                raise ValueError('coordination dependency exceeds the shared material scope')
    tuple(TopologicalSorter(graph).static_order())
    for item in decision['dependencies']:
        jobs[item['task_id']]['depends_on'] = item['depends_on']
        if 'review_dependencies' in jobs[item['task_id']]:
            jobs[item['task_id']]['review_dependencies'] = [parent for parent in jobs[item['task_id']]['review_dependencies']
                                                          if parent in item['depends_on']]
    if decision['action'] == 'set_order':
        chosen = iter(decision['task_order'])
        selected = set(decision['task_order'])
        order[:] = [next(chosen) if key in selected else key for key in order]
    for key in decision['stopped_task_ids']:
        jobs[key]['state'] = 'stopped'
    if jobs[requester]['state'] == 'awaiting_coordination':
        jobs[requester]['state'] = 'waiting'


def _application(db, version, record, packet, raw):
    state = team.status(db, version)
    _require_requester(state, record)
    _require_facts(db, version, record, packet)
    decision = Decision.model_validate(raw).model_dump()
    snapshot = deepcopy(state['tasks'])
    order = list(state['task_order'])
    apply_decision(snapshot, order, record['request'], decision)
    claimed = {item['task_id']: item for item in packet['tasks']}
    edited = ({item['task_id'] for item in decision['dependencies']} if decision['action'] == 'revise_dependencies'
              else set(decision['task_order']) if decision['action'] == 'set_order'
              else set(decision['stopped_task_ids']))
    if any(claimed[key]['state'] not in ('waiting', 'ready', 'awaiting_coordination')
           or state['tasks'][key]['depends_on'] != claimed[key]['depends_on']
           or state['tasks'][key].get('binding') != claimed[key]['request_binding'] for key in edited):
        raise ValueError('editable coordination task changed after the claim')
    if decision['action'] == 'set_order':
        selected = set(decision['task_order'])
        if ([key for key in state['task_order'] if key in selected]
                != [key for key in packet['task_order'] if key in selected]):
            raise ValueError('editable coordination order changed after the claim')
    notebook = workspace.view(db, state['notebook'])
    for item in decision['dependencies']:
        team._dependency_peer_refs(db, version, snapshot[item['task_id']],
                                   dict(state, tasks=snapshot), notebook, allow_pending=True)
    return decision


def receive(db, version, case_id, *, binding, raw):
    with team._write(db):
        record = replay(db, version, case_id)
        if record['claim'] is None or record['claim']['binding'] != binding:
            raise ValueError('coordination reply has no exact claim')
        if record['status'] in ('applied', 'rejected'):
            if record['raw'] != raw:
                raise ValueError('conflicting coordination reply')
            return team.status(db, version)
        rows = specialist_rounds.history(db, _subject(version, case_id))
        state = team.status(db, version)
        try:
            require_current_claim(db, version, record['claim'])
            decision = _application(db, version, record, record['claim'], raw)
        except (ValueError, KeyError, TypeError) as exc:
            reason = 'Invalid coordination decision contract' if isinstance(exc, ValidationError) else str(exc)
            _append(db, version, case_id, rows, dict(op='rejected', claim_binding=binding, raw=raw, reason=reason))
            team._append(db, version, team._history(db, version), dict(op='coordination_rejected',
                task_id=record['request']['task_id'], case_id=case_id, claim_binding=binding, reason=reason))
        else:
            _append(db, version, case_id, rows, dict(op='applied', claim_binding=binding, raw=raw, decision=decision))
            team._append(db, version, team._history(db, version), dict(op='coordination_decision',
                task_id=record['request']['task_id'], case_id=case_id, claim_binding=binding, decision=decision))
        return team.status(db, version)


def receive_repair(db, version, case_id, *, packet, raw, producer):
    """Receive one exact owner's repair and apply its effect in the same savepoint."""
    from . import team_rejection

    with team._write(db):
        record = replay(db, version, case_id)
        original = record['claim']
        if (original is None or packet.get('stage') != 'coordination' or packet.get('version') != version
                or packet.get('request_binding') != original['binding']
                or packet.get('evidence', {}).get('case_id') != case_id):
            raise ValueError('coordination repair has no exact original case')
        family = team_rejection.replay(db, version, 'coordination', original['binding'])
        saved = next((item['packet'] for item in family['claims'] if item['packet'] == packet), None) if family else None
        if saved is None:
            raise ValueError('coordination repair differs from its saved claim')
        team_rejection._producer(producer, 'repair_coordination', team_rejection.ticket(packet['project'], packet))
        history = team_rejection.history(db, version, 'coordination', original['binding'])
        previous = next((row['event'] for row in history if row['event']['op'] == 'result'
                         and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            team_rejection.receive(db, version, 'coordination', original['binding'], binding=packet['binding'],
                raw=raw, producer=producer, status='rejected' if previous['status'] == 'no_progress' else previous['status'],
                errors=previous.get('errors'))
            return team.status(db, version)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('coordination repair is not the outstanding claim')
        base = packet['evidence']
        holding = isinstance(raw, dict) and raw.get('hold') is True
        try:
            require_repair_base(db, version, base, current=False)
            _require_requester(team.status(db, version), record)
            if holding:
                team_rejection.Hold.model_validate(raw)
                decision = None
            else:
                decision = _application(db, version, record, base, raw)
        except (ValueError, KeyError, TypeError) as exc:
            team_rejection.receive(db, version, 'coordination', original['binding'], binding=packet['binding'],
                raw=raw, producer=producer, status='rejected',
                errors=team_rejection.safe_coordination_errors(base, raw, exc))
        else:
            team_rejection.receive(db, version, 'coordination', original['binding'], binding=packet['binding'],
                raw=raw, producer=producer, status='hold' if holding else 'accepted')
            if not holding:
                rows = specialist_rounds.history(db, _subject(version, case_id))
                _append(db, version, case_id, rows, dict(op='repair_applied',
                    original_claim_binding=original['binding'], repair_binding=packet['binding'],
                    raw=raw, decision=decision, producer=producer))
                team._append(db, version, team._history(db, version), dict(op='coordination_repair_decision',
                    task_id=record['request']['task_id'], case_id=case_id, claim_binding=original['binding'],
                    repair_binding=packet['binding'], decision=decision))
        return team.status(db, version)


def require_owner_origin(db, version, stage_origin):
    if not isinstance(stage_origin, dict) or set(stage_origin) != {'stage', 'case_id', 'request_binding'} or stage_origin['stage'] != 'coordination':
        raise ValueError('owner work supports only an explicit coordination stage origin')
    record = replay(db, version, stage_origin['case_id'])
    if record['request_binding'] != stage_origin['request_binding'] or record['claim'] is None:
        raise ValueError('owner coordination origin differs from its actual request')
    return record


def owner_business_request(db, version, stage_origin, *, dispatch_binding=None):
    record = require_owner_origin(db, version, stage_origin)
    rows = team._history(db, version)
    if dispatch_binding is not None:
        index = next((index for index, row in enumerate(rows) if row['binding'] == dispatch_binding), None)
        if index is None:
            raise ValueError('owner business request has no exact dispatch prefix')
        rows = rows[:index + 1]
    state = team._state(rows)
    notebook = deepcopy(workspace.view(db, state['notebook']))
    # Stage facts belong to this dispatch prefix, not a later unrelated notebook head.
    notebook['progress'] = {}
    entries = {row['binding']: row for row in specialist_rounds.history(db, workspace._subject(state['notebook']))}
    for row in rows:
        event = row['event']
        if event['op'] == 'checkpoint':
            saved = entries.get(event['progress_binding'])
            if saved is None or saved['event']['op'] != 'progress':
                raise ValueError('owner business progress has no exact workspace record')
            notebook['progress'][saved['event']['target']] = dict(saved['event'], binding=saved['binding'])
    body = dict(_base(db, version, record, state, notebook=notebook), dispatch_binding=state['head'])
    return dict(body, binding=seal(body))


def require_owner_business_request(db, version, stage_origin, business, *, current=True):
    actual = owner_business_request(db, version, stage_origin, dispatch_binding=business['dispatch_binding'])
    if business != actual:
        raise ValueError('owner business request differs from its actual frozen task facts')
    if current:
        record = require_owner_origin(db, version, stage_origin)
        if record['status'] != 'claimed' or record['owner_start'] is None:
            raise ValueError('initial coordination owner is no longer current')
        _require_requester(team.status(db, version), record)
    return business


def receive_continuation(db, version, case_id, owner_receipt):
    from . import team_owner_work as owner
    with team._write(db):
        receipt = owner.require_result(db, version, owner_receipt['owner_work_id'], owner_receipt['step_binding'])
        if receipt != owner_receipt or receipt['output_kind'] != 'business_decision':
            raise ValueError('coordination continuation requires its exact accepted owner decision')
        state = owner.replay(db, version, receipt['owner_work_id'])
        packet = next(step['packet'] for step in state['steps'] if step['packet']['binding'] == receipt['step_binding'])
        if packet['stage_origin']['case_id'] != case_id:
            raise ValueError('owner continuation belongs to another coordination case')
        record = require_owner_origin(db, version, packet['stage_origin'])
        previous = [row for row in team._history(db, version) if row['event']['op'] == 'coordination_owner_decision'
                    and row['event']['owner_step_binding'] == receipt['step_binding']]
        if previous:
            if previous[0]['event']['decision'] != receipt['value'] or previous[0]['event']['producer'] != receipt['producer']:
                raise ValueError('conflicting owner coordination continuation')
            return previous[0]['binding']
        if packet['activation'].get('entry') != 'initial' or record['owner_start'] is None:
            raise ValueError('historical coordination continuation is read-only')
        owner.require_step(db, version, packet, current=True)
        business = require_owner_business_request(db, version, packet['stage_origin'], packet['current_business_request'], current=True)
        full_scope = owner.require_input_scope(db, version, packet)
        decision = _application(db, version, record, business, receipt['value'])
        scope_hash = seal(dict(materials=full_scope['materials'], source_versions=full_scope['source_versions']))
        event = dict(op='owner_applied', original_claim_binding=record['claim']['binding'],
            owner_work_id=receipt['owner_work_id'], owner_step_binding=receipt['step_binding'],
            continuation_binding=receipt['result_binding'], business_request_binding=packet['business_request_binding'],
            input_scope_fingerprint=scope_hash, decision=decision, producer=receipt['producer'], effective_origin='owner_work')
        _append(db, version, case_id, specialist_rounds.history(db, _subject(version, case_id)), event)
        team._append(db, version, team._history(db, version), dict(event, op='coordination_owner_decision',
            task_id=record['request']['task_id'], case_id=case_id, claim_binding=record['claim']['binding']))
        return team._history(db, version)[-1]['binding']
