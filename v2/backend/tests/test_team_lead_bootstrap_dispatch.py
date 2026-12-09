"""Real preparation is distinct from a paid owner's one-time primary publication."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab.planning import canonical, seal
from app.research_lab import team_consultation as peer, team_owner_work as owner
from test_team_lead_owner_work import prepared, paid, progress, decision


def bootstrap(db):
    question='银行与科技盘中联动：核已审目录口径和覆盖边界。'
    materials=dict(dataset=canonical(dict(kind='synthetic_catalogue',description='Approved directory metadata only')))
    root_request=rounds.lead_request(question,materials,'v')
    kwargs=dict(project='fixture',question=question,materials=materials,
        lead_request_binding=seal(root_request),authorization_binding='a'*64)
    return dispatch.bootstrap(db,'v',**kwargs),kwargs


def test_real_bootstrap_has_no_delivery_or_primary_and_cannot_summarize(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        state,kwargs=bootstrap(db)
        assert state['phase']=='preparing' and state['state']=='awaiting_lead'
        assert state['first_reply'] is None and state['tasks']=={} and state['primary_publication'] is None
        rows=dispatch._history(db,'v')
        first,=rows
        assert first['event']['op']=='prepare' and 'first_reply' not in first['event']
        assert first['event']['authorization_binding']==kwargs['authorization_binding']
        notebook=workspace.view(db,state['notebook'])
        assert set(notebook['items'])=={'scope'} and notebook['version']==seal(first['event'])
        assert notebook['items']['scope']==dict(kind='confirmed',text=kwargs['question'],refs=['_question'])
        assert notebook['sources']==dict(kwargs['materials'],_question=kwargs['question'])
        assert not notebook['work'] and not notebook['progress']
        before=deepcopy(notebook)
        assert dispatch.bootstrap(db,'v',**kwargs)==state
        assert summary.status(db,'v')['state']=='awaiting_lead'
        with pytest.raises(ValueError,match='summary|primary|lead'):
            summary.preview(db,'v')
        with pytest.raises(ValueError,match='publication|published|primary'):
            dispatch.require_primary_publication(db,'v')
        assert workspace.view(db,state['notebook'])==before and dispatch.status(db,'v')==state
        with pytest.raises(ValueError,match='different|conflict|already'):
            dispatch.bootstrap(db,'v',**dict(kwargs,authorization_binding='b'*64))
        assert dispatch.status(db,'v')==state


def test_bootstrap_does_not_reinterpret_an_old_start_as_an_empty_project(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        dispatch.specialist_rounds.initialize(db)
        old=dict(op='start',retained_legacy_marker='ENGINEERING_OLD_RECORD_DO_NOT_REWRITE')
        dispatch._append(db,'v',[],old)
        before=deepcopy(dispatch._history(db,'v'))
        with pytest.raises(ValueError,match='different|legacy|reconciliation|already'):
            bootstrap(db)
        assert dispatch._history(db,'v')==before


def test_prelead_helper_work_survives_exact_publication_and_paid_summary_lineage(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        first=owner.prepare(db,'v',work_id)
        owner.receive(db,'v',work_id,step_binding=first['binding'],raw=progress(),producer=paid(first))
        asking=owner.prepare(db,'v',work_id)
        request=dict(ask_role=dict(role='observer',question='摘要能证明实际覆盖吗？',decision_use='决定首批派工的证据边界。',
                                  refs=['catalog'],continuation=None))
        owner.receive(db,'v',work_id,step_binding=asking['binding'],raw=request,producer=paid(asking))
        state=dispatch.status(db,'v')
        helper,=state['tasks'].values()
        assert state['phase']=='preparing' and state['first_reply'] is None and helper['kind']=='assistance'
        assert work_id not in state['tasks'] and 'delivery' not in workspace.view(db,state['notebook'])['items']
        sent=dispatch.dispatch(db,'v',helper['task_id'])
        sent_record=dispatch._sent(dispatch._history(db,'v'),helper['task_id'])
        assert set(sent_record['task']['context'])=={'scope'}
        reply=dict(status='supported',finding='摘要仅支持目录口径，不证明实际覆盖。',refs=['catalog'])
        dispatch.collect(db,'v',helper['task_id'],binding=sent['binding'],reply=reply)
        before=deepcopy(workspace.view(db,state['notebook']))
        assert dispatch.status(db,'v')['state']=='awaiting_lead'
        assert summary.status(db,'v')['binding'] is None
        with pytest.raises(ValueError,match='summary'):
            summary.preview(db,'v')
        final=owner.prepare(db,'v',work_id)
        ref='peer:'+helper['request_id']
        assert ref in final['materials']
        assert ref in final['schema']['$defs']['TaskJob']['properties']['refs']['items']['enum']
        raw=dict(business_decision=decision(refs=sorted(final['materials'])))
        result=owner.receive(db,'v',work_id,step_binding=final['binding'],raw=raw,producer=paid(final))
        assert result['state']=='completed'
        state=dispatch.status(db,'v')
        assert state['phase']=='primary_assigned' and state['first_reply']['minimum_delivery']==raw['business_decision']['minimum_delivery']
        publication=dispatch.require_primary_publication(db,'v')
        native,=[task for task in state['tasks'].values() if task['kind']=='primary']
        assert dispatch.require_primary_origin(db,'v',native['task_id'])==publication
        with pytest.raises(ValueError,match='native primary'):
            dispatch.require_primary_origin(db,'v',helper['task_id'])
        notebook=workspace.view(db,state['notebook'])
        assert notebook['work']==before['work'] and notebook['sources']==before['sources']
        assert dispatch._sent(dispatch._history(db,'v'),helper['task_id'])==sent_record
        native_packet=dispatch.dispatch(db,'v',native['task_id'])
        native_sent=dispatch._sent(dispatch._history(db,'v'),native['task_id'])
        assert set(native_sent['task']['context'])=={'scope','delivery'}
        assert set(native_sent['task']['materials'])==set(final['materials'])
        dispatch.collect(db,'v',native['task_id'],binding=native_packet['binding'],
            reply=dict(observed=None,refs=[],limits=[dict(kind='missing',text='仍无实际覆盖观测。',refs=['catalog',ref],recheck='有据覆盖材料到达。')]))
        evidence=summary.preview(db,'v')
        assert evidence['primary_publication']==publication
        assert evidence['lead_owner_receipt']==owner.require_result(db,'v',work_id,final['binding'])
        assert evidence['lead_input_scope']==owner.require_input_scope(db,'v',final)
        assert len(evidence['items'])==1 and evidence['items'][0]['task_id']==native['task_id']
        assert len(evidence['peer_assistance'])==1
        assert evidence['peer_assistance'][0]['work_id']==state['tasks'][helper['task_id']]['work_id']


def test_publication_requires_role_explicit_complete_scope_after_real_peer_input(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        asking=owner.prepare(db,'v',work_id)
        owner.receive(db,'v',work_id,step_binding=asking['binding'],
            raw=dict(ask_role=dict(role='observer',question='目录摘要的证据边界是什么？',
                decision_use='决定首批任务须保留的限制。',refs=['catalog'],continuation=None)),producer=paid(asking))
        helper,=dispatch.status(db,'v')['tasks'].values()
        sent=dispatch.dispatch(db,'v',helper['task_id'])
        dispatch.collect(db,'v',helper['task_id'],binding=sent['binding'],
            reply=dict(status='supported',finding='目录摘要不能证明覆盖。',refs=['catalog']))
        before=deepcopy(workspace.view(db,dispatch.status(db,'v')['notebook']))
        packet=owner.prepare(db,'v',work_id)
        ref='peer:'+helper['request_id']
        assert ref in packet['materials']
        rejected=owner.receive(db,'v',work_id,step_binding=packet['binding'],
            raw=dict(business_decision=decision(refs=['catalog'])),producer=paid(packet))
        assert rejected['state']=='rejected'
        assert dispatch.status(db,'v')['phase']=='preparing'
        assert workspace.view(db,before['project'])==before
        assert not any(row['event']['op']=='primary_publication' for row in dispatch._history(db,'v'))
        corrected=owner.prepare(db,'v',work_id)
        assert corrected['repair_context']['step_binding']==packet['binding']
        owner.receive(db,'v',work_id,step_binding=corrected['binding'],
            raw=dict(business_decision=decision(refs=sorted(corrected['materials']))),producer=paid(corrected))
        publication=dispatch.require_primary_publication(db,'v')
        assert all(ref in task['refs'] for task in publication['event']['first_reply']['assignments'])
        assert workspace.view(db,before['project'])['work']==before['work']


def test_technical_failure_after_workspace_publication_rolls_back_the_entire_business_result(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',work_id)
        original=workspace.publish_primary
        before_state=deepcopy(dispatch.status(db,'v'))
        before_notebook=deepcopy(workspace.view(db,before_state['notebook']))
        before_owner=deepcopy(owner.replay(db,'v',work_id))
        def interrupt(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError('Fixed local technical interruption after workspace publication')
        monkeypatch.setattr(workspace,'publish_primary',interrupt)
        raw=dict(business_decision=decision())
        with pytest.raises(RuntimeError,match='technical interruption'):
            owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert dispatch.status(db,'v')==before_state
        assert workspace.view(db,before_state['notebook'])==before_notebook
        assert owner.replay(db,'v',work_id)==before_owner
        monkeypatch.setattr(workspace,'publish_primary',original)
        owner.receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        publication=dispatch.require_primary_publication(db,'v')
        assert publication['event']['owner_step_binding']==packet['binding']
        assert len([row for row in dispatch._history(db,'v') if row['event']['op']=='primary_publication'])==1
