"""Work-bound lead review of actual unseen peer messages in the existing journal."""
from copy import deepcopy
import json
from typing import Annotated, Literal

from pydantic import Field, RootModel, ValidationError, model_validator

from . import specialist_rounds, team_coordination as coordination, team_consultation as peer
from . import team_dispatch as team, team_rejection as rejection, team_workspace as workspace
from .planning import Contract, canonical, seal


class Update(Contract):
    request_id: str = Field(min_length=1)
    message_id: str = Field(min_length=1)


class Source(Contract):
    task_id: str = Field(min_length=1)
    old_work_id: str = Field(min_length=1)
    request_binding: str = Field(min_length=1)
    updates: list[Update] = Field(min_length=1)

    @model_validator(mode='after')
    def distinct_updates(self):
        keys = [(item.request_id, item.message_id) for item in self.updates]
        if len(keys) != len(set(keys)):
            raise ValueError('duplicate work update')
        return self


class Maintain(Contract):
    action: Literal['maintain']
    reason: str = Field(min_length=1, pattern=r'\S')


class RequestRevision(Contract):
    action: Literal['request_revision']
    reason: str = Field(min_length=1, pattern=r'\S')
    focus: str = Field(min_length=1, pattern=r'\S')
    decision_use: str = Field(min_length=1, pattern=r'\S')
    refs: list[str] = Field(min_length=1)

    @model_validator(mode='after')
    def distinct_refs(self):
        if len(self.refs) != len(set(self.refs)) or any(not ref.strip() for ref in self.refs):
            raise ValueError('revision requires distinct actual source references')
        return self


class Hold(Contract):
    action: Literal['hold']
    reason: str = Field(min_length=1, pattern=r'\S')
    reopen_when: str = Field(min_length=1, pattern=r'\S')


class AcceptRevision(Contract):
    action: Literal['accept_revision']
    reason: str = Field(min_length=1, pattern=r'\S')


class Decision(RootModel[Annotated[Maintain | RequestRevision | Hold, Field(discriminator='action')]]):
    pass


class TargetedDecision(RootModel[Annotated[AcceptRevision | RequestRevision | Hold, Field(discriminator='action')]]):
    pass


INSTRUCTION = ('你是本题负责人，集中处置同一旧工作件尚未读到的具体同事新消息。'
    '比较原题、最低交付、原角色有效旧成果和本次真实更新；旧作者当时没有读到新消息，不得伪写旧成果。'
    '按schema明确维持、请求原角色局部复核，或有据暂留。'
    'request_revision须由你给reason/focus/decision_use及完整refs，原角色选择具体研究办法。'
    '你的全部输入除_question外须由refs显式覆盖，不能用窄refs清洗宽focus或默扩授权。'
    '不改已在途或已交下游；不能自动批准计算、启动或结项，不复述旧拒件raw。')
TARGETED_INSTRUCTION = ('你是本题负责人，独立审阅原角色针对这批确切更新提交的新工作件。'
    '同时对照old_work、new_work、原request_revision及source.updates；第一张要求复核的票不能冒充本次审阅。'
    '按schema接受本次修订、提出具体再次局部复核，或有据暂留。'
    '再次request_revision同样要求完整reason/focus/decision_use/refs，研究方法由原角色自主决定。'
    '本次只处置冻结的消息批次，后来消息不静默并入。不得代用户批准计算、启动或结项。')


def _source(value):
    return Source.model_validate(value).model_dump()


def _subject(version, source):
    return ['team-peer-update-review', version, seal(_source(source))]


def history(db, version, source):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    return specialist_rounds.history(db, _subject(version, source))


def _append(db, version, source, event):
    rows = history(db, version, source)
    body = dict(parent=rows[-1]['binding'] if rows else None, decision=dict(subject=_subject(version, source)), event=event)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds VALUES (?,?,?,?)', (seal(_subject(version, source)), len(rows) + 1, binding, canonical(body)))
    return binding


def ticket(packet):
    return seal(['precompute_peer_update_review', packet['project'], packet['version'], packet['phase'],
                 packet['source'], packet['new_work_id'], packet['binding']])


def _schema(phase, refs):
    if phase not in ('initial', 'targeted'):
        raise ValueError('unknown peer review phase')
    schema = (Decision if phase == 'initial' else TargetedDecision).model_json_schema()
    schema['$defs']['RequestRevision']['properties']['refs']['items'] = dict(type='string', enum=sorted(refs))
    return schema


def _decision(packet, raw):
    value = (Decision if packet['phase'] == 'initial' else TargetedDecision).model_validate(raw).model_dump()
    if value['action'] == 'request_revision':
        if set(value['refs']) - set(packet['materials']) or set(packet['materials']) - {'_question'} - set(value['refs']):
            raise ValueError('revision focus requires its complete reviewed owner input scope')
    return value


def work_record(db, version, task_id, work_id):
    rows = team._history(db, version)
    state = team._state(rows)
    work = workspace.view(db, state['notebook'])['work'].get(work_id)
    completions = [row for row in rows if row['event']['op'] in ('collect', 'repair_success', 'assistance_repair_success')
                   and row['event']['task_id'] == task_id and row['event'].get('work_id') == work_id]
    if work is None or work['target'] != 'task/' + task_id or len(completions) != 1:
        raise ValueError('peer review requires an exact actual submitted work')
    completion, = completions
    candidates = [row for row in rows[:rows.index(completion)] if row['event']['op'] == 'dispatch'
                  and row['event']['task_id'] == task_id
                  and row['event']['task']['binding'] == work['packet']['binding']
                  and row['event']['request']['binding'] == completion['event']['binding']]
    if len(candidates) != 1 or work['role'] != state['tasks'][task_id]['role']:
        raise ValueError('peer work differs from its actual producing task step')
    sent, = candidates
    if completion['event']['op'] != 'collect' and completion['event']['binding'] != sent['event']['request']['binding']:
        raise ValueError('repaired peer work differs from its original dispatched step')
    return dict(work=work, completion=completion, sent=sent)


def work_scope(db, version, work_id):
    state = team.status(db, version)
    work = workspace.view(db, state['notebook'])['work'].get(work_id)
    if work is None:
        raise ValueError('unknown peer review work')
    return dict(materials=dict(work['packet']['materials'], **{ref: item['value'] for ref, item in work['source_scope'].items()}),
                source_versions=dict(work['packet']['material_versions'], **{ref: item['version'] for ref, item in work['source_scope'].items()}))


def work_projection(db, version, task_id, work_id):
    work = work_record(db, version, task_id, work_id)['work']
    seen = json.loads(work['packet']['assignment'])['peer_messages']
    return dict(work_id=work_id, role=work['role'], proposal=deepcopy(work['raw']['proposal']),
                rendered_text=work['proposal'], refs=work['refs'],
                seen_messages={rid: [message['message_id'] for message in messages] for rid, messages in seen.items()},
                source_scope=work_scope(db, version, work_id))


