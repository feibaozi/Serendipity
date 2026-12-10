"""A lead continues its own coordination work without fabricating a primary task."""
from contextlib import closing
from copy import deepcopy
import importlib
import sqlite3

import pytest

from app.research_lab import team_coordination as coordination, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_coordination_repair import rejected, claim
from test_team_coordination import decide


def owner():
    return importlib.import_module('app.research_lab.team_owner_work')


def activated(db):
    ids, target, case_id, original, bad = rejected(db)
    repair, producer = claim(db, case_id, original, bad)
    held = dict(hold=True, reason='需要相关任务的实际阶段依据。', reopen_when='相关任务提交有效工作。')
    coordination.receive_repair(db, 'v', case_id, packet=repair, raw=held, producer=producer)
    family = deepcopy(rejection.replay(db, 'v', 'coordination', original['binding']))
    dispatch.collect(db, 'v', ids['b'], binding=target['binding'],
        reply=dict(observed='实际相关任务已交有效口径。', refs=['catalog'], limits=[]))
    work_id = dispatch.status(db, 'v')['tasks'][ids['b']]['work_id']
    origin = dict(stage='coordination', case_id=case_id, request_binding=coordination.replay(db, 'v', case_id)['request_binding'])
    activation = dict(stage='coordination', request_binding=original['binding'], terminal_result_binding=family['result']['binding'],
                      terminal_status='hold', works=[dict(task_id=ids['b'], work_id=work_id)])
    return ids, origin, activation, family


def paid(packet):
    return dict(slot='owner_work', ticket=owner().ticket(packet), wire_hash=seal(packet))


def progress():
    return dict(task_progress=dict(summary='已读相关真实工作，继续比较可编辑依赖。', evidence_refs=['catalog'],
        unresolved='需要明确原请求的依赖怎样改变。', next_action='continue', approach='先核真实任务和限制，再提出具体协作问题。',
        decision_use='据此决定原case的可执行安排。', wait_for=None))


def test_owner_identity_is_not_a_task_and_progress_freezes_a_real_current_business_context(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, origin, activation, family = activated(db)
        before = deepcopy(dispatch.status(db, 'v'))
        runnable, = owner().pending(db, 'v', 'fixture')
        work_id = owner().ensure(db, 'v', 'fixture', origin, activation)
        assert runnable['owner_work_id'] == work_id == seal(['fixture', 'v', origin])
        packet = owner().prepare(db, 'v', work_id)
        assert owner().prepare(db, 'v', work_id) == packet
        assert packet['stage_origin'] == origin and packet['activation'] == activation
        assert packet['current_business_request']['case_id'] == origin['case_id']
        assert packet['business_request_binding'] == packet['current_business_request']['binding']
        assert packet['input_origins'] == [dict(kind='business_request', binding=packet['business_request_binding']),
            dict(kind='terminal_result',stage='coordination',request_binding=activation['request_binding'],terminal_result_binding=activation['terminal_result_binding']),
            *[dict(kind='related_work',task_id=fact['task_id'],work_id=fact['work_id'],completion_binding=fact['completion_binding'])
              for fact in owner().related_work_facts(db,'v',packet['current_business_request'])]]
        result = owner().receive(db, 'v', work_id, step_binding=packet['binding'], raw=progress(), producer=paid(packet))
        receipt = owner().require_result(db, 'v', work_id, packet['binding'])
        assert result['state'] == 'ready' and receipt['output_kind'] == 'task_progress'
        assert set(receipt) == {'owner_work_id','step_binding','context_binding','producer','result_binding','output_kind','value','application'}
        next_packet = owner().prepare(db, 'v', work_id)
        assert next_packet['parent_step_binding'] == receipt['result_binding']
        assert next_packet['prior_progress'] == [progress()['task_progress']]
        assert next_packet['binding'] != packet['binding']
        assert dispatch.status(db, 'v')['tasks'] == before['tasks'] and work_id not in before['tasks']
        assert rejection.replay(db, 'v', 'coordination', activation['request_binding']) == family


def test_owner_business_continuation_keeps_original_hold_and_actual_new_producer(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, origin, activation, family = activated(db)
        original = deepcopy(coordination.replay(db, 'v', origin['case_id']))
        work_id = owner().ensure(db, 'v', 'fixture', origin, activation)
        packet = owner().prepare(db, 'v', work_id)
        value = decide(dependencies=[dict(task_id=ids['a'],depends_on=[ids['b']])])
        raw = dict(business_decision=value)
        result = owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        receipt = owner().require_result(db,'v',work_id,packet['binding'])
        assert result['state']=='completed' and receipt['application']['kind']=='business_decision'
        event = next(row['event'] for row in dispatch._history(db,'v') if row['binding']==receipt['application']['binding'])
        case = coordination.replay(db,'v',origin['case_id'])
        assert event['decision']==case['effective_raw']==value and case['effective_producer']==paid(packet)
        assert case['effective_origin']=='owner_continuation' and case['continuation_binding']==receipt['result_binding']
        assert case['raw']==original['raw'] and case['claim']==original['claim'] and case['repair_binding'] is None
        assert rejection.replay(db,'v','coordination',activation['request_binding'])==family
        assert owner().require_step(db,'v',packet,current=False)==packet
        assert owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))==result
        with pytest.raises(ValueError,match='conflict'):
            owner().receive(db,'v',work_id,step_binding=packet['binding'],raw={**raw,'extra':'bad'},producer=paid(packet))


