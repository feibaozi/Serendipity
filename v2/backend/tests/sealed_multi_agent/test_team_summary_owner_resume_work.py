"""A real new helper work should resume the same no-progress summary owner."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch,team_dispatch_summary as summary,team_owner_work as owner
from app.research_lab import team_peer_update_review as work_records
from app.research_lab import team_summary_work as adapter
from app.research_lab import team_owner_stall
from test_team_dispatch_summary import answer,complete
from test_team_dispatch import sample_reply
from test_team_summary_owner_work import opened,paid,progress


def test_actual_helper_work_resumes_no_progress_summary_owner_without_readonly_writes(tmp_path):
    path=tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        work_id,selected,initial=opened(db)
        ask=dict(role='observer',question='当前交件能支持哪些汇总判断，哪些仍缺实际证据？',
            decision_use='据真实复查意见决定汇总中的采纳、限制与下一步。',refs=['catalog'],continuation=progress()['task_progress'])
        owner.receive(db,'p',work_id,step_binding=initial['binding'],raw=dict(ask_role=ask),producer=paid(initial))
        helper,=[task for task in dispatch.status(db,'p')['tasks'].values() if task['kind']=='assistance']
        helper_request=dispatch.dispatch(db,'p',helper['task_id'])
        first=owner.prepare(db,'p',work_id)
        assert not summary.require_issued(db,'p',first['current_business_request']['issued_binding'])['event']['eligible']
        raw=dict(business_decision=answer(first['current_business_request']['evidence']))
        rejected=owner.receive(db,'p',work_id,step_binding=first['binding'],raw=raw,producer=paid(first))
        assert rejected['state']=='rejected' and summary._saved(db,'p') is None
        second=owner.prepare(db,'p',work_id)
        assert second['current_business_request']==first['current_business_request']
        stopped=owner.receive(db,'p',work_id,step_binding=second['binding'],raw=raw,producer=paid(second))
        assert stopped['state']=='no_progress' and summary._saved(db,'p') is None
        old_steps=deepcopy(stopped['steps'])
        known=owner.require_known_result(db,'p',work_id,second['binding'])
        assert known['status']=='no_progress' and known['raw']==raw
        assert dispatch.status(db,'p')['tasks'][helper['task_id']]['state']=='dispatched'
        db.commit()
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('BEGIN')
            changes=reader.total_changes
            actual = owner.replay(reader, 'p', work_id)
            assert owner._work_resume_candidate(reader, 'p', actual) is None
            assert team_owner_stall.candidate(reader, 'p', actual)['source']['result_binding'] == known['result_binding']
            assert reader.total_changes==changes
        dispatch.collect(db,'p',helper['task_id'],binding=helper_request['binding'],reply=dict(status='supported',
            finding='现有交件只支持材料解释，汇总仍须保留未计算和覆盖缺项。',refs=['catalog']))
        work_id_actual=dispatch.status(db,'p')['tasks'][helper['task_id']]['work_id']
        completion=work_records.work_record(db,'p',helper['task_id'],work_id_actual)['completion']['binding']
        assert owner.replay(db,'p',work_id)['steps']==old_steps
        db.commit()
        # This is the missing bridge: readiness discovery must not issue/capture a new packet.
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('BEGIN')
            changes=reader.total_changes
            pending=[item for item in owner.pending(reader,'p','local-domain-fixture') if item['owner_work_id']==work_id]
            assert reader.total_changes==changes
            assert len(pending)==1,'A real new helper work must make the original no-progress summary owner runnable'
            assert pending[0]['stage_origin']==selected['stage_origin'] and pending[0]['activation']==selected['activation']
        resumed=owner.prepare(db,'p',work_id)
        context=resumed['work_resume_context']
        assert context['from']==dict(step_binding=second['binding'],result_binding=known['result_binding'],
            status='no_progress',safe_errors=known['safe_errors'])
        fact,=context['works']
        assert (fact['task_id'],fact['work_id'],fact['completion_binding'])==(helper['task_id'],work_id_actual,completion)
        assert context['purpose']==dict(minimum_delivery=resumed['minimum_delivery'],work_uses=[dict(kind='assistance',
            task_id=helper['task_id'],work_id=work_id_actual,request_id=helper['request_id'],
            parent_origin=helper['parent_origin'],decision_use=ask['decision_use'])])
        assert resumed['owner_work_id']==work_id and resumed['activation']==initial['activation']
        assert resumed['parent_step_binding']==known['result_binding'] and resumed['repair_context'] is None
        assert owner.replay(db,'p',work_id)['steps'][:len(old_steps)]==old_steps
        assert owner.require_known_result(db,'p',work_id,second['binding'])==known
        assert summary._saved(db,'p') is None


def test_actual_primary_correction_work_has_its_original_assignment_use_and_readonly_candidate(tmp_path):
    """Local coordinator format correction is domain evidence, not autonomous/paid proof."""
    path=tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        complete(db,fail=True,roles=('data','custodian'))
        state=dispatch.status(db,'p')
        task,=[job for job in state['tasks'].values() if job['role']=='data']
        assert task['state']=='failed'
        selected=adapter.select_episode(db,'p','local-domain-fixture')
        work_id=owner.ensure(db,'p','local-domain-fixture',selected['stage_origin'],selected['activation'])
        first=owner.prepare(db,'p',work_id)
        raw=dict(business_decision=answer(first['current_business_request']['evidence']))
        for item in raw['business_decision']['items']:
            if item['role']=='custodian':
                item['work_id']='BAD_CUSTODIAN_WORK'
        rejected=owner.receive(db,'p',work_id,step_binding=first['binding'],raw=raw,producer=paid(first))
        assert rejected['state']=='rejected'
        second=owner.prepare(db,'p',work_id)
        stopped=owner.receive(db,'p',work_id,step_binding=second['binding'],raw=raw,producer=paid(second))
        assert stopped['state']=='no_progress' and adapter.resume_candidate(db,'p',stopped) is None
        before=deepcopy(stopped['steps'])
        state=dispatch.status(db,'p')
        corrected=dispatch.feedback(db,'p',task['task_id'],expected_head=state['head'],binding=task['binding'],
            issue='format',kind='format',note='纠正原回执格式，保持原任务和材料范围。')
        assert corrected['action']=='correct'
        request=dispatch.dispatch(db,'p',task['task_id'])
        dispatch.collect(db,'p',task['task_id'],binding=request['binding'],reply=sample_reply('data'))
        actual_work=dispatch.status(db,'p')['tasks'][task['task_id']]['work_id']
        db.commit()
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('BEGIN')
            changes=reader.total_changes
            candidate=adapter.resume_candidate(reader,'p',owner.replay(reader,'p',work_id))
            assert reader.total_changes==changes
            fact,=candidate['works']
            assert (fact['task_id'],fact['work_id'])==(task['task_id'],actual_work)
            assert candidate['purpose']==dict(minimum_delivery=first['minimum_delivery'],work_uses=[dict(kind='primary',
                task_id=task['task_id'],work_id=actual_work,goal=task['goal'],completion_criteria=task['completion_criteria'])])
        resumed=owner.prepare(db,'p',work_id)
        assert resumed['work_resume_context']['works']==candidate['works']
        assert resumed['work_resume_context']['purpose']==candidate['purpose']
        assert owner.replay(db,'p',work_id)['steps'][:len(before)]==before
        assert not [item for item in resumed['input_origins'] if item['kind']=='related_work']
        assert resumed['materials']==second['materials'] and resumed['source_versions']==second['source_versions']


def test_summary_returned_work_rejects_cross_prefix_or_changed_work_identity(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,_,packet=opened(db)
        evidence=packet['current_business_request']['evidence']
        facts=adapter.returned_work_facts(db,'p',evidence)
        assert len(facts)==1
        changed=deepcopy(evidence)
        changed['items'][0]['work_id']='PRIVATE_WRONG_COMPLETION'
        with pytest.raises(ValueError,match='exact snapshot'):
            adapter.returned_work_facts(db,'p',changed)
        with pytest.raises(ValueError,match='exact research dispatch prefix'):
            adapter.returned_work_facts(db,'other-project',evidence)
        assert adapter.returned_work_facts(db,'p',evidence)==facts


def test_claimed_resume_keeps_its_original_packet_when_another_helper_work_arrives(tmp_path):
    path=tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        work_id,_,packet=opened(db)
        requests=[]
        for role in ('observer','challenge'):
            ask=dict(role=role,question='请从本职责核当前交件的解释边界。',decision_use='据实际意见调整汇总的限制表达。',
                refs=['catalog'],continuation=progress()['task_progress'])
            owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=dict(ask_role=ask),producer=paid(packet))
            helper=[task for task in dispatch.status(db,'p')['tasks'].values() if task['kind']=='assistance' and task['role']==role][0]
            requests.append((helper['task_id'],dispatch.dispatch(db,'p',helper['task_id'])))
            packet=owner.prepare(db,'p',work_id)
        raw=dict(business_decision=answer(packet['current_business_request']['evidence']))
        assert owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))['state']=='rejected'
        packet=owner.prepare(db,'p',work_id)
        stopped=owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert stopped['state']=='no_progress'
        first_id,first=requests[0]
        dispatch.collect(db,'p',first_id,binding=first['binding'],reply=dict(status='supported',finding='首份真实意见保留覆盖限制。',refs=['catalog']))
        resumed=owner.prepare(db,'p',work_id)
        assert len(resumed['work_resume_context']['works'])==1
        second_id,second=requests[1]
        dispatch.collect(db,'p',second_id,binding=second['binding'],reply=dict(status='supported',finding='第二份实际意见仍不替代计算。',refs=['catalog']))
        db.commit()
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('BEGIN')
            changes=reader.total_changes
            descriptor,=[item for item in owner.pending(reader,'p','local-domain-fixture') if item['owner_work_id']==work_id]
            assert descriptor['state']=='claimed' and descriptor['packet']==resumed and descriptor['ticket']==owner.ticket(resumed)
            assert reader.total_changes==changes
        changes=db.total_changes
        assert owner.prepare(db,'p',work_id)==resumed
        assert db.total_changes==changes


def test_resume_context_rejects_other_episode_or_false_prior_completion(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,packet=opened(db)
        raw=dict(business_decision=answer(packet['current_business_request']['evidence']))
        raw['business_decision']['items'][0]['work_id']='BAD_WORK'
        owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        packet=owner.prepare(db,'p',work_id)
        stopped=owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert stopped['state']=='no_progress'
        previous=stopped['steps'][-1]
        business=packet['current_business_request']
        assert adapter.resume_context(db,'p',previous,business) is None
        with pytest.raises(ValueError,match='crosses an owner episode'):
            adapter.resume_context(db,'p',previous,{**business,'episode_binding':'OTHER_OWNER'})
        changed=deepcopy(previous)
        changed['result_binding']='FALSE_NO_PROGRESS_RESULT'
        with pytest.raises(ValueError,match='exact known no-progress'):
            adapter.resume_context(db,'p',changed,business)