def _prefix(db, version, binding=None):
    rows = team._history(db, version)
    if binding is not None:
        index = next((index for index, row in enumerate(rows) if row['binding'] == binding), None)
        if index is None:
            raise ValueError('peer review has no exact dispatch prefix')
        rows = rows[:index + 1]
    return rows, team._state(rows)


def message_records(db, version, source, *, dispatch_binding=None, _notebook=None):
    source = _source(source)
    rows, state = _prefix(db, version, dispatch_binding)
    original = work_record(db, version, source['task_id'], source['old_work_id'])
    if original['sent']['event']['request']['binding'] != source['request_binding']:
        raise ValueError('peer source identifies another original work step')
    seen = json.loads(original['work']['packet']['assignment'])['peer_messages']
    seen_ids = {message['message_id'] for messages in seen.values() for message in messages}
    selected = {(item['request_id'], item['message_id']) for item in source['updates']}
    job = state['tasks'].get(source['task_id'])
    if job is None:
        raise ValueError('peer review task does not exist at its frozen prefix')
    actual = {(rid, message['message_id']): message for rid, messages in job['peer_messages'].items() for message in messages}
    records = []
    for row in rows:
        event = row['event']
        key = (event.get('request_id'), event.get('message_id'))
        if event.get('task_id') != source['task_id'] or key not in selected:
            continue
        if event['op'] not in ('peer_reply', 'peer_failure', 'peer_repair_reply', 'peer_disposition', 'peer_reassignment'):
            raise ValueError('peer review update is not an actual peer message')
        if key not in actual or actual[key] != event or event['message_id'] in seen_ids:
            raise ValueError('peer review update was already seen or differs from its actual mirror')
        scope = (team.peer_update_message_scope(db, version, source['task_id'], event) if _notebook is None
                 else _message_scope_at(db,version,event,_notebook))
        records.append(dict(request_id=key[0], message_id=key[1], message=event, source_scope=scope))
    if [dict(request_id=item['request_id'], message_id=item['message_id']) for item in records] != source['updates']:
        raise ValueError('peer review updates differ from their actual journal order or source')
    return records


def _message_scope_at(db,version,message,notebook):
    request=peer.view(db,version,message['request_id'])
    actual=next((item for item in request['messages'] if item['message_id']==message['message_id']),None) if request else None
    if actual is None:
        raise ValueError('historical peer update lost its original consultation message')
    if message['op'] in ('peer_reply','peer_repair_reply'):
        work=notebook['work'].get(message['work_id'])
        if (work is None or actual.get('work_id')!=message['work_id'] or actual['task_id']!=message['assistance_task_id']
                or actual['reply']!=message['reply'] or work['raw']['proposal']!=actual['reply']):
            raise ValueError('historical peer update differs from its actual answering work')
        return dict(materials=dict(work['packet']['materials'],**{r:i['value'] for r,i in work['source_scope'].items()}),
                    source_versions=dict(work['packet']['material_versions'],**{r:i['version'] for r,i in work['source_scope'].items()}))
    if message['op'] in ('peer_disposition','peer_reassignment'):
        return deepcopy(actual['source_scope'])
    if message['op']=='peer_failure':
        if actual['op']!='failure' or actual['task_id']!=message['assistance_task_id']:
            raise ValueError('historical peer diagnostic has no matching actual failure')
        matches=[r['event'] for r in team._history(db,version) if r['event']['op']=='dispatch'
                 and r['event']['task_id']==actual['task_id'] and r['event']['request']['binding']==actual['binding']]
        if len(matches)!=1:
            raise ValueError('historical peer failure has no exact actual request')
        sent,=matches
        # Successful controlled source events are immutable typed inputs.
        scope=dict(materials=deepcopy(sent['task']['materials']),source_versions=deepcopy(sent['source_versions']))
        for row in specialist_rounds.history(db,workspace._subject(notebook['project'])):
            e=row['event']
            if (e['op']=='tool_source' and e['task_id']==actual['task_id'] and e['request_binding']==actual['binding']
                    and notebook['source_versions'].get(e['ref'])==row['binding']):
                scope['materials'][e['ref']]=e['value'];scope['source_versions'][e['ref']]=row['binding']
        return scope
    raise ValueError('unsupported historical peer business message')


def _safe_message(message):
    value = {key: deepcopy(item) for key, item in message.items() if key not in ('error', 'source_scope')}
    if message['op'] == 'peer_failure':
        value['failure_code'] = 'peer_receipt_rejected'
    return value


def replay(db, version, source):
    source = _source(source)
    rows = history(db, version, source)
    if not rows:
        return None
    if rows[0]['event']['op'] == 'owner_source':
        return _replay_owner(db, version, source, rows)
    state = dict(source=source, phase=None, new_work_id=None, claim=None, ticket=None, status=None, raw=None,
                 decision=None, producer=None, repair_binding=None, effective_raw=None, effective_producer=None,
                 application=None, safe_errors=None, claims=[], results=[], head=rows[-1]['binding'])
    for row in rows:
        event = row['event']
        if event['op'] == 'claim':
            packet = event['packet']
            if (packet['source'] != source or packet['version'] != version or event['ticket'] != ticket(packet)
                    or packet['binding'] != seal({key: value for key, value in packet.items() if key != 'binding'})
                    or state['status'] is not None and not (state['status'] == 'accepted' and state['application'] is not None
                        and state['decision']['action'] == 'request_revision' and packet['phase'] == 'targeted')):
                raise ValueError('peer review claim differs from its exact phase and lineage')
            if any(claim['packet']['phase'] == packet['phase'] and claim['packet']['new_work_id'] == packet['new_work_id'] for claim in state['claims']):
                raise ValueError('duplicate peer review claim phase and work')
            state['claims'].append(dict(packet=packet, ticket=event['ticket'], binding=row['binding']))
            state.update(phase=packet['phase'], new_work_id=packet['new_work_id'], claim=packet, ticket=event['ticket'],
                         status='claimed', raw=None, decision=None, producer=None, repair_binding=None,
                         effective_raw=None, effective_producer=None, application=None, safe_errors=None)
        elif event['op'] == 'result' and state['status'] == 'claimed':
            if event['claim_binding'] != state['claim']['binding'] or event['status'] not in ('accepted', 'hold', 'rejected'):
                raise ValueError('peer review result has no exact outstanding claim')
            rejection._producer(event['producer'], 'review_peer_update', state['ticket'])
            if event['status'] in ('accepted', 'hold') and _decision(state['claim'], event['raw']) != event['decision']:
                raise ValueError('peer review decision differs from its actual raw reply')
            result = dict(claim_binding=event['claim_binding'], packet=state['claim'], status=event['status'], raw=event['raw'],
                decision=event.get('decision'), producer=event['producer'], repair_binding=None,
                effective_raw=event['raw'], effective_producer=event['producer'], application=None, result_binding=row['binding'])
            state['results'].append(result)
            state.update(status=event['status'], raw=event['raw'], decision=event.get('decision'), producer=event['producer'],
                         effective_raw=event['raw'], effective_producer=event['producer'], safe_errors=event.get('safe_errors'))
        elif event['op'] == 'repair_accepted' and state['status'] == 'rejected' and state['repair_binding'] is None:
            key = state['claim']['binding']
            family = rejection.replay(db, version, 'peer_update_review', key)
            if (event['claim_binding'] != key or family is None or family['status'] != 'accepted'
                    or family['claim']['binding'] != event['repair_binding'] or family['result']['raw'] != event['raw']
                    or family['result']['producer'] != event['producer']
                    or _decision(family['claim']['evidence'], event['raw']) != event['decision']):
                raise ValueError('peer review repair differs from its actual accepted family')
            changes = dict(status='accepted', repair_binding=event['repair_binding'], effective_raw=event['raw'],
                           effective_producer=event['producer'], decision=event['decision'])
            state.update(changes)
            state['results'][-1].update(changes)
        elif event['op'] == 'application' and state['status'] == 'accepted' and state['application'] is None:
            expected = {'maintain': 'peer_updates_maintained', 'request_revision': 'peer_revision_requested', 'accept_revision': 'peer_revision_accepted'}[state['decision']['action']]
            if (event['claim_binding'] != state['claim']['binding'] or set(event['application']) != {'kind', 'binding'}
                    or event['application']['kind'] != expected or not isinstance(event['application']['binding'], str)):
                raise ValueError('peer review application differs from its exact accepted decision')
            state['application'] = event['application']
            state['results'][-1]['application'] = event['application']
        else:
            raise ValueError('invalid peer update review journal sequence')
    return state


