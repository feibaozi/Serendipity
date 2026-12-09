"""Known owner failures continue in their real journal; unknown receipts never do."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch
from test_team_owner_work import owner, activated, paid, progress


def rejected_step(db, *, raw=None):
    ids, origin, activation, family = activated(db)
    work_id = owner().ensure(db,'v','fixture',origin,activation)
    packet = owner().prepare(db,'v',work_id)
    bad = progress() if raw is None else deepcopy(raw)
    if raw is None:
        bad['task_progress'].update(next_action='PRIVATE_BAD_ENUM',summary='PRIVATE_BAD_SUMMARY',approach='PRIVATE_BAD_APPROACH')
    result = owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=bad,producer=paid(packet))
    return ids,work_id,packet,bad,result


def test_known_rejected_result_has_its_own_binding_and_safe_full_scope_continuation(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,packet,bad,rejected = rejected_step(db)
        step = rejected['steps'][-1]
        assert step['receipt'] is None and step['result_binding']
        known = owner().require_known_result(db,'v',work_id,packet['binding'])
        assert set(known)=={'packet','status','raw','producer','result_binding','safe_errors'}
        assert known['raw']==bad and known['producer']==paid(packet) and known['status']=='rejected'
        assert known['safe_errors']==dict(issues=[dict(path=['task_progress','next_action'],rule='schema_validation')])
        candidate, = owner().pending(db,'v','fixture')
        assert candidate['state']=='ready' and candidate['owner_work_id']==work_id
        repaired = owner().prepare(db,'v',work_id)
        assert repaired['parent_step_binding']==known['result_binding']
        assert repaired['repair_context']==dict(step_binding=packet['binding'],result_binding=known['result_binding'],safe_errors=known['safe_errors'])
        assert dict(kind='owner_rejection',owner_work_id=work_id,step_binding=packet['binding'],result_binding=known['result_binding']) in repaired['input_origins']
        assert 'PRIVATE_' not in json.dumps(repaired)
        assert all(repaired['materials'][ref]==value and repaired['source_versions'][ref]==packet['source_versions'][ref]
                   for ref,value in packet['materials'].items())
        assert owner().prepare(db,'v',work_id)==repaired and owner().require_step(db,'v',packet,current=False)==packet


def test_same_enum_error_with_only_explanation_and_illegal_value_changes_stops_at_no_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,packet,bad,_=rejected_step(db)
        repaired=owner().prepare(db,'v',work_id)
        changed=deepcopy(bad)
        changed['task_progress'].update(next_action='ANOTHER_PRIVATE_ENUM',summary='另一种表述',approach='换个说明',unresolved='换句话说',decision_use='换用途说法')
        result=owner().receive(db,'v',work_id,step_binding=repaired['binding'],raw=changed,producer=paid(repaired))
        assert result['state']=='no_progress' and len(result['steps'])==2
        assert result['steps'][0]['raw']==bad and result['steps'][1]['raw']==changed
        assert len({step['result_binding'] for step in result['steps']})==2
        assert owner().pending(db,'v','fixture')==[]
        with pytest.raises(ValueError):
            owner().prepare(db,'v',work_id)


def test_real_corrections_continue_and_accepted_step_recursively_retains_rejection_scope(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        raw=progress()
        raw['task_progress'].update(next_action='PRIVATE_BAD_ENUM',evidence_refs=['PRIVATE_BAD_REF'])
        _,work_id,first,bad,_=rejected_step(db,raw=raw)
        second=owner().prepare(db,'v',work_id)
        reduced=deepcopy(bad)
        reduced['task_progress']['next_action']='continue'
        rejected=owner().receive(db,'v',work_id,step_binding=second['binding'],raw=reduced,producer=paid(second))
        assert rejected['state']=='rejected'  # Enum corrected; the remaining scope error is different.
        third=owner().prepare(db,'v',work_id)
        assert third['repair_context']['step_binding']==second['binding']
        assert [entry['step_binding'] for entry in third['input_origins'] if entry['kind']=='owner_rejection']==[second['binding']]
        accepted=owner().receive(db,'v',work_id,step_binding=third['binding'],raw=progress(),producer=paid(third))
        assert accepted['state']=='ready'
        receipt=owner().require_result(db,'v',work_id,third['binding'])
        known=owner().require_known_result(db,'v',work_id,third['binding'])
        assert len(receipt)==8 and receipt['result_binding']==known['result_binding'] and known['safe_errors'] is None
        fourth=owner().prepare(db,'v',work_id)
        assert fourth['repair_context'] is None and not any(entry['kind']=='owner_rejection' for entry in fourth['input_origins'])
        assert fourth['parent_step_binding']==known['result_binding']
        assert fourth['prior_progress']==[progress()['task_progress']]
        assert 'PRIVATE_' not in json.dumps(fourth)
        assert owner().require_input_scope(db,'v',fourth)['materials']==fourth['materials']
        for step in (first,second,third):
            assert owner().require_step(db,'v',step,current=False)==step


def test_a_different_legal_reference_choice_is_not_collapsed_into_an_invalid_value(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,_,bad,_=rejected_step(db)
        repaired=owner().prepare(db,'v',work_id)
        changed=deepcopy(bad)
        changed['task_progress']['evidence_refs']=['extra']  # An actual approved alternative, not a random ID.
        result=owner().receive(db,'v',work_id,step_binding=repaired['binding'],raw=changed,producer=paid(repaired))
        assert result['state']=='rejected'
        assert owner().pending(db,'v','fixture')[0]['state']=='ready'


def test_claimed_unknown_has_no_known_result_or_repair_context(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        with pytest.raises(ValueError,match='known result'):
            owner().require_known_result(db,'v',work_id,packet['binding'])
        assert owner().prepare(db,'v',work_id)==packet and packet['repair_context'] is None
        assert owner().replay(db,'v',work_id)['steps'][0]['result_binding'] is None
        assert owner().pending(db,'v','fixture')[0]['ticket']==owner().ticket(packet)


def test_known_same_ticket_notifications_are_idempotent_and_conflicting_producer_is_rejected(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,packet,bad,rejected=rejected_step(db)
        assert owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=bad,producer=paid(packet))==rejected
        with pytest.raises(ValueError,match='conflict'):
            owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=bad,producer={**paid(packet),'wire_hash':'0'*64})
        with pytest.raises(ValueError):
            owner().require_result(db,'v',work_id,packet['binding'])


def test_resealed_wrong_parent_or_repair_locator_is_not_a_real_historical_chain(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,packet,_,_=rejected_step(db)
        repaired=owner().prepare(db,'v',work_id)
        for change in (dict(parent_step_binding='0'*64),dict(repair_context=None)):
            forged=deepcopy(repaired)
            forged.update(change)
            forged['binding']=__import__('app.research_lab.planning',fromlist=['seal']).seal({key:value for key,value in forged.items() if key!='binding'})
            db.execute('SAVEPOINT forged_owner_claim')
            try:
                rows=owner().history(db,'v',work_id)
                event=dict(op='claim',packet=forged,ticket=owner().ticket(forged))
                body=dict(parent=rows[-2]['binding'],decision=dict(subject=['team-owner-work','v',work_id]),event=event)
                from app.research_lab.planning import canonical,seal
                db.execute('UPDATE specialist_rounds SET body=?,binding=? WHERE subject=? AND seq=?',
                    (canonical(body),seal(body),seal(['team-owner-work','v',work_id]),len(rows)))
                with pytest.raises(ValueError):
                    owner().require_step(db,'v',forged,current=False)
            finally:
                db.execute('ROLLBACK TO forged_owner_claim')
                db.execute('RELEASE forged_owner_claim')
        assert owner().require_step(db,'v',repaired,current=False)==repaired


def test_actual_new_peer_fact_distinguishes_still_rejected_attempts_but_does_not_reset_no_progress(tmp_path):
    from app.research_lab import team_consultation as peer
    from app.research_lab.planning import seal
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        first=owner().prepare(db,'v',work_id)
        ask=dict(role='observer',question='核原case当前依据。',decision_use='决定依赖是否调整。',refs=['catalog'],continuation=progress()['task_progress'])
        owner().receive(db,'v',work_id,step_binding=first['binding'],raw=dict(ask_role=ask),producer=paid(first))
        second=owner().prepare(db,'v',work_id)
        bad=progress()
        bad['task_progress']['next_action']='PRIVATE_BAD_ENUM'
        owner().receive(db,'v',work_id,step_binding=second['binding'],raw=bad,producer=paid(second))
        parent=dict(kind='owner_stage',owner_work_id=work_id,step_binding=first['binding'],stage_origin=origin)
        request=peer.view(db,'v',seal(['v',parent,ask]))
        helper=dispatch.dispatch(db,'v',request['task_id'])
        dispatch.collect(db,'v',request['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='真实新回信区分已知口径与覆盖限制。',refs=['catalog']))
        third=owner().prepare(db,'v',work_id)
        assert third['peer_messages'] and not second['peer_messages']
        result=owner().receive(db,'v',work_id,step_binding=third['binding'],raw=bad,producer=paid(third))
        assert result['state']=='rejected'  # A real paid peer message changed the facts while still rejected.
        fourth=owner().prepare(db,'v',work_id)
        result=owner().receive(db,'v',work_id,step_binding=fourth['binding'],raw=bad,producer=paid(fourth))
        assert result['state']=='no_progress'
        assert owner().pending(db,'v','fixture')==[]  # No generic reset or no_progress re-entry is implemented.


def test_repair_can_choose_business_action_and_real_application_rolls_back_on_technical_gap(tmp_path,monkeypatch):
    from app.research_lab import team_coordination as coordination
    from test_team_coordination import decide
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,original,bad,_=rejected_step(db)
        repaired=owner().prepare(db,'v',work_id)
        case_id=repaired['stage_origin']['case_id']
        before=(owner().history(db,'v',work_id),dispatch._history(db,'v'),coordination.replay(db,'v',case_id))
        actual=owner().record_application
        def after_real_application(*args,**kwargs):
            actual(*args,**kwargs)
            raise RuntimeError('isolated repair application interruption')
        monkeypatch.setattr(owner(),'record_application',after_real_application)
        raw=dict(business_decision=decide(dependencies=[dict(task_id=ids['a'],depends_on=[ids['b']])]))
        with pytest.raises(RuntimeError):
            owner().receive(db,'v',work_id,step_binding=repaired['binding'],raw=raw,producer=paid(repaired))
        assert (owner().history(db,'v',work_id),dispatch._history(db,'v'),coordination.replay(db,'v',case_id))==before
        assert owner().require_known_result(db,'v',work_id,original['binding'])['raw']==bad
        monkeypatch.setattr(owner(),'record_application',actual)
        result=owner().receive(db,'v',work_id,step_binding=repaired['binding'],raw=raw,producer=paid(repaired))
        assert result['state']=='completed'
        receipt=owner().require_result(db,'v',work_id,repaired['binding'])
        assert len(receipt)==8 and receipt['output_kind']=='business_decision'


def test_scalar_bad_raw_stays_local_and_can_receive_safe_correction(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,work_id,packet,bad,_=rejected_step(db,raw='PRIVATE_INVALID_SCALAR')
        known=owner().require_known_result(db,'v',work_id,packet['binding'])
        assert known['raw']==bad and known['safe_errors']==dict(issues=[dict(path=[],rule='schema_validation')])
        repaired=owner().prepare(db,'v',work_id)
        assert 'PRIVATE_' not in json.dumps(repaired)
        result=owner().receive(db,'v',work_id,step_binding=repaired['binding'],raw=progress(),producer=paid(repaired))
        assert result['state']=='ready'


def test_reordering_the_same_invalid_dependency_does_not_create_objective_progress(tmp_path):
    from test_team_coordination import decide
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,origin,activation,_=activated(db)
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        original=owner().prepare(db,'v',work_id)
        dependencies=[dict(task_id=ids['a'],depends_on=[ids['b']]),
                      dict(task_id='PRIVATE_UNKNOWN_DEPENDENCY',depends_on=[])]
        first=dict(business_decision=decide(dependencies=dependencies))
        rejected=owner().receive(db,'v',work_id,step_binding=original['binding'],raw=first,producer=paid(original))
        assert rejected['state']=='rejected'
        assert rejected['steps'][-1]['safe_errors']['issues']==[
            dict(path=['business_decision','dependencies',1,'task_id'],rule='task_identity')]
        following=owner().prepare(db,'v',work_id)
        second=dict(business_decision=decide(dependencies=list(reversed(dependencies))))
        result=owner().receive(db,'v',work_id,step_binding=following['binding'],raw=second,producer=paid(following))
        assert result['steps'][-1]['safe_errors']['issues']==[
            dict(path=['business_decision','dependencies',0,'task_id'],rule='task_identity')]
        assert result['state']=='no_progress'
        assert owner().pending(db,'v','fixture')==[]


@pytest.mark.parametrize('change',['dependency_target','priority_order'])
def test_legal_dependency_identity_and_business_priority_order_remain_distinct(tmp_path,change):
    from app.research_lab import team_coordination as coordination,team_rejection as rejection
    from test_team_coordination import setup,open_case,decide
    from test_team_coordination_repair import claim
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,parent=setup(db)
        target=dispatch.dispatch(db,'v',ids['b'])
        case,original=open_case(db,ids,parent,related=('b','c'))
        bad=decide(dependencies=[dict(task_id='PRIVATE_BAD_INITIAL_TARGET',depends_on=[])])
        coordination.receive(db,'v',case['case_id'],binding=original['binding'],raw=bad)
        repair,producer=claim(db,case['case_id'],original,bad)
        coordination.receive_repair(db,'v',case['case_id'],packet=repair,
            raw=dict(hold=True,reason='等待真实相关成果。',reopen_when='相关任务交件。'),producer=producer)
        dispatch.collect(db,'v',ids['b'],binding=target['binding'],reply=dict(observed='实际成果。',refs=['catalog'],limits=[]))
        family=rejection.replay(db,'v','coordination',original['binding'])
        origin=dict(stage='coordination',case_id=case['case_id'],request_binding=coordination.replay(db,'v',case['case_id'])['request_binding'])
        activation=dict(stage='coordination',request_binding=original['binding'],terminal_result_binding=family['result']['binding'],
            terminal_status='hold',works=[dict(task_id=ids['b'],work_id=dispatch.status(db,'v')['tasks'][ids['b']]['work_id'])])
        work_id=owner().ensure(db,'v','fixture',origin,activation)
        packet=owner().prepare(db,'v',work_id)
        assert set(packet['current_business_request']['schema']['properties']['task_order']['items']['enum'])=={ids['a'],ids['c']}
        if change=='dependency_target':
            first=decide(dependencies=[dict(task_id=ids['a'],depends_on=['PRIVATE_BAD_PARENT'])])
            second=decide(dependencies=[dict(task_id=ids['c'],depends_on=['PRIVATE_BAD_PARENT'])])
        else:
            first=decide(action='set_order',order=[ids['a'],ids['c']])
            second=decide(action='set_order',order=[ids['c'],ids['a']])
            first['reason']=second['reason']=' '  # Same format fault; both different orders are actually permitted.
        rejected=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=dict(business_decision=first),producer=paid(packet))
        assert rejected['state']=='rejected'
        following=owner().prepare(db,'v',work_id)
        result=owner().receive(db,'v',work_id,step_binding=following['binding'],raw=dict(business_decision=second),producer=paid(following))
        assert result['state']=='rejected'  # A real alternative is preserved despite the unchanged remaining error.