def test_wrong_terminal_unrelated_fact_or_unsupported_stage_never_creates_owner_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, origin, activation, _ = activated(db)
        independent=dispatch.dispatch(db,'v',ids['c'])
        dispatch.collect(db,'v',ids['c'],binding=independent['binding'],reply=dict(observed='独立口径。',refs=['catalog'],limits=[]))
        wrongs=[dict(activation,terminal_result_binding='0'*64),dict(activation,works=[]),
                dict(activation,works=[dict(task_id=ids['c'],work_id=dispatch.status(db,'v')['tasks'][ids['c']]['work_id'])])]
        for changed in wrongs:
            with pytest.raises(ValueError):
                owner().ensure(db,'v','fixture',origin,changed)
        with pytest.raises(ValueError):
            owner().ensure(db,'v','fixture',dict(origin,stage='lead'),activation)
        assert owner().records(db,'v')==[]


def test_claimed_step_is_reused_and_exact_repeated_progress_is_not_new_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        assert owner().pending(db,'v','fixture')[0]['state']=='claimed'
        assert owner().prepare(db,'v',work_id)==packet
        owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        following=owner().prepare(db,'v',work_id)
        result=owner().receive(db,'v',work_id,step_binding=following['binding'],raw=progress(),producer=paid(following))
        assert result['state']=='no_progress' and owner().pending(db,'v','fixture')==[]
        assert result['steps'][-1]['raw']==progress() and result['steps'][-1]['receipt'] is None


def test_business_failure_and_technical_gap_preserve_original_business_and_owner_state(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids,origin,activation,family=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        before=(owner().history(db,'v',work_id),dispatch._history(db,'v'),coordination.replay(db,'v',origin['case_id']))
        real=owner().record_application
        def after_application(*args,**kwargs):
            real(*args,**kwargs)
            raise RuntimeError('isolated interruption after real application')
        monkeypatch.setattr(owner(),'record_application',after_application)
        with pytest.raises(RuntimeError):
            owner().receive(db,'v',work_id,step_binding=packet['binding'],
                raw=dict(business_decision=decide(dependencies=[dict(task_id=ids['a'],depends_on=[ids['b']])])),producer=paid(packet))
        assert (owner().history(db,'v',work_id),dispatch._history(db,'v'),coordination.replay(db,'v',origin['case_id']))==before
        monkeypatch.setattr(owner(),'record_application',real)
        invalid=decide(stopped=[ids['b']],action='stop_affected')
        result=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=dict(business_decision=invalid),producer=paid(packet))
        assert result['state']=='rejected' and result['steps'][-1]['receipt'] is None
        assert coordination.replay(db,'v',origin['case_id'])==before[2]
        assert rejection.replay(db,'v','coordination',activation['request_binding'])==family


def test_a_forged_helper_registration_cannot_turn_an_owner_ask_into_an_application(tmp_path,monkeypatch):
    from app.research_lab import team_consultation as consultation
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        monkeypatch.setattr(consultation,'submit_owner',lambda *args:dict(request_binding='0'*64))
        raw=dict(ask_role=dict(role='observer',question='核本阶段依据。',decision_use='决定依赖安排。',refs=['catalog'],continuation=None))
        result=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='rejected' and result['application'] is None