def records(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    result = []
    for value in specialist_rounds.subject_heads(db, 'team-peer-update-review', version):
        result.append(replay(db, version, value['event']['packet']['source']))
    return result


def require_result(db, version, source, claim_binding):
    record = replay(db, version, source)
    result = next((result for result in record['results'] if result['claim_binding'] == claim_binding), None) if record else None
    if result is None or result['status'] != 'accepted':
        raise ValueError('peer review application requires an exact accepted owner result')
    base = result['packet']
    if result['repair_binding'] is not None:
        family = rejection.replay(db, version, 'peer_update_review', claim_binding)
        if (family is None or family['status'] != 'accepted' or family['claim']['binding'] != result['repair_binding']
                or family['result']['raw'] != result['effective_raw'] or family['result']['producer'] != result['effective_producer']):
            raise ValueError('peer review effective result lost its accepted repair')
        base = family['claim']['evidence']
    return dict(packet=result['packet'], decision=result['decision'], producer=result['effective_producer'],
                application=result['application'], repair_binding=result['repair_binding'], effective_base=base)


def result_for_event(db, version, event, *, scope_memo=None, visiting=frozenset()):
    """An explicit source discriminator, never a synthetic legacy claim."""
    if event.get('effective_origin') == 'owner_work':
        from . import team_peer_update_work as adapter
        _, value = adapter._result(db, version, event['source_binding'], event['owner_result_binding'],
                                  scope_memo={} if scope_memo is None else scope_memo,visiting=visiting)
        packet = value['source_snapshot']['event']['packet']
        return dict(packet=packet, decision=value['decision'], producer=value['producer'], application=value['application'],
                    effective_base=dict(packet, materials=value['input_scope']['materials'],
                                        source_versions=value['input_scope']['source_versions']),
                    effective_origin='owner_work',source_binding=event['source_binding'],
                    owner_result_binding=event['owner_result_binding'])
    return require_result(db, version, event['source'], event['claim_binding'])


def _acked(db, version, all_records, task_id, work_id):
    acked = set()
    for record in all_records:
        if record['source']['task_id'] != task_id:
            continue
        for result in record['results']:
            if result['status'] != 'accepted' or result['application'] is None or result['decision']['action'] not in ('maintain', 'accept_revision'):
                continue
            actual_work = result['packet']['new_work_id'] if result['packet']['phase'] == 'targeted' else record['source']['old_work_id']
            if actual_work != work_id:
                continue
            if result.get('effective_origin')=='owner_work':
                rows=[row for row in team._history(db,version) if row['binding']==result['application']['binding']]
                if len(rows)!=1:
                    raise ValueError('peer owner acknowledgement lost its actual application')
                team._require_peer_update_row(db,version,rows[0])
            else:
                team.require_peer_update_application(db, version, result['packet'], result['decision'], result['effective_producer'])
            acked.update((item['request_id'], item['message_id']) for item in record['source']['updates'])
    return acked


def require_hold(db, version, locator):
    if isinstance(locator,dict) and locator.get('effective_origin')=='owner_work':
        if set(locator)!={'effective_origin','source','source_binding','hold_result_binding'}:
            raise ValueError('peer owner Hold has no exact result locator')
        from . import team_peer_update_work as adapter
        value=adapter.require_owner_review(db,version,locator['source_binding'],locator['hold_result_binding'])
        packet=value['source_snapshot']['event']['packet']
        if value['decision']['action']!='hold' or packet['source']!=locator['source']:
            raise ValueError('peer owner result is not this exact held source')
        return dict(packet=packet,decision=value['decision'],producer=value['producer'],effective_origin='owner_work',
                    source_binding=locator['source_binding'],owner_result_binding=locator['hold_result_binding'],
                    hold_result_binding=locator['hold_result_binding'],
                    effective_base=dict(packet,materials=value['input_scope']['materials'],source_versions=value['input_scope']['source_versions']))
    if not isinstance(locator, dict) or set(locator) != {'source', 'claim_binding', 'hold_result_binding', 'repair_binding'}:
        raise ValueError('peer reopen requires an exact held result locator')
    record = replay(db, version, locator['source'])
    result = next((item for item in record['results'] if item['claim_binding'] == locator['claim_binding']), None) if record else None
    if result is None:
        raise ValueError('peer reopen has no actual held phase result')
    packet = result['packet']
    if locator['repair_binding'] is None:
        if result['status'] != 'hold' or result['result_binding'] != locator['hold_result_binding']:
            raise ValueError('peer reopen original result is not its exact Hold')
        raw, producer, base = result['raw'], result['producer'], packet
    else:
        family = rejection.replay(db, version, 'peer_update_review', packet['binding'])
        if (result['status'] != 'rejected' or family is None or family['status'] != 'hold'
                or family['claim']['binding'] != locator['repair_binding']
                or family['result']['binding'] != locator['hold_result_binding']):
            raise ValueError('peer reopen repaired result is not its exact Hold')
        base = family['claim']['evidence']
        if base != dict({key: value for key, value in packet.items() if key != 'binding'}, original_claim_binding=packet['binding']):
            raise ValueError('peer reopen repair Hold changed its original phase input')
        raw, producer = family['result']['raw'], family['result']['producer']
    decision = Hold.model_validate(raw).model_dump()
    return dict(packet=packet, decision=decision, producer=producer, repair_binding=locator['repair_binding'],
                hold_result_binding=locator['hold_result_binding'], effective_base=base)


def _hold_locator(db, version, record):
    if record.get('effective_origin')=='owner_work':
        if record['status']!='hold':
            return None
        result=record['results'][-1]
        return dict(effective_origin='owner_work',source=record['source'],source_binding=result['source_binding'],
                    hold_result_binding=result['result_binding'])
    if record['status'] == 'hold':
        result = record['results'][-1]
        return dict(source=record['source'], claim_binding=result['claim_binding'], hold_result_binding=result['result_binding'], repair_binding=None)
    if record['status'] == 'rejected':
        family = rejection.replay(db, version, 'peer_update_review', record['claim']['binding'])
        if family is not None and family['status'] == 'hold':
            return dict(source=record['source'], claim_binding=record['claim']['binding'],
                        hold_result_binding=family['result']['binding'], repair_binding=family['claim']['binding'])
    return None


def _successors(db, version, all_records, locator):
    matches = [item['packet'] for record in all_records for item in record['claims']
               if item['packet']['reopen'] is not None and item['packet']['reopen']['from'] == locator]
    matches.extend(row['event']['packet'] for row in _owner_sources(db,version)
                   if row['event']['packet']['reopen'] is not None and row['event']['packet']['reopen']['from']==locator)
    if len(matches) > 1:
        raise ValueError('peer Hold has conflicting saved successors')
    for packet in matches:
        _require_reopen(db, version, packet)
    return matches


def _unseen_updates(db, version, task_id, work_id, all_records, *, dispatch_binding=None):
    rows, _ = _prefix(db, version, dispatch_binding)
    work = work_record(db, version, task_id, work_id)['work']
    seen = json.loads(work['packet']['assignment'])['peer_messages']
    seen_ids = {message['message_id'] for messages in seen.values() for message in messages}
    acked = _acked(db, version, all_records, task_id, work_id)
    return [dict(request_id=event['request_id'], message_id=event['message_id']) for row in rows
            if (event := row['event']).get('task_id') == task_id and event['op'] in
                ('peer_reply', 'peer_failure', 'peer_repair_reply', 'peer_disposition', 'peer_reassignment')
            and event['message_id'] not in seen_ids and (event['request_id'], event['message_id']) not in acked]


def _reopen_candidate(db, version, record, all_records):
    locator = _hold_locator(db, version, record)
    if locator is None or _successors(db, version, all_records, locator):
        return None
    held = require_hold(db, version, locator)
    packet = held['packet']
    try:
        _require_current(db, version, packet)
    except ValueError:
        return None
    work_id = packet['new_work_id'] or packet['source']['old_work_id']
    updates = _unseen_updates(db, version, packet['source']['task_id'], work_id, all_records)
    old = {(item['request_id'], item['message_id']) for item in packet['source']['updates']}
    fresh = [item for item in updates if (item['request_id'], item['message_id']) not in old]
    if not fresh:
        return None
    chosen = old | {(item['request_id'], item['message_id']) for item in fresh}
    merged = [dict(request_id=e['request_id'], message_id=e['message_id']) for row in team._history(db, version)
              if (e := row['event']).get('task_id') == packet['source']['task_id']
              and e['op'] in ('peer_reply', 'peer_failure', 'peer_repair_reply', 'peer_disposition', 'peer_reassignment')
              and (e['request_id'], e['message_id']) in chosen]
    proof = {'from': locator, 'facts': dict(updates=fresh,
        binding=seal(['peer_hold_new_messages', version, locator, fresh]))}
    return dict(source=dict(packet['source'], updates=merged), phase=packet['phase'], new_work_id=packet['new_work_id'], reopen=proof)


def _require_reopen(db, version, packet):
    proof = packet['reopen']
    if proof is None:
        return None
    if (not isinstance(proof, dict) or set(proof) != {'from', 'facts'} or not isinstance(proof['facts'], dict)
            or set(proof['facts']) != {'updates', 'binding'}):
        raise ValueError('peer reopen requires its exact parent and message facts')
    held = require_hold(db, version, proof['from'])
    parent = held['packet']
    if (any(packet['source'][key] != parent['source'][key] for key in ('task_id', 'old_work_id', 'request_binding'))
            or any(packet[key] != parent[key] for key in ('phase', 'new_work_id', 'revision_binding'))):
        raise ValueError('peer reopen cannot change its held task, phase or actual work')
    old = {(item['request_id'], item['message_id']) for item in parent['source']['updates']}
    current = {(item['request_id'], item['message_id']) for item in packet['source']['updates']}
    fresh = [item for item in packet['source']['updates'] if (item['request_id'], item['message_id']) not in old]
    if (not old < current or not fresh or proof['facts']['updates'] != fresh
            or proof['facts']['binding'] != seal(['peer_hold_new_messages', version, proof['from'], fresh])):
        raise ValueError('peer reopen facts differ from its strict actual message increment')
    work = work_record(db, version, packet['source']['task_id'], packet['new_work_id'] or packet['source']['old_work_id'])['work']
    seen = json.loads(work['packet']['assignment'])['peer_messages']
    seen_ids = {message['message_id'] for messages in seen.values() for message in messages}
    if any(item['message_id'] in seen_ids for item in fresh):
        raise ValueError('peer reopen fact was already seen by its actual reviewed work')
    rows, _ = _prefix(db, version, packet['dispatch_binding'])
    work_id = packet['new_work_id'] or packet['source']['old_work_id']
    keys = {(item['request_id'], item['message_id']) for item in fresh}
    for row in rows:
        event = row['event']
        if event['op'] not in ('peer_updates_maintained', 'peer_revision_accepted') or event['task_id'] != packet['source']['task_id']:
            continue
        acknowledged_work = event['new_work_id'] if event['phase'] == 'targeted' else event['source']['old_work_id']
        if acknowledged_work == work_id and keys.intersection((item['request_id'], item['message_id']) for item in event['source']['updates']):
            team._require_peer_update_row(db, version, row)
            raise ValueError('peer reopen fact was already acknowledged for its actual reviewed work')
    message_records(db, version, packet['source'], dispatch_binding=packet['dispatch_binding'])
    return held


def require_revision_source(db, version, packet, revision_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_revision_source(db,version,packet,revision_binding,scope_memo={},visiting=frozenset())


def _require_revision_source(db, version, packet, revision_binding, *, scope_memo, visiting):
    if packet['phase'] != 'targeted' or packet['revision_binding'] != revision_binding:
        raise ValueError('peer revision source requires its exact targeted phase')
    work = work_record(db, version, packet['source']['task_id'], packet['new_work_id'])['work']
    lineage = json.loads(work['packet']['assignment'])['peer_revision']
    if lineage is None or lineage['binding'] != revision_binding:
        raise ValueError('peer revision source differs from its actual work request')
    cursor, visited = packet, set()
    while cursor['source'] != lineage['source']:
        key = seal(cursor['source'])
        if key in visited or cursor['reopen'] is None:
            raise ValueError('peer revision source has no acyclic actual reopen lineage')
        visited.add(key)
        cursor = _require_reopen(db, version, cursor)['packet']
    requested = team._require_peer_revision(db, version, packet['source']['task_id'], revision_binding,
                                            scope_memo=scope_memo,visiting=visiting)
    previous = result_for_event(db, version, requested['event'],scope_memo=scope_memo,visiting=visiting)
    if (requested['event']['source'] != lineage['source'] or previous['decision']['action'] != 'request_revision'
            or previous['application'] != dict(kind='peer_revision_requested', binding=revision_binding)):
        raise ValueError('new work has no exact previously applied owner revision request')
    return requested


def _revision_review(db, version, packet, *, scope_memo=None, visiting=frozenset()):
    scope_memo={} if scope_memo is None else scope_memo
    if packet['phase'] == 'initial':
        if packet['revision_binding'] is not None or packet['new_work_id'] is not None:
            raise ValueError('initial review cannot claim a prior revision requirement')
        return None
    requested = _require_revision_source(db, version, packet, packet['revision_binding'],scope_memo=scope_memo,visiting=visiting)
    result = result_for_event(db, version, requested['event'],scope_memo=scope_memo,visiting=visiting)
    if (result['decision'] != requested['event']['decision'] or result['decision']['action'] != 'request_revision'
            or result['producer'] != requested['event']['producer']
            or team._peer_origin_fields(result) != team._peer_origin_fields(requested['event'])):
        raise ValueError('targeted review requirement differs from its exact effective owner request')
    return result


def revision_decision(db, version, packet):
    """Project the exact request that produced this work, not a later lead opinion."""
    result = _revision_review(db, version, packet)
    return RequestRevision.model_validate(result['decision']).model_dump() if result is not None else None


def pending_sources(db, version):
    if not team._history(db, version):
        return []
    state = team.status(db, version)
    all_records = records(db, version)
    pending, blocked = [], set()
    for record in all_records:
        locator = _hold_locator(db, version, record)
        if locator is not None:
            successors = _successors(db, version, all_records, locator)
            if len(successors) > 1:
                raise ValueError('peer Hold has conflicting saved successors')
            if successors:
                continue
        job = state['tasks'].get(record['source']['task_id'])
        unresolved = record['status'] in ('claimed', 'rejected', 'hold') or record['status'] == 'accepted' and record['decision']['action'] == 'request_revision'
        if not unresolved:
            continue
        blocked.add(record['source']['task_id'])
        if record['status'] == 'claimed':
            pending.append(record['source'])
        elif locator is not None:
            candidate = _reopen_candidate(db, version, record, all_records)
            if candidate is not None:
                pending.append(candidate['source'])
        elif record['status'] == 'accepted' and record['application'] is not None and job and job['state'] == 'returned':
            revision = job.get('peer_revision')
            if revision and revision['binding'] == record['application']['binding'] and job.get('work_id') != (record['new_work_id'] or record['source']['old_work_id']):
                pending.append(record['source'])
    for task_id in state['task_order']:
        job = state['tasks'][task_id]
        if task_id in blocked or job['state'] != 'returned' or not job.get('work_id'):
            continue
        original = work_record(db, version, task_id, job['work_id'])
        seen = json.loads(original['work']['packet']['assignment'])['peer_messages']
        seen_ids = {message['message_id'] for messages in seen.values() for message in messages}
        acked = _acked(db, version, all_records, task_id, job['work_id'])
        updates = [dict(request_id=event['request_id'], message_id=event['message_id']) for row in team._history(db, version)
                   if (event := row['event']).get('task_id') == task_id and event['op'] in
                       ('peer_reply', 'peer_failure', 'peer_repair_reply', 'peer_disposition', 'peer_reassignment')
                   and event['message_id'] not in seen_ids and (event['request_id'], event['message_id']) not in acked]
        if updates:
            pending.append(dict(task_id=task_id, old_work_id=job['work_id'], request_binding=original['sent']['event']['request']['binding'], updates=updates))
    return pending


def _body(db, version, source, project, phase, new_work_id, dispatch_binding=None, reopen=None, *, _notebook=None, _memo=None, _visiting=frozenset()):
    source = _source(source)
    rows, state = _prefix(db, version, dispatch_binding)
    task_id = source['task_id']
    job = state['tasks'][task_id]
    original = work_record(db, version, task_id, source['old_work_id'])
    if phase not in ('initial', 'targeted') or (phase == 'initial') != (new_work_id is None):
        raise ValueError('peer review phase requires its exact old or new work identity')
    selected = message_records(db, version, source, dispatch_binding=state['head'],_notebook=_notebook)
    old_work = work_projection(db, version, task_id, source['old_work_id'])
    revision_binding, new_work, requested_review = None, None, None
    if phase == 'targeted':
        new = work_record(db, version, task_id, new_work_id)
        lineage = json.loads(new['work']['packet']['assignment'])['peer_revision']
        if lineage is None:
            raise ValueError('targeted review requires the actual role revision of this source')
        revision_binding = lineage['binding']
        requested_review = _revision_review(db, version, dict(source=source, phase=phase, new_work_id=new_work_id,
            revision_binding=revision_binding, dispatch_binding=state['head'], reopen=reopen),scope_memo=_memo,visiting=_visiting)
        new_work = work_projection(db, version, task_id, new_work_id)
    partial = dict(source=source, phase=phase, new_work_id=new_work_id, revision_binding=revision_binding,
                   dispatch_binding=state['head'], reopen=reopen)
    held = _require_reopen(db, version, partial)
    needed = set(old_work['source_scope']['materials'])
    if new_work:
        needed.update(new_work['source_scope']['materials'])
    if requested_review is not None:
        needed.update(requested_review['effective_base']['materials'])
    for item in selected:
        needed.update(item['source_scope']['materials'])
        if item['message'].get('ref'):
            needed.add(item['message']['ref'])
    scope = coordination._lead_scope(db, version, state, needed) if _notebook is None else _scope_at(db,version,state,_notebook,needed)
    materials = {ref: item['value'] for ref, item in scope.items()}
    versions = {ref: item['version'] for ref, item in scope.items()}
    if requested_review is not None:
        basis = requested_review['effective_base']
        if any(materials.get(ref) != value or versions.get(ref) != basis['source_versions'][ref]
               for ref, value in basis['materials'].items()):
            raise ValueError('targeted review omits or changes its complete original owner request scope')
    metadata = {key: job[key] for key in ('task_id', 'role', 'kind', 'goal', 'completion_criteria', 'refs', 'depends_on',
                                         'predecessor_task_id', 'creator', 'creator_application', 'successor_spec')}
    return dict(project=project, version=version, phase=phase, source=source, new_work_id=new_work_id,
        revision_binding=revision_binding, dispatch_binding=state['head'], reopen=deepcopy(reopen),
        held_decision=deepcopy(held['decision']) if held is not None else None,
        revision_decision=RequestRevision.model_validate(requested_review['decision']).model_dump() if requested_review is not None else None, task=metadata,
        question=(_notebook if _notebook is not None else workspace.view(db, state['notebook']))['question'], minimum_delivery=state['first_reply']['minimum_delivery'],
        old_work=old_work, new_work=new_work,
        selected_updates=[dict(item, message=_safe_message(item['message'])) for item in selected],
        materials=materials, source_versions=versions, schema=_schema(phase, materials),
        instruction=INSTRUCTION if phase == 'initial' else TARGETED_INSTRUCTION)


def _scope_at(db,version,state,notebook,needed):
    """Rebuild only typed, actually registered sources at the frozen workspace head."""
    journal=specialist_rounds.history(db,workspace._subject(state['notebook']))
    seed=journal[0]
    scope={ref:dict(value=value,version=seed['binding']) for ref,value in seed['event']['sources'].items()}
    def include(ref,visiting):
        if ref in visiting:
            raise ValueError('cyclic historical peer source')
        if ref in scope:
            return
        matches=[row for row in journal if row['binding']==notebook['source_versions'].get(ref)]
        if len(matches)!=1 or matches[0]['event'].get('ref')!=ref:
            raise ValueError('historical peer source has no exact registered source event')
        event=matches[0]['event']
        source_binding=matches[0]['binding']
        if event['op']=='peer_source':
            work=work_record(db,version,event['task_id'],event['work_id'])['work']
            actual=dict(materials=dict(work['packet']['materials'],**{r:i['value'] for r,i in work['source_scope'].items()}),
                        source_versions=dict(work['packet']['material_versions'],**{r:i['version'] for r,i in work['source_scope'].items()}))
            if event['value']!=canonical(work['raw']['proposal']):
                raise ValueError('historical peer source differs from its exact actual work')
        elif event['op']=='tool_source':
            matches=[row['event'] for row in team._history(db,version) if row['event']['op']=='dispatch'
                     and row['event']['task_id']==event['task_id'] and row['event']['request']['binding']==event['request_binding']]
            if len(matches)!=1:
                raise ValueError('historical tool source has no exact dispatched origin')
            sent,=matches
            actual=dict(materials=sent['task']['materials'],source_versions=sent['source_versions'])
        elif event['op']=='contract_source':
            from . import team_contract_continuation
            registered=team_contract_continuation.require_registered_source(
                db,version,ref,workspace_binding=notebook['head'])
            if (registered['version']!=source_binding or registered['value']!=event['value']
                    or registered['permission_binding']!=event['permission_binding']):
                raise ValueError('historical contract source differs from its exact permitted registration')
            # The contract source carries a separately proven same-topic permit.
            # It supplies no additional data, tool result or execution permission.
            actual=dict(materials={},source_versions={})
        else:
            raise ValueError('peer owner source is outside the actual reviewed seed')
        for key,value in actual['materials'].items():
            include(key,visiting|{ref})
            if scope[key]!=dict(value=value,version=actual['source_versions'][key]):
                raise ValueError('historical derived source root differs from its actual version')
        scope[ref]=dict(value=event['value'],version=source_binding)
    for ref in needed:
        include(ref,set())
    if any(notebook['sources'].get(ref)!=item['value'] or notebook['source_versions'].get(ref)!=item['version'] for ref,item in scope.items()):
        raise ValueError('historical owner input did not exist at its frozen workspace prefix')
    return scope


def _source_manifest(db,version,packet):
    records=[]
    ids=[packet['source']['old_work_id']]+([packet['new_work_id']] if packet['new_work_id'] else [])
    for work_id in ids:
        actual=work_record(db,version,packet['source']['task_id'],work_id)
        records.extend(dict(subject=row['decision']['subject'],binding=row['binding']) for row in (actual['sent'],actual['completion']))
    keys={(item['request_id'],item['message_id']) for item in packet['source']['updates']}
    prefix,_=_prefix(db,version,packet['dispatch_binding'])
    for row in prefix:
        event=row['event']
        if ((event.get('request_id'),event.get('message_id')) in keys and event.get('task_id')==packet['source']['task_id']
                or row['binding']==packet['revision_binding']):
            records.append(dict(subject=row['decision']['subject'],binding=row['binding']))
    if packet['reopen'] is not None:
        locator=packet['reopen']['from']
        held=require_hold(db,version,locator)
        subject=_subject(version,held['packet']['source'])
        records.append(dict(subject=subject,binding=locator['hold_result_binding']))
    return records


def _owner_sources(db, version):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
        return []
    result = []
    for value in specialist_rounds.subject_heads(db, 'team-peer-update-review', version):
        source = value['event']['packet']['source']
        result.extend(row for row in history(db, version, source) if row['event']['op']=='owner_source')
    return result


def _episode(version, packet):
    return seal(['team_peer_owner_episode',packet['project'],version,packet['source'],packet['phase'],
                 packet['new_work_id'],packet['revision_binding'],packet['reopen']])


def _replay_owner(db, version, source, rows):
    state = dict(source=source,phase=None,new_work_id=None,claim=None,ticket=None,status=None,raw=None,
        decision=None,producer=None,repair_binding=None,effective_raw=None,effective_producer=None,
        application=None,safe_errors=None,claims=[],results=[],head=rows[-1]['binding'],effective_origin='owner_work')
    for row in rows:
        event=row['event']
        if event['op']=='owner_source':
            packet=event['packet']
            if (packet['source']!=source or packet['version']!=version
                    or packet['binding']!=seal({k:v for k,v in packet.items() if k!='binding'})
                    or event['episode_binding']!=_episode(version,packet)
                    or state['status'] is not None and not (state['status']=='accepted'
                        and state['application'] is not None and state['decision']['action']=='request_revision'
                        and packet['phase']=='targeted')):
                raise ValueError('peer owner source has no unique actual episode')
            state.update(source_snapshot=row,phase=packet['phase'],new_work_id=packet['new_work_id'],status='claimed',
                         decision=None,producer=None,effective_producer=None,application=None)
        elif event['op']=='owner_result' and state['status']=='claimed':
            if (event['source_binding']!=state['source_snapshot']['binding']
                    or event['episode_binding']!=state['source_snapshot']['event']['episode_binding']
                    or event['status'] not in ('accepted','hold') or event['producer'].get('slot')!='owner_work'
                    or (event['decision']['action']=='hold')!=(event['status']=='hold')):
                raise ValueError('peer owner result differs from its source and actual producer')
            result=dict(packet=state['source_snapshot']['event']['packet'],status=event['status'],decision=event['decision'],
                producer=event['producer'],effective_producer=event['producer'],application=None,result_binding=row['binding'],
                source_binding=event['source_binding'],owner_result_binding=row['binding'],effective_origin='owner_work')
            state['results'].append(result)
            state.update(status=event['status'],decision=event['decision'],producer=event['producer'],
                         effective_producer=event['producer'])
        elif event['op']=='owner_application' and state['status']=='accepted' and state['application'] is None:
            expected={'maintain':'peer_updates_maintained','request_revision':'peer_revision_requested','accept_revision':'peer_revision_accepted'}[state['decision']['action']]
            if (event['owner_result_binding']!=state['results'][-1]['result_binding']
                    or set(event['application'])!={'kind','binding'} or event['application']['kind']!=expected):
                raise ValueError('peer owner application differs from its actual result')
            state['application']=event['application']
            state['results'][-1]['application']=event['application']
        else:
            raise ValueError('invalid peer owner source/result sequence')
    return state


def candidate(db, version, source, project):
    source=_source(source)
    state=team.status(db,version)
    if team._history(db,version)[0]['event']['project']!=project:
        raise ValueError('peer owner project differs from actual prepared project')
    record=replay(db,version,source)
    if record:
        if record.get('effective_origin')!='owner_work':
            return None  # An actual older ticket must be reconciled, never converted.
        if record['status']=='claimed':
            packet=record['source_snapshot']['event']['packet']
            return {key:deepcopy(packet[key]) for key in ('source','phase','new_work_id','revision_binding','reopen')}
        if record['status']=='accepted' and record['decision']['action']=='request_revision' and record['application']:
            job=state['tasks'][source['task_id']]
            if (job['state']=='returned' and job.get('work_id')!=record['new_work_id']
                    and job.get('peer_revision',{}).get('binding')==record['application']['binding']):
                return dict(source=source,phase='targeted',new_work_id=job['work_id'],
                            revision_binding=record['application']['binding'],reopen=None)
        return None
    if source not in pending_sources(db,version):
        return None
    for prior in records(db,version):
        reopened=_reopen_candidate(db,version,prior,records(db,version))
        if reopened is not None and reopened['source']==source:
            return dict(reopened,revision_binding=prior['source_snapshot']['event']['packet']['revision_binding']
                        if prior.get('effective_origin')=='owner_work' else prior['claim']['revision_binding'])
    return dict(source=source,phase='initial',new_work_id=None,revision_binding=None,reopen=None)


def capture_owner_source(db, version, source, project):
    with team._write(db):
        actual=candidate(db,version,source,project)
        if actual is None:
            raise ValueError('peer owner has no actual pending source episode')
        for row in _owner_sources(db,version):
            p=row['event']['packet']
            if all(p[key]==actual[key] for key in actual):
                return require_owner_source(db,version,row['binding'])
        body=_body(db,version,source,project,actual['phase'],actual['new_work_id'],reopen=actual['reopen'])
        packet=dict(body,binding=seal(body))
        _require_current(db,version,packet)
        notebook=workspace.view(db,team.status(db,version)['notebook'])
        event=dict(op='owner_source',episode_binding=_episode(version,packet),packet=packet,
                   provenance=dict(dispatch_binding=body['dispatch_binding'],workspace_binding=notebook['head'],records=_source_manifest(db,version,packet)))
        binding=_append(db,version,source,event)
        return require_owner_source(db,version,binding)


def require_owner_source(db, version, source_binding, *, current=False):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        row=_require_owner_source(db,version,source_binding,memo={},visiting=frozenset())
        if current:
            _require_owner_source_current(db,version,row)
        return row


def _require_owner_source(db, version, source_binding, *, memo, visiting):
    if not db.in_transaction:
        raise ValueError('peer source proof requires an existing database snapshot')
    key=('peer_source',version,source_binding)
    if key in visiting:
        raise ValueError('cyclic peer source ancestry')
    found=[row for row in _owner_sources(db,version) if row['binding']==source_binding]
    if len(found)!=1:
        raise ValueError('peer owner requires its exact persisted source snapshot')
    row,=found
    if key in memo:
        if memo[key]!=row:
            raise ValueError('cached peer source differs from its exact persisted original')
        return deepcopy(memo[key])
    visiting=visiting|{key}
    event=row['event']; packet=event['packet']; provenance=event['provenance']
    prefix,state=_prefix(db,version,provenance['dispatch_binding'])
    notebook=workspace.view_at(db,state['notebook'],provenance['workspace_binding'])
    body=_body(db,version,packet['source'],packet['project'],packet['phase'],packet['new_work_id'],
               packet['dispatch_binding'],packet['reopen'],_notebook=notebook,_memo=memo,_visiting=visiting)
    if (packet!=dict(body,binding=seal(body)) or event['episode_binding']!=_episode(version,packet)
            or packet['dispatch_binding']!=provenance['dispatch_binding']
            or provenance['records']!=_source_manifest(db,version,packet)
            or any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=packet['source_versions'][ref]
                   for ref,value in packet['materials'].items())):
        raise ValueError('peer owner snapshot differs from its actual frozen prefix or source scope')
    for item in provenance['records']:
        if not any(r['binding']==item['binding'] for r in specialist_rounds.history(db,item['subject'])):
            raise ValueError('peer owner source lost its exact typed provenance')
    memo[key]=deepcopy(row)
    return deepcopy(row)


def _require_owner_source_current(db,version,row):
    packet=row['event']['packet']
    _require_current(db,version,packet)
    notebook=workspace.view(db,team.status(db,version)['notebook'])
    if any(notebook['sources'].get(ref)!=value or notebook['source_versions'].get(ref)!=packet['source_versions'][ref]
           for ref,value in packet['materials'].items()):
        raise ValueError('peer owner current input source changed')
    return row


def owner_source_scope(db, version, source_binding):
    packet=require_owner_source(db,version,source_binding)['event']['packet']
    return dict(materials=deepcopy(packet['materials']),source_versions=deepcopy(packet['source_versions']))


def _require_current(db, version, packet):
    from .team_dispatch_summary import _saved
    if _saved(db, version) is not None:
        raise ValueError('peer update review cannot rewrite an existing summary')
    job = team.status(db, version)['tasks'][packet['source']['task_id']]
    expected_work = packet['source']['old_work_id'] if packet['phase'] == 'initial' else packet['new_work_id']
    if job['state'] != 'returned' or job.get('work_id') != expected_work or job.get('replaced_by'):
        raise ValueError('peer update review task no longer has its exact current submitted work')


def require_claim(db, version, packet, *, current=True):
    record = replay(db, version, packet['source'])
    if record is None or not any(item['packet'] == packet for item in record['claims']):
        raise ValueError('peer update packet differs from its exact saved claim')
    body = _body(db, version, packet['source'], packet['project'], packet['phase'], packet['new_work_id'], packet['dispatch_binding'], packet['reopen'])
    if packet != dict(body, binding=seal(body)):
        raise ValueError('peer update packet differs from its frozen work, messages or source scope')
    if current:
        if record['claim'] != packet or record['status'] not in ('claimed', 'accepted'):
            raise ValueError('peer update claim is no longer outstanding or applying')
        _require_current(db, version, packet)
    return packet


def repair_base(db, version, source, claim_binding):
    record = replay(db, version, source)
    result = next((item for item in record['results'] if item['claim_binding'] == claim_binding), None) if record else None
    if result is None or result['status'] != 'rejected' or result['repair_binding'] is not None:
        raise ValueError('peer review repair requires its exact rejected phase result')
    return dict({key: deepcopy(value) for key, value in result['packet'].items() if key != 'binding'}, original_claim_binding=claim_binding)


def require_repair_base(db, version, base, *, current=True):
    record = replay(db, version, base['source'])
    original = next((item['packet'] for item in record['claims'] if item['packet']['binding'] == base['original_claim_binding']), None) if record else None
    if original is None or base != dict({key: value for key, value in original.items() if key != 'binding'}, original_claim_binding=original['binding']):
        raise ValueError('peer repair base differs from its exact original phase and work')
    require_claim(db, version, original, current=False)
    family = rejection.replay(db, version, 'peer_update_review', original['binding'])
    frozen = family is not None and any(item['packet']['evidence'] == base for item in family['claims'])
    if not frozen and (not current or base != repair_base(db, version, base['source'], original['binding'])):
        raise ValueError('peer repair base has no exact frozen claim')
    if current:
        applying = (record['status'] == 'accepted' and record['application'] is None and family is not None
                    and family['status'] == 'accepted' and record['repair_binding'] == family['claim']['binding'])
        if record['claim'] != original or record['status'] != 'rejected' and not applying:
            raise ValueError('peer review original phase is no longer awaiting repair')
        _require_current(db, version, original)
    return base


def _apply(db, version, packet, decision, producer):
    if decision['action'] == 'maintain':
        return dict(kind='peer_updates_maintained', binding=team.ack_peer_updates(db, version, packet, decision, producer))
    if decision['action'] == 'request_revision':
        return dict(kind='peer_revision_requested', binding=team.request_peer_revision(db, version, packet, decision, producer))
    return dict(kind='peer_revision_accepted', binding=team.accept_peer_revision(db, version, packet, decision, producer))


def receive_repair(db, version, source, *, packet, raw, producer):
    source = _source(source)
    with team._write(db):
        key = packet['request_binding']
        record = replay(db, version, source)
        family = rejection.replay(db, version, 'peer_update_review', key)
        if (record is None or packet['stage'] != 'peer_update_review' or packet['version'] != version
                or packet['evidence']['source'] != source or packet['evidence']['original_claim_binding'] != key
                or family is None or not any(item['packet'] == packet for item in family['claims'])):
            raise ValueError('peer repair has no exact saved original phase and claim')
        rejection._producer(producer, 'repair_peer_update_review', rejection.ticket(packet['project'], packet))
        previous = next((row['event'] for row in rejection.history(db, version, 'peer_update_review', key)
                         if row['event']['op'] == 'result' and row['event']['claim_binding'] == packet['binding']), None)
        if previous is not None:
            rejection.receive(db, version, 'peer_update_review', key, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected' if previous['status'] == 'no_progress' else previous['status'], errors=previous.get('errors'))
            return replay(db, version, source)
        if family['status'] != 'claimed' or family['claim'] != packet:
            raise ValueError('peer repair has no outstanding exact claim')
        base = packet['evidence']
        try:
            with team._write(db):
                require_repair_base(db, version, base, current=True)
                decision = _decision(base, raw)
                holding = decision['action'] == 'hold'
                rejection.receive(db, version, 'peer_update_review', key, binding=packet['binding'], raw=raw, producer=producer,
                    status='hold' if holding else 'accepted')
                if not holding:
                    _append(db, version, source, dict(op='repair_accepted', claim_binding=key, repair_binding=packet['binding'],
                        raw=raw, decision=decision, producer=producer))
                    application = _apply(db, version, record['claim'], decision, producer)
                    _append(db, version, source, dict(op='application', claim_binding=key, application=application))
        except (ValueError, KeyError, TypeError) as error:
            rejection.receive(db, version, 'peer_update_review', key, binding=packet['binding'], raw=raw, producer=producer,
                status='rejected', errors=rejection.safe_peer_update_errors(base, raw, error))
        return replay(db, version, source)


def _safe_errors(packet, error):
    fields = rejection.schema_fields(packet['schema'])
    issues = []
    if isinstance(error, ValidationError):
        for item in error.errors(include_input=False, include_url=False):
            location = item['loc']
            if location and location[0] in ('maintain', 'request_revision', 'hold', 'accept_revision'):
                location = location[1:]
            issues.append(dict(path=[key if type(key) is int or key in fields else 'unknown_field' for key in location], rule='schema_validation'))
    if str(error) == 'peer revision requires an explicit replacement contract for an already published helper answer':
        issues.append(dict(path=[], rule='published_peer_answer_revision_unsupported',
            message='已发布有效协助答复的新版本传播尚未接通，原答复与原件保留；可维持或暂留。'))
    elif str(error) == 'revision focus requires its complete reviewed owner input scope':
        issues.append(dict(path=['refs'], rule='revision_material_scope',
            message='复核意见须显式覆盖负责人全部已审输入，不能借窄引用转交宽范围意见。'))
    if not issues:
        issues.append(dict(path=[], rule='review_contract'))
    return dict(issues=issues, allowed_refs=sorted(packet['materials']))


def receive(db, version, source, *, binding, raw, producer):
    source = _source(source)
    with team._write(db):
        record = replay(db, version, source)
        claimed = next((item for item in record['claims'] if item['packet']['binding'] == binding), None) if record else None
        if claimed is None:
            raise ValueError('peer review reply has no exact saved claim')
        rejection._producer(producer, 'review_peer_update', claimed['ticket'])
        previous = next((item for item in record['results'] if item['claim_binding'] == binding), None)
        if previous:
            if previous['raw'] != raw or previous['producer'] != producer:
                raise ValueError('conflicting peer update reply for the same original ticket')
            return record
        if record['claim'] != claimed['packet'] or record['status'] != 'claimed':
            raise ValueError('peer update reply is not the current outstanding claim')
        packet = claimed['packet']
        try:
            with team._write(db):
                require_claim(db, version, packet, current=True)
                decision = _decision(packet, raw)
                status = 'hold' if decision['action'] == 'hold' else 'accepted'
                _append(db, version, source, dict(op='result', claim_binding=binding, status=status, raw=raw, decision=decision, producer=producer))
                if status == 'accepted':
                    if decision['action'] == 'maintain':
                        applied = team.ack_peer_updates(db, version, packet, decision, producer)
                        kind = 'peer_updates_maintained'
                    elif decision['action'] == 'request_revision':
                        applied = team.request_peer_revision(db, version, packet, decision, producer)
                        kind = 'peer_revision_requested'
                    else:
                        applied = team.accept_peer_revision(db, version, packet, decision, producer)
                        kind = 'peer_revision_accepted'
                    _append(db, version, source, dict(op='application', claim_binding=binding, application=dict(kind=kind, binding=applied)))
        except (ValueError, KeyError, TypeError) as error:
            _append(db, version, source, dict(op='result', claim_binding=binding, status='rejected', raw=raw,
                                            producer=producer, safe_errors=_safe_errors(packet, error)))
        return replay(db, version, source)
