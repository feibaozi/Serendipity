"""Summary owner uses a captured actual episode, never a fake coordination case."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab.planning import seal
from test_team_dispatch_summary import complete,answer


def test_summary_business_uses_the_actual_summary_model():
    raw=dict(business_decision=dict(items=[dict(task_id='t',work_id='w',role='data',outcome='unresolved',
        reason='保留实际缺项。',basis='现有材料未形成观测。')],next_step='wait_material',reason='等待有出处的材料。'))
    packet=dict(stage_origin=dict(stage='summary',request_binding='anchor'),materials={'catalog':'已审合成资料。'},
                current_business_request=dict(evidence={}))
    assert owner._parse(packet,raw)==('business_decision',summary.Summary.model_validate(raw['business_decision']).model_dump())
    with pytest.raises(ValueError) as rejection:
        owner._parse(packet,raw['business_decision'])
    assert owner._safe_errors(packet,raw['business_decision'],rejection.value)==dict(
        issues=[dict(path=['business_decision'],rule='required_action_wrapper')])


def test_summary_owner_is_told_to_dispatch_before_final_business_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(owner.team_work_assignment, 'enabled', lambda materials: True)
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _, selected, packet = opened(db)
        assert selected['stage_origin']['stage'] == 'summary'
        assert packet['assignment_scope_protocol'] == owner.team_work_assignment.SCOPE_PROTOCOL
        assert 'assign_work 作为单独顶层动作提交' in packet['instruction']
        assert 'business_decision.next_step 或 reason' in packet['instruction']
        assert '不会创建任务' in packet['instruction']


def opened(db):
    complete(db,roles=('data',))
    from app.research_lab import team_summary_work as adapter
    selected=adapter.select_episode(db,'p','local-domain-fixture')
    assert set(selected)=={'owner_work_id','stage_origin','activation'}
    work_id=owner.ensure(db,'p','local-domain-fixture',selected['stage_origin'],selected['activation'])
    return work_id,selected,owner.prepare(db,'p',work_id)


def paid(packet):
    return dict(slot='owner_work',ticket=owner.ticket(packet),wire_hash=seal(packet))


def progress():
    return dict(task_progress=dict(summary='已读实际专员交件。',evidence_refs=['catalog'],unresolved='需核缺项能否形成下一阶段建议。',
        next_action='continue',wait_for=None))


def test_summary_activation_retains_first_actual_snapshot_and_progress_has_no_terminal(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,selected,packet=opened(db)
        initial=summary.require_issued(db,'p',selected['activation']['issued_binding'])
        assert initial['event']['eligible'] and selected['stage_origin']['request_binding']==initial['event']['evidence']['binding']
        assert packet['stage_origin']['stage']=='summary' and packet['terminal_context'] is None and packet['work_resume_context'] is None
        assert packet['current_business_request']['episode_binding']==selected['stage_origin']['request_binding']
        assert packet['current_business_request']['issued_binding']==initial['binding']
        result=owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        assert result['state']=='ready'
        following=owner.prepare(db,'p',work_id)
        assert following['activation']==packet['activation'] and following['prior_progress']==[progress()['task_progress']]
        assert summary._saved(db,'p') is None


def test_summary_business_saves_actual_owner_application_and_does_not_reset_completed_episode(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        from app.research_lab import team_summary_work as adapter
        work_id,selected,packet=opened(db)
        raw=dict(business_decision=answer(packet['current_business_request']['evidence']))
        result=owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='completed'
        saved=summary._saved(db,'p')
        receipt=owner.require_result(db,'p',work_id,packet['binding'])
        assert receipt['application']==dict(kind='business_decision',binding=saved['binding'])
        assert summary.require_owner_summary(db,'p',saved['binding'])==saved
        assert adapter.select_episode(db,'p','local-domain-fixture') is None
        assert owner.require_step(db,'p',packet,current=False)==packet
        before=deepcopy(owner.history(db,'p',work_id))
        assert owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))==result
        assert owner.history(db,'p',work_id)==before


def test_summary_safe_work_identity_and_signature_do_not_count_rewording_as_progress():
    evidence=dict(items=[dict(task_id='task',role='data',work_id='actual-work',state='returned')])
    packet=dict(stage_origin=dict(stage='summary',request_binding='anchor'),materials={'catalog':'已审合成资料。'},
        source_versions={'catalog':'actual-seed'},peer_messages=[],current_business_request=dict(stage='summary',evidence=evidence),schema=owner.SummaryAction.model_json_schema())
    first=dict(business_decision=dict(items=[dict(task_id='task',role='data',work_id='PRIVATE_FIRST',outcome='unresolved',
        reason='首个说明。',basis='现有材料。')],next_step='wait_material',reason='保留缺项。'))
    second=deepcopy(first)
    second['business_decision']['items'][0].update(work_id='PRIVATE_SECOND',reason='只换说明。',basis='只换依据措辞。')
    second['business_decision']['reason']='换一个整体说法。'
    errors=owner._safe_errors(packet,first,ValueError('PRIVATE_ERROR'))
    assert errors==dict(issues=[dict(path=['business_decision','items',0,'work_id'],rule='work_identity')])
    assert 'PRIVATE_' not in str(errors)
    assert owner._objective_signature(packet,first,errors)==owner._objective_signature(packet,second,owner._safe_errors(packet,second,ValueError()))
    changed=deepcopy(second)
    changed['business_decision']['items'][0]['outcome']='maintain'
    assert owner._objective_signature(packet,first,errors)!=owner._objective_signature(packet,changed,owner._safe_errors(packet,changed,ValueError()))


def test_summary_stale_error_is_fixed_and_does_not_forward_exception_text():
    from app.research_lab import team_summary_work as adapter
    packet=dict(current_business_request=dict(evidence=dict(items=[])))
    assert adapter.safe_errors(packet,{},ValueError('summary evidence is not current and eligible'))==[
        dict(path=['business_decision'],rule='summary_evidence_not_current')]
    assert 'PRIVATE_' not in str(adapter.safe_errors(packet,{},ValueError('PRIVATE_EXCEPTION')))


def test_continued_summary_reports_invalid_design_refs_instead_of_schema_error():
    item = dict(task_id='task', role='method', work_id='work', state='returned')
    evidence = dict(items=[item], materials={'dataset': 'Approved catalogue.'}, peer_assistance=[],
                    user_clarifications=[{'binding': 'confirmed'}])
    packet = dict(stage_origin=dict(stage='summary'), materials=evidence['materials'],
                  current_business_request=dict(stage='summary', evidence=evidence))
    raw = dict(business_decision=dict(items=[dict(task_id='task', role='method', work_id='work', outcome='unresolved',
        reason='Requires data.', basis='Catalogue only.')], next_step='wait_material', reason='Keep the scope.',
        design_revision=dict(clarification_binding='confirmed', design=dict(steps=['Review the scope.'],
            output='Design.', stop='Data required.', evidence_refs=['PRIVATE_TASK/WORK'], execution=None))))
    _, value = owner._parse(packet, raw)
    with pytest.raises(ValueError) as failure:
        summary.normalize(evidence, value)
    assert owner._safe_errors(packet, raw, failure.value) == dict(issues=[
        dict(path=['business_decision', 'design_revision', 'design', 'evidence_refs'], rule='material_references'),
    ])


def test_summary_reports_which_delivery_assessments_lack_support():
    from app.research_lab import team_rejection

    evidence = dict(items=[
        dict(task_id='data', role='data', work_id='one', state='returned', reply=dict(observed=None)),
        dict(task_id='challenge', role='challenge', work_id='two', state='returned'),
    ])
    raw = dict(items=[
        dict(task_id='data', role='data', work_id='one', outcome='adopt',
             delivery=dict(work_id='one', status='satisfied')),
        dict(task_id='challenge', role='challenge', work_id='two', outcome='maintain',
             delivery=dict(work_id='two', status='satisfied')),
    ])
    assert team_rejection.safe_errors(evidence, raw, ValueError())['issues'] == [
        dict(path=['items', 1, 'delivery', 'status'], rule='delivery_requires_supporting_work'),
    ]
    raw['items'][0]['delivery']['status'] = 'blocked'
    raw['items'][1]['outcome'] = 'adopt'
    assert team_rejection.safe_errors(evidence, raw, ValueError())['issues'] == [
        dict(path=[], rule='contract_rule'),
    ]


def test_issued_summary_reuses_proof_only_within_the_same_verification(tmp_path, monkeypatch):
    from app.api import research_role_transport as transport

    publication = dict(event=dict(owner_work_id='lead', owner_step_binding='step'))
    receipt = {'producer': 'confirmed receipt'}
    evidence = dict(primary_publication=publication, lead_owner_receipt=receipt, items=[], peer_assistance=[],
                    action_repairs=[], stalled_reviews=[], peer_update_reviews=[], coordination_decisions=[])
    issued = dict(binding='snapshot', event=dict(evidence=evidence, provenance={'dispatch_binding': 'tip'}))
    verified = []
    monkeypatch.setattr(summary, 'require_issued', lambda *a, **kw: issued)
    monkeypatch.setattr(dispatch, 'require_primary_publication', lambda *a: publication)
    monkeypatch.setattr(owner, 'require_result', lambda *a: receipt)
    monkeypatch.setattr(transport, '_verify_owner_work_completion', lambda *a, **kw: verified.append(receipt))
    monkeypatch.setattr(dispatch, '_history', lambda *a: [dict(binding='tip', event={'op': 'prepare'})])
    monkeypatch.setattr(summary, 'input_scope', lambda *a: {'materials': {}})
    monkeypatch.setattr(transport, '_require_tool_scope', lambda *a, **kw: None)
    memo = {}
    with closing(sqlite3.connect(tmp_path / 'snapshot.sqlite')) as db:
        db.execute('BEGIN')
        args = (db, tmp_path, 'project', 'version', 'chain', 'snapshot')
        assert transport._summary_issued_paid(*args, owner_memo=memo) == issued
        assert transport._summary_issued_paid(*args, owner_memo=memo) == issued
        assert len(verified) == 1
        with pytest.raises(ValueError, match='cyclic summary'):
            transport._summary_issued_paid(*args, owner_memo=memo, visiting={('summary_issued', 'snapshot')})
        assert transport._summary_issued_paid(*args, owner_memo={}) == issued
        assert len(verified) == 2


def test_lead_historical_step_survives_later_source_version_but_fresh_send_rejects(tmp_path):
    from test_team_lead_owner_work import prepared
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        notebook=dispatch.ws.view(db,dispatch.status(db,'v')['notebook'])
        dispatch.ws._append(db,notebook,dict(op='source',ref='catalog',value='后来新版本资料。'))
        assert owner.require_step(db,'v',packet,current=False)==packet
        with pytest.raises(ValueError,match='root materials changed'):
            owner.require_step(db,'v',packet,current=True)


def test_preparing_lead_cannot_create_summary_episode(tmp_path):
    from test_team_lead_owner_work import prepared
    from app.research_lab import team_summary_work as adapter
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        prepared(db)
        assert adapter.select_episode(db,'v','fixture') is None
        assert not [record for record in owner.records(db,'v') if record['stage_origin']['stage']=='summary']


def legacy_ineligible_claim(db, work_id, monkeypatch):
    """Build frozen pre-readiness history only, never the current scheduling path."""
    from app.research_lab import team_summary_work as adapter
    require = adapter.require_business_request
    with monkeypatch.context() as old:
        old.setattr(adapter, 'ready', lambda *_: True)
        old.setattr(adapter, 'require_business_request',
            lambda db, version, origin, packet, *, current, scope_memo=None, visiting=frozenset():
                require(db, version, origin, packet, current=False, scope_memo=scope_memo, visiting=visiting))
        return owner.prepare(db, 'p', work_id)


def test_summary_frozen_progress_survives_helper_return_and_next_step_uses_new_issued_facts(tmp_path, monkeypatch):
    from app.research_lab import team_consultation as peer,team_summary_work as adapter
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,selected,packet=opened(db)
        ask=dict(role='observer',question='实际交件有哪些解释限制？',decision_use='据此完成阶段汇总。',
            refs=['catalog'],continuation=progress()['task_progress'])
        owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=dict(ask_role=ask),producer=paid(packet))
        helper,=[task for task in dispatch.status(db,'p')['tasks'].values() if task['kind']=='assistance']
        frozen=legacy_ineligible_claim(db,work_id,monkeypatch)
        assert not summary.require_issued(db,'p',frozen['current_business_request']['issued_binding'])['event']['eligible']
        assert adapter.select_episode(db,'p','local-domain-fixture')==selected
        helper_request=dispatch.dispatch(db,'p',helper['task_id'])
        dispatch.collect(db,'p',helper['task_id'],binding=helper_request['binding'],reply=dict(status='supported',
            finding='当前交件仅支持材料说明，不是实际计算结果。',refs=['catalog']))
        assert owner.require_step(db,'p',frozen,current=False)==frozen
        with pytest.raises(ValueError, match='current and eligible'):
            owner.require_step(db,'p',frozen,current=True)
        result=owner.receive(db,'p',work_id,step_binding=frozen['binding'],raw=progress(),producer=paid(frozen))
        assert result['state']=='rejected'
        assert result['steps'][-1]['raw'] == progress()
        following=owner.prepare(db,'p',work_id)
        assert following['stage_origin']==packet['stage_origin'] and following['activation']==packet['activation']
        assert following['current_business_request']['issued_binding']!=frozen['current_business_request']['issued_binding']
        message,=following['peer_messages']
        assert 'peer:'+message['request_id'] in following['materials']
        assert summary._saved(db,'p') is None


def test_summary_final_from_a_frozen_ineligible_snapshot_returns_safely_to_its_owner(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,selected,packet=opened(db)
        ask=dict(role='observer',question='当前实际交件还有什么边界？',decision_use='完成当前阶段汇总。',refs=['catalog'],continuation=progress()['task_progress'])
        owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=dict(ask_role=ask),producer=paid(packet))
        frozen=legacy_ineligible_claim(db,work_id,monkeypatch)
        raw=dict(business_decision=answer(frozen['current_business_request']['evidence']))
        rejected=owner.receive(db,'p',work_id,step_binding=frozen['binding'],raw=raw,producer=paid(frozen))
        assert rejected['state']=='rejected' and rejected['steps'][-1]['raw']==raw
        assert rejected['steps'][-1]['safe_errors']==dict(issues=[dict(path=['business_decision'],rule='summary_evidence_not_current')])
        assert summary._saved(db,'p') is None
        assert all(step['receipt'] is None for step in rejected['steps'] if step['status']=='rejected')


def test_summary_repeated_wrong_work_does_not_treat_its_own_rejection_or_new_wording_as_facts(tmp_path):
    from app.research_lab import team_summary_work as adapter
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,selected,packet=opened(db)
        raw=dict(business_decision=answer(packet['current_business_request']['evidence']))
        raw['business_decision']['items'][0]['work_id']='PRIVATE_BAD_FIRST'
        first=owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert first['state']=='rejected' and summary._saved(db,'p') is None
        following=owner.prepare(db,'p',work_id)
        assert following['current_business_request']==packet['current_business_request']
        assert 'PRIVATE_BAD_FIRST' not in str(following)
        changed=deepcopy(raw)
        changed['business_decision']['items'][0].update(work_id='PRIVATE_BAD_SECOND',reason='只换一个说法。',basis='只换依据措辞。')
        changed['business_decision']['reason']='再换汇总的说法。'
        second=owner.receive(db,'p',work_id,step_binding=following['binding'],raw=changed,producer=paid(following))
        assert second['state']=='no_progress' and summary._saved(db,'p') is None
        assert adapter.select_episode(db,'p','local-domain-fixture')==selected
        # Existing stall escalation is distinct from new returned-work resumption.
        assert owner._work_resume_candidate(db, 'p', second) is None
        assert summary._saved(db, 'p') is None
        assert len([item for item in owner.records(db,'p') if item['stage_origin']['stage']=='summary'])==1