def test_actual_schema_preserves_business_editable_keys_and_visible_references(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        definitions=packet['schema']['$defs']
        business=deepcopy(packet['current_business_request']['schema'])
        business.pop('$defs')
        assert definitions['Decision']==business
        assert definitions['Dependency']==packet['current_business_request']['schema']['$defs']['Dependency']
        assert ids['b'] not in definitions['Decision']['properties']['stopped_task_ids']['items']['enum']
        for model,field in [('TaskProgress','evidence_refs'),('AskRole','refs')]:
            assert definitions[model]['properties'][field]['items']['enum']==sorted(packet['materials'])
        assert owner().require_step(db,'v',packet,current=True)==packet


def test_owner_cannot_wait_on_a_nonexistent_or_foreign_peer_request(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        raw=progress()
        raw['task_progress'].update(next_action='wait',wait_for=dict(kind='peer',request_id='0'*64))
        result=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='rejected' and result['steps'][-1]['receipt'] is None


def test_actual_helper_message_makes_read_only_pending_descriptor_ready(tmp_path):
    from app.research_lab import team_consultation as consultation
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        ask=dict(role='observer',question='核这份真实成果可支持的范围。',decision_use='决定是否调整原case依赖。',refs=['catalog'],continuation=None)
        waiting=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=dict(ask_role=ask),producer=paid(packet))
        assert waiting['state']=='waiting' and owner().pending(db,'v','fixture')==[]
        parent=dict(kind='owner_stage',owner_work_id=work_id,step_binding=packet['binding'],stage_origin=origin)
        request=consultation.view(db,'v',seal(['v',parent,ask]))
        helper=dispatch.dispatch(db,'v',request['task_id'])
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='实际来源只支持目录口径，保留覆盖缺口。',refs=['catalog']))
        descriptor,=owner().pending(db,'v','fixture')
        assert descriptor['state']=='ready' and descriptor['owner_work_id']==work_id and descriptor['packet'] is None
        following=owner().prepare(db,'v',work_id)
        assert following['peer_messages'][0]['request_id']==request['request_id']
        assert following['peer_messages'][0]['source_scope']['materials']


def test_terminal_reason_errors_and_actual_prior_questions_reach_the_final_context(tmp_path):
    from app.research_lab import team_consultation as consultation
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin,activation,family=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        context=packet['terminal_context']
        assert context['status']=='hold' and context['hold_opinion']=={key:family['result']['raw'][key] for key in ('reason','reopen_when')}
        assert context['safe_errors']==family['rejections'][-1]['errors']
        assert packet['prior_requests']==[] and 'LOCAL_BAD_TASK' not in __import__('json').dumps(packet)
        terminal=owner().require_terminal_input(db,'v',origin,activation)
        assert terminal['input_origin'] in packet['input_origins']
        for ref,value in family['claim']['evidence']['materials'].items():
            assert packet['materials'][ref]==value and packet['source_versions'][ref]==family['claim']['evidence']['source_versions'][ref]
        ask=dict(role='observer',question='比较原Hold条件与当前真实交件。',decision_use='决定依赖是否可以改变。',refs=['catalog'],continuation=None)
        owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=dict(ask_role=ask),producer=paid(packet))
        parent=dict(kind='owner_stage',owner_work_id=work_id,step_binding=packet['binding'],stage_origin=origin)
        request=consultation.view(db,'v',seal(['v',parent,ask]))
        helper=dispatch.dispatch(db,'v',request['task_id'])
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='有效新意见保留资料覆盖缺口。',refs=['catalog']))
        following=owner().prepare(db,'v',work_id)
        assert following['terminal_context']==context
        assert following['prior_requests']==[dict(step_binding=packet['binding'],ask_role=ask)]
        assert following['peer_messages'][0]['owner_step_binding']==packet['binding']
        assert owner().require_input_scope(db,'v',following)['input_origins']==following['input_origins']
        wrong=deepcopy(following)
        wrong['prior_requests'][0]['ask_role']['question']='forged original question'
        with pytest.raises(ValueError):
            owner().require_input_scope(db,'v',wrong)


def test_unrelated_head_does_not_turn_identical_owner_progress_into_a_new_approach(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        independent=dispatch.dispatch(db,'v',ids['c'])
        dispatch.collect(db,'v',ids['c'],binding=independent['binding'],reply=dict(observed='独立完成。',refs=['catalog'],limits=[]))
        following=owner().prepare(db,'v',work_id)
        assert packet['business_request_binding']!=following['business_request_binding']
        result=owner().receive(db,'v',work_id,step_binding=following['binding'],raw=progress(),producer=paid(following))
        assert result['state']=='no_progress'
