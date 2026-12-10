"""Lead owner starts from the real question, before any primary assignment."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api.research_metadata_jobs import MetadataDecision
from app.api.research_team_round import lead_request
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_lead_work as lead
from app.research_lab.planning import seal


def decision(*, refs=None):
    return dict(initial_answer='先核合成材料的口径与限制。', minimum_delivery='提交有出处的口径与剩余问题。',
        assignments=[dict(task_ref='inspect',role='data',goal='核合成材料口径。',
            completion_criteria='列可支持结论与限制。',refs=refs or ['catalog'],depends_on=[])])


def test_lead_business_parser_accepts_the_real_metadata_decision_instead_of_coordination(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, 'v', work_id)
        assert owner.require_step(db, 'v', packet, current=True) == packet
        kind,value=owner._parse(packet,dict(business_decision=decision()))
        assert kind=='business_decision' and value==MetadataDecision.model_validate(decision()).model_dump()


def prepared(db):
    question='如何核查这个合成材料的口径与限制？'
    materials={'catalog':'已审合成摘要，无原始序列。'}
    bare=lead_request(question,materials,'v')
    state=dispatch.bootstrap(db,'v',project='fixture',question=question,materials=materials,
        lead_request_binding=seal(bare),authorization_binding=seal(['fixture-authorization']))
    row=dispatch._history(db,'v')[0]
    origin=dict(stage='lead',request_binding=seal(bare))
    activation=dict(stage='lead',prepare_binding=row['binding'])
    work_id=owner.ensure(db,'v','fixture',origin,activation)
    return work_id,origin,activation,state


def paid(packet):
    return dict(slot='owner_work',ticket=owner.ticket(packet),wire_hash=seal(packet))


def progress():
    return dict(task_progress=dict(summary='已读原题与合成材料，先区分可观察信息与设计假设，据此安排首批职责。',evidence_refs=['catalog'],
        unresolved='需要核查摘要是否足以设计验证。',next_action='continue',
        wait_for=None))


def test_lead_initial_packet_has_no_terminal_or_fabricated_first_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,origin,activation,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        assert packet['stage_origin']==origin and packet['activation']==activation
        assert packet['minimum_delivery'] is None and packet['terminal_context'] is None
        assert packet['work_resume_context'] is None and packet['repair_context'] is None
        assert packet['input_origins']==[dict(kind='business_request',binding=packet['business_request_binding'])]
        assert dispatch.status(db,'v')['first_reply'] is None and dispatch.status(db,'v')['tasks']=={}
        result=owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        assert result['state']=='ready'
        following=owner.prepare(db,'v',work_id)
        assert following['current_business_request']==packet['current_business_request']
        assert following['prior_progress']==[progress()['task_progress']]


def test_lead_business_publication_preserves_exact_owner_and_is_idempotent(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        raw=dict(business_decision=decision())
        result=owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='completed'
        publication=dispatch.require_primary_publication(db,'v')
        receipt=owner.require_result(db,'v',work_id,packet['binding'])
        assert receipt['application']==dict(kind='business_decision',binding=publication['binding'])
        assert publication['event']['owner_result_binding']==receipt['result_binding']
        before=deepcopy(dispatch._history(db,'v'))
        assert owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))==result
        assert dispatch._history(db,'v')==before
        assert owner.require_step(db,'v',packet,current=False)==packet
        with pytest.raises(ValueError):
            owner.ensure(db,'v','fixture',packet['stage_origin'],packet['activation'])


def test_lead_activation_rejects_a_fake_terminal_wrong_prepare_and_wrong_project(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,origin,activation,_=prepared(db)
        before=deepcopy(owner.history(db,'v',work_id))
        for bad in (dict(stage='coordination',request_binding=origin['request_binding'],terminal_result_binding='fake',terminal_status='hold',works=[]),
                    dict(stage='lead',prepare_binding='fake')):
            with pytest.raises(ValueError):
                owner.ensure(db,'v','fixture',origin,bad)
        with pytest.raises(ValueError):
            owner.ensure(db,'v','other-project',origin,activation)
        assert owner.history(db,'v',work_id)==before


def test_lead_schema_advertises_the_actual_derived_refs_without_mutating_business_roots(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        original=deepcopy(packet['current_business_request'])
        schema=owner._schema(original,{**packet['materials'],'peer:actual-ref':'derived-safe-opinion'})
        assert 'peer:actual-ref' in schema['$defs']['TaskJob']['properties']['refs']['items']['enum']
        assert 'peer:actual-ref' in schema['$defs']['AskRole']['properties']['refs']['items']['enum']
        assert packet['current_business_request']==original and 'peer:actual-ref' not in original['materials']


def test_lead_safe_errors_identify_real_reference_duplicate_dependency_and_cycle_rules(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        invalid=decision(refs=['PRIVATE_BAD_SOURCE'])
        errors=owner._safe_errors(packet,dict(business_decision=invalid),ValueError('PRIVATE_ARBITRARY_ERROR'))
        assert dict(path=['business_decision','assignments',0,'refs'],rule='material_references') in errors['issues']
        assert 'PRIVATE_' not in str(errors)
        duplicate=decision()
        duplicate['assignments'].append(deepcopy(duplicate['assignments'][0]))
        errors=owner._safe_errors(packet,dict(business_decision=duplicate),ValueError())
        assert any(issue['rule']=='task_identity' for issue in errors['issues'])
        invalid_dependency=decision()
        invalid_dependency['assignments'][0]['depends_on']=['PRIVATE_MISSING_TASK']
        errors=owner._safe_errors(packet,dict(business_decision=invalid_dependency),ValueError())
        assert dict(path=['business_decision','assignments',0,'depends_on'],rule='dependency_contract') in errors['issues']
        cyclic=decision()
        cyclic['assignments'].append({**deepcopy(cyclic['assignments'][0]),'task_ref':'check'})
        cyclic['assignments'][0]['depends_on']=['check']
        cyclic['assignments'][1]['depends_on']=['inspect']
        errors=owner._safe_errors(packet,dict(business_decision=cyclic),ValueError())
        assert dict(path=['business_decision','assignments'],rule='dependency_cycle') in errors['issues']


def test_lead_rejected_signature_ignores_wording_and_invalid_refs_but_keeps_legal_graph_choices(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        first=dict(business_decision=decision(refs=['PRIVATE_FIRST']))
        second=deepcopy(first)
        second['business_decision']['initial_answer']='仅换一句判断。'
        second['business_decision']['minimum_delivery']='仅换交付描述。'
        second['business_decision']['assignments'][0].update(goal='仅换目标。',completion_criteria='仅换标准。',refs=['PRIVATE_SECOND'])
        def signature(raw):
            return owner._objective_signature(packet,raw,owner._safe_errors(packet,raw,ValueError()))
        assert signature(first)==signature(second)
        changed=deepcopy(second)
        changed['business_decision']['assignments'][0]['role']='observer'
        assert signature(changed)!=signature(second)
        changed['business_decision']['assignments'][0]['refs']=['catalog']
        assert signature(changed)!=signature(second)


def test_lead_business_reconstruction_rejects_modified_root_packet(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,origin,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        changed=deepcopy(packet['current_business_request'])
        changed['materials']['catalog']='伪造新材料。'
        changed['binding']=seal({key:value for key,value in changed.items() if key!='binding'})
        with pytest.raises(ValueError,match='immutable'):
            lead.require_business_request(db,'v',origin,changed,current=False)
        with pytest.raises(ValueError):
            owner.require_step(db,'v',{**packet,'terminal_context':dict(status='hold')},current=False)


def test_real_lead_cycle_returns_safely_to_the_same_owner_then_publishes_its_corrected_graph(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        cyclic=decision()
        cyclic['assignments'].append({**deepcopy(cyclic['assignments'][0]),'task_ref':'check'})
        cyclic['assignments'][0]['depends_on']=['check']
        cyclic['assignments'][1]['depends_on']=['inspect']
        raw=dict(business_decision=cyclic)
        rejected=owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert rejected['state']=='rejected'
        assert rejected['steps'][0]['raw']==raw and dispatch.status(db,'v')['phase']=='preparing'
        assert dispatch.status(db,'v')['tasks']=={}
        next_packet=owner.prepare(db,'v',work_id)
        assert next_packet['repair_context']['safe_errors']==dict(issues=[
            dict(path=['business_decision','assignments'],rule='dependency_cycle')])
        assert 'rejected_reply' not in next_packet and 'check' not in str(next_packet['repair_context'])
        result=owner.receive(db,'v',work_id,step_binding=next_packet['binding'],
            raw=dict(business_decision=decision()),producer=paid(next_packet))
        assert result['state']=='completed' and result['steps'][0]==rejected['steps'][0]
        assert len(dispatch.status(db,'v')['tasks'])==1
        publication=dispatch.require_primary_publication(db,'v')
        assert publication['event']['owner_step_binding']==next_packet['binding']


def test_real_lead_same_invalid_contract_does_not_loop_on_new_wording_or_random_bad_refs(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        invalid=dict(business_decision=decision(refs=['PRIVATE_FIRST']))
        first=owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=invalid,producer=paid(packet))
        assert first['state']=='rejected'
        next_packet=owner.prepare(db,'v',work_id)
        assert 'PRIVATE_FIRST' not in str(next_packet)
        invalid=deepcopy(invalid)
        invalid['business_decision']['assignments'][0].update(refs=['PRIVATE_SECOND'],goal='只换目标描述。')
        second=owner.receive(db,'v',work_id,step_binding=next_packet['binding'],raw=invalid,producer=paid(next_packet))
        assert second['state']=='no_progress'
        from app.research_lab import team_owner_stall as stall
        pending = owner.pending(db, 'v', 'fixture')
        assert len(pending) == 1 and pending[0]['owner_work_id'] == work_id
        candidate = stall.candidate(db, 'v', second)
        assert candidate is not None and candidate['source']['step_binding'] == next_packet['binding']
        stall_packet = owner.prepare(db, 'v', work_id)
        assert stall_packet['stall_context']['source'] == candidate['source']
        assert owner.prepare(db, 'v', work_id) == stall_packet
        repeated = owner.receive(db, 'v', work_id, step_binding=stall_packet['binding'],
            raw=invalid, producer=paid(stall_packet))
        assert repeated['state'] == 'no_progress'
        assert stall.candidate(db, 'v', repeated) is None
        assert owner.pending(db, 'v', 'fixture') == []
        with pytest.raises(ValueError, match='no runnable next step'):
            owner.prepare(db, 'v', work_id)
        events = owner.history(db, 'v', work_id)
        assert sum(row['event']['op'] == 'stall_open' for row in events) == 1
        assert sum(row['event']['op'] == 'stall_read' for row in events) == 1
        assert dispatch.status(db,'v')['phase']=='preparing' and dispatch.status(db,'v')['tasks']=={}
