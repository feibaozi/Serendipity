"""Assignments preserve an authored wait and use their actual published children."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest
from jsonschema import Draft202012Validator
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, team_work_assignment as assignment
from app.research_lab import team_research_rounds as rounds, team_summary_work, team_workspace as ws
from app.api import research_team_round as review
from team_primary_fixture import current_primary
from test_team_dispatch import sample_reply
from test_team_summary_owner_work import paid


def opened(db):
    materials=dict(catalog='Synthetic catalogue.',team_capabilities=json.dumps(dict(
        dispatch_policy=assignment.RESEARCH_CONTINUATION_POLICY,role_design=True,authorized_to_execute=False)))
    primary=current_primary(db,'v',question='Check a bounded synthetic catalogue.',materials=materials,
        decision=dict(initial_answer='Check scope.',minimum_delivery='A supported scope judgment.',assignments=[dict(
            task_ref='initial',role='data',goal='Read catalogue.',completion_criteria='Report its scope.',
            refs=['catalog'],depends_on=[],method_delivery=None)]))
    published=rounds.publish(db,'v','local-domain-fixture',primary['publication']['binding'])
    tid=primary['task_ids']['initial'];request=dispatch.dispatch(db,'v',tid)
    dispatch.collect(db,'v',tid,binding=request['binding'],reply=sample_reply('data'))
    rounds.collect(db,'v','local-domain-fixture',published['round_id'],tid,dispatch._history(db,'v')[-1]['binding'])
    selected=team_summary_work.select_episode(db,'v','local-domain-fixture')
    wid=owner.ensure(db,'v','local-domain-fixture',selected['stage_origin'],selected['activation'])
    return wid,owner.prepare(db,'v',wid)


def action(mode='wait'):
    continuation=None if mode=='null' else dict(summary='I dispatched the missing scope checks.',
        unresolved='Await the assigned reports.',evidence_refs=['catalog'],next_action=mode)
    return dict(assign_work=dict(reason='Need independent catalogue checks.',tasks=[dict(task_ref=ref,
        role='data',goal='Check '+ref,completion_criteria='Report the bounded '+ref+' scope.',
        refs=['catalog'],depends_on=[],method_delivery=None) for ref in ('coverage','units')],continuation=continuation))


@pytest.mark.parametrize('mode',['null','wait','continue'])
def test_normal_assignment_preserves_wait_and_exact_children_across_restart(tmp_path,mode):
    path=tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        wid,packet=opened(db);raw=action(mode);original=deepcopy(raw)
        Draft202012Validator(packet['schema']).validate(raw)
        state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert state['state']==('ready' if mode=='continue' else 'waiting')
        review._record_round_owner(db,'v','local-domain-fixture',packet)
        assert raw==original
        receipt=owner.require_result(db,'v',wid,packet['binding'])
        actual=assignment.require_application(db,'v',receipt,receipt['application']['binding'])
        children=[t['task_id'] for t in actual['event']['assignments']]
        assert len(children)==2
        if mode!='null':
            assert owner.current_note(db,'v',wid,project='local-domain-fixture')['progress']['next_action']==mode
        before=deepcopy(owner.history(db,'v',wid))
        assert owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))['state']==state['state']
        assert owner.history(db,'v',wid)==before
        assert not assignment.results_ready(db,'v',receipt)
        assert not owner.pending(db,'v','local-domain-fixture')
    with closing(sqlite3.connect(path)) as db,db:
        assert owner.replay(db,'v',wid)['state']==state['state']
        for index,tid in enumerate(children):
            request=dispatch.dispatch(db,'v',tid)
            if index:
                dispatch.collect(db,'v',tid,binding=request['binding'],error='Controlled child failure.')
            else:
                dispatch.collect(db,'v',tid,binding=request['binding'],reply=sample_reply('data'))
            if not index:
                rounds.collect(db,'v','local-domain-fixture',list(rounds.rounds(db,'v','local-domain-fixture').values())[-1]['round_id'],
                    tid,dispatch._history(db,'v')[-1]['binding'])
            assert assignment.results_ready(db,'v',receipt)==bool(index)
        pending=owner.pending(db,'v','local-domain-fixture')
        assert len(pending)==1 and pending[0]['owner_work_id']==wid
        following=owner.prepare(db,'v',wid)
        assert following==owner.prepare(db,'v',wid)
        if mode!='null':assert following['prior_progress'][-1]['next_action']==mode
        assert len([r for r in owner.history(db,'v',wid) if r['event']['op']=='claim'])==2


def test_assignment_wait_schema_does_not_relax_standalone_due_peer_contract():
    parsed=assignment.AssignWork.model_validate(action()['assign_work']).model_dump()
    assert parsed['continuation']['next_action']=='wait' and parsed['continuation']['wait_for'] is None
    with pytest.raises(ValueError):dispatch.TaskProgress.model_validate(action()['assign_work']['continuation'])
    for waiting in (dict(kind='due',at='2026-12-03T00:00:00Z',purpose='Check later.'),dict(kind='peer',request_id='existing')):
        standalone=dict(action()['assign_work']['continuation'],wait_for=waiting)
        assert dispatch.TaskProgress.model_validate(standalone).wait_for is not None
        raw=action();raw['assign_work']['continuation']['wait_for']=waiting
        with pytest.raises(ValueError):assignment.AssignWork.model_validate(raw['assign_work'])


@pytest.mark.parametrize('fault',['foreign_task_ref','foreign_progress_ref','cycle','changed_material','revoked_capability'])
def test_waiting_assignment_retains_scope_and_current_material_guards(tmp_path,fault):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,packet=opened(db);raw=action()
        if fault=='foreign_task_ref':raw['assign_work']['tasks'][0]['refs']=['foreign']
        elif fault=='foreign_progress_ref':raw['assign_work']['continuation']['evidence_refs']=['foreign']
        elif fault=='cycle':
            raw['assign_work']['tasks'][0]['depends_on']=['units'];raw['assign_work']['tasks'][1]['depends_on']=['coverage']
        else:
            notebook=dispatch.status(db,'v')['notebook'];current=ws.view(db,notebook)
            ref='team_capabilities' if fault=='revoked_capability' else 'catalog'
            value=json.dumps(dict(dispatch_policy=assignment.RESEARCH_CONTINUATION_POLICY,role_design=False,
                authorized_to_execute=False)) if fault=='revoked_capability' else 'Changed authorized source.'
            ws.correct_source(db,notebook,parent=current['head'],ref=ref,value=value,reason='Source/capability revoked or replaced.')
        try:state=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        except Exception:
            assert fault in ('changed_material','revoked_capability')
        else:assert state['state'] in ('rejected','no_progress')
        assert not any(r['event']['op']==assignment.ASSIGNMENT_EVENT for r in dispatch._history(db,'v'))


@pytest.mark.parametrize('terminal',['returned','failed','blocked','stopped'])
def test_only_exact_published_children_settle_assignment_wait(monkeypatch,terminal):
    receipt=dict(application=dict(kind='assign_work',binding='applied-assignment'))
    tasks=dict(child=dict(state='dispatched'),unrelated=dict(state='returned'))
    monkeypatch.setattr(assignment,'require_application',lambda *a:dict(event=dict(assignments=[dict(task_id='child')])))
    monkeypatch.setattr(dispatch,'status',lambda *a:dict(tasks=tasks))
    assert not assignment.results_ready(None,'v',receipt)
    tasks['unrelated']['state']='working';tasks['child']['state']=terminal
    assert assignment.results_ready(None,'v',receipt)
