"""Read-only lead activation must not turn a new contract into permission to reask old tickets."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE


@pytest.fixture
def lead_start(env, monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：先核原题和资料边界，再由负责人明确任务。',env.d['dataset_id'])
    chain=ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    question,materials,version,path=rounds.context(root,project)
    base=rounds.lead_request(question,materials,version)
    s=dict(root=root,workspace=env.ws,project=project,chain=chain,question=question,materials=materials,
        version=version,path=path,base=base,calls=[])
    def legacy(status='returned'):
        messages=transport._Provider._messages(base)
        protocol=transport._Wire('lead',messages)
        raw=dict(initial_answer='资料边界先核。',minimum_delivery='有据意见及缺口。',assignments=[dict(task_ref='scope',
            role='data',goal='核已审资料。',completion_criteria='保留出处和缺口。',refs=['dataset'],depends_on=[])])
        def send(route,packet,output,*,before_send,build_messages):
            before_send();s['calls'].append('legacy_lead')
            if status=='unknown':
                raise OSError('Fixed legacy initial lead transport interruption')
            return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
        monkeypatch.setattr(transport.model_channel,'send_once',send)
        access=ModelAccess(env.ws,ROUTE,live_enabled=True,protocol=protocol,chain_id=chain,round_number=1)
        grant=access.authorize(project,messages,approved_by=getpass.getuser(),max_calls=1,max_tokens=None,max_cost_micros=None,
            output_tokens=None,live_authorized=True,external_allowed=True)
        ticket=seal(['precompute_team',project,version,'lead'])
        result=access.invoke(grant,messages,ticket)
        assert result['status']==status
        return ticket,raw
    s['legacy']=legacy
    return s


@pytest.mark.parametrize('status',['returned','unknown'])
def test_legacy_initial_ticket_blocks_a_new_lead_start_without_mutation(lead_start,status):
    s=lead_start
    ticket,_=s['legacy'](status)
    with s['workspace'].connection(readonly=True) as db:
        before=list(db.iterdump())
    with pytest.raises(ValueError,match='legacy') as stopped:
        transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])
    assert isinstance(stopped.value,transport.LegacyLeadIntakePending)
    assert ticket in stopped.value.tickets
    with s['workspace'].connection(readonly=True) as db:
        assert list(db.iterdump())==before
    assert s['calls']==['legacy_lead'] and not s['path'].exists()


def test_fresh_lead_start_context_is_exact_readonly_and_binds_current_authorization(lead_start):
    s=lead_start
    with s['workspace'].connection(readonly=True) as db:
        before=list(db.iterdump())
    actual=transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])
    assert set(actual)=={'question','materials','review_version','lead_request_binding','authorization_binding'}
    expected=seal(dict(chain_id=s['chain'],team_authorization='a'*64,root_project=s['project'],
                       review_version=s['version'],lead_request_binding=seal(s['base'])))
    assert actual==dict(question=s['question'],materials=s['materials'],review_version=s['version'],
                        lead_request_binding=seal(s['base']),authorization_binding=expected)
    with s['workspace'].connection(readonly=True) as db:
        assert list(db.iterdump())==before
    assert not s['calls'] and not s['path'].exists()


def test_version_change_cannot_make_a_legacy_lead_ticket_empty(lead_start,monkeypatch):
    s=lead_start
    ticket,_=s['legacy']()
    original=rounds.context
    def newer(root,project):
        question,materials,_,_=original(root,project)
        version='b'*64
        return question,materials,version,s['path'].with_name('team-review-'+version+'.sqlite')
    monkeypatch.setattr(rounds,'context',newer)
    with pytest.raises(transport.LegacyLeadIntakePending) as stopped:
        transport.lead_start_context(s['root'],s['project'],'b'*64,s['chain'])
    assert ticket in stopped.value.tickets and s['calls']==['legacy_lead']


def test_intaken_legacy_lead_is_not_automatically_adopted_or_reasked(lead_start):
    s=lead_start
    ticket,raw=s['legacy']()
    from app.research_lab import specialist_rounds
    with closing(sqlite3.connect(s['path'])) as db,db:
        specialist_rounds.initialize(db)
        dispatch._append(db,s['version'],[],dict(op='start',question=s['question'],
            material_hash=seal(dict(s['materials'],_question=s['question'])),first_reply=raw))
    with pytest.raises(transport.LegacyLeadIntakePending) as stopped:
        transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])
    assert ticket in stopped.value.tickets and s['calls']==['legacy_lead']


@pytest.mark.parametrize('fault',['version','chain','stopped'])
def test_lead_start_rejects_stale_or_withdrawn_permission(lead_start,fault):
    s=lead_start
    version,chain=s['version'],s['chain']
    if fault=='version':version='f'*64
    elif fault=='chain':chain='f'*64
    else:ResearchChain(s['workspace']).stop(chain,'user_stop','Isolated fixture permission withdrawal.')
    with pytest.raises(ValueError):
        transport.lead_start_context(s['root'],s['project'],version,chain)
    assert not s['calls'] and not s['path'].exists()
