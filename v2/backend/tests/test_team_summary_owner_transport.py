"""Issued summary facts require actual paid work and their own owner-stage ticket."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_actions as actions
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_owner_work as owner, team_summary_work as stage
from test_team_lead_owner_transport import env, lead_start, initial_owner, accept, prepare, decision
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def summary_owner(initial_owner):
    def create(*,paid_data=True):
        s=initial_owner
        accept(s,s['packet'],decision(s['packet']))
        with closing(sqlite3.connect(s['path'])) as db,db:
            primary,=dispatch.status(db,s['version'])['tasks'].values()
            request=dispatch.dispatch(db,s['version'],primary['task_id'])
        raw=sample_reply('data','dataset')
        if paid_data:
            s['outputs'].append(raw)
            assert s['provider'].role('data',request)==raw
        with closing(sqlite3.connect(s['path'])) as db,db:
            dispatch.collect(db,s['version'],primary['task_id'],binding=request['binding'],reply=raw)
            candidate=stage.select_episode(db,s['version'],s['project'])
            assert candidate is not None
            s['lead_wid']=s['wid']
            s['wid']=owner.ensure(db,s['version'],s['project'],candidate['stage_origin'],candidate['activation'])
            s['packet']=owner.prepare(db,s['version'],s['wid'])
        s['data_task']=primary['task_id']
        s['data_request']=request
        return s
    return create


def test_summary_owner_progress_real_helper_and_current_summary_use_actual_paid_lineage(summary_owner):
    s=summary_owner()
    initial=s['packet']
    assert initial['stage_origin']['stage']=='summary' and initial['terminal_context'] is None
    progress=dict(task_progress=dict(summary='已读实际阶段成果，继续核汇总解释边界。',evidence_refs=['dataset'],
        unresolved='材料口径不能代替实际覆盖，需同事复查表述。',next_action='continue',
        approach='先请独立职责复查限制，再本人决定逐项采纳。',decision_use='决定汇总采用依据和缺项。',wait_for=None))
    receipt=accept(s,initial,progress)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    ask_packet=prepare(s)
    ask=dict(ask_role=dict(role='observer',question='现有阶段意见是否能证明覆盖，汇总还应保留什么限制？',
        decision_use='本人据此决定采纳和缺项表述。',refs=['dataset'],continuation=None))
    accept(s,ask_packet,ask)
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=[job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='assistance']
        request=dispatch.dispatch(db,s['version'],helper['task_id'])
        assert summary._saved(db,s['version']) is None
        assert not summary.facts(db,s['version'])['eligible']
    raw=dict(status='supported',finding='目录与本阶段意见不能替代实际覆盖观测，汇总应保留缺项。',refs=['dataset'])
    s['outputs'].append(raw)
    assert s['provider'].role('observer',request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=request['binding'],reply=raw)
    final_packet=prepare(s)
    assert final_packet['owner_work_id']==initial['owner_work_id']
    assert final_packet['stage_origin']==initial['stage_origin']
    assert final_packet['current_business_request']['issued_binding']!=initial['current_business_request']['issued_binding']
    assert final_packet['current_business_request']['evidence']['binding']!=initial['stage_origin']['request_binding']
    assert len(final_packet['peer_messages'])==1
    raw=dict(business_decision=answer(final_packet['current_business_request']['evidence'],'wait_material'))
    # Optional Summary fields are intentionally absent from the actual model raw.
    assert 'exit_request' not in raw['business_decision']
    final=accept(s,final_packet,raw)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
    transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],final['application']['binding'])
    with actions._current(s['root'],s['project'],s['version'],final['application']['binding']) as (_,saved):
        assert saved['summary']['next_step']=='wait_material'
    with closing(sqlite3.connect(s['path'])) as db:
        row=summary.require_owner_summary(db,s['version'],final['application']['binding'])
        assert row['event']['producer']['slot']=='owner_work'
        assert row['event']['issued_binding']==final_packet['current_business_request']['issued_binding']
        assert owner.require_known_result(db,s['version'],s['wid'],final_packet['binding'])['raw']==raw
        assert summary._saved(db,s['version'])==row
    assert Counter(s['calls'])==Counter(owner_work=4,data=1,observer=1)
    print('SUMMARY_OWNER_PAID_EVIDENCE',dict(calls=s['calls'],saved=final['application']['binding'],
        owner=s['wid'],initial_issued=initial['current_business_request']['issued_binding'],
        final_issued=final_packet['current_business_request']['issued_binding'],actual_external_calls=0,formal_compute=0))


def test_issued_snapshot_with_unpaid_primary_work_cannot_authorize_a_summary_owner(summary_owner):
    s=summary_owner(paid_data=False)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].owner_work(s['packet'],transport.owner_work_ticket(s['project'],s['version'],s['packet']))
    assert s['calls']==before==['owner_work']


def test_locally_accepted_unpaid_summary_cannot_authorize_direct_actions(summary_owner):
    s=summary_owner()
    raw=dict(business_decision=answer(s['packet']['current_business_request']['evidence'],'wait_material'))
    receipt=accept(s,s['packet'],raw,paid=False)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        with actions._current(s['root'],s['project'],s['version'],receipt['application']['binding']):
            raise AssertionError('unpaid local summary must not reach an action consumer')
    assert s['calls']==before==['owner_work','data']


def test_unknown_summary_owner_keeps_original_issued_step_and_ticket(summary_owner):
    s=summary_owner()
    original=deepcopy(s['packet'])
    s['unknown']=True
    ticket=transport.owner_work_ticket(s['project'],s['version'],original)
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(original,ticket)
    with closing(sqlite3.connect(s['path'])) as db,db:
        selected=stage.select_episode(db,s['version'],s['project'])
        assert selected['owner_work_id']==s['wid']
        assert owner.prepare(db,s['version'],s['wid'])==original
        assert summary._saved(db,s['version']) is None
    assert s['calls']==['owner_work','data','owner_work']
