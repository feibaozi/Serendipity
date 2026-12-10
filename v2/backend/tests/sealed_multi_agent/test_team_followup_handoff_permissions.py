"""Lossless local-only receipts cannot authorize an official model frame or broader consent."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_role_transport as transport, research_team_inbox as inbox
from app.api import research_team_round as rounds, research_team_followup as follow
from app.research_lab import chain_budget, model_channel, specialist_rounds
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab import team_followup_handoff as handoff
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import ResearchWorkspace, canonical, seal
from local_followup_fixture import unpack


@pytest.fixture
def local_source(tmp_path,monkeypatch):
    root=tmp_path/'workspace'
    manifest=unpack(root)
    monkeypatch.setattr(getpass,'getuser',lambda:manifest['source_operator'])
    def forbidden(*args,**kwargs):raise AssertionError('Local handoff must neither execute a callback nor authorize/send a model')
    monkeypatch.setattr(ModelAccess,'authorize',forbidden)
    monkeypatch.setattr(model_channel,'send_once',forbidden)
    monkeypatch.setattr(follow,'advance',forbidden)
    path=root/('team-review-'+manifest['version']+'.sqlite')
    wake,=inbox._read(root,'project=?',(manifest['project'],))
    binding=json.loads(wake['binding'])
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        raw=summary._saved(db,manifest['version'],receipt=manifest['summary'])
        saved=dict(receipt=raw['binding'],evidence=raw['event']['evidence'],summary=raw['event']['summary'])
        work,=follow._work(db,saved,manifest['project'],manifest['version'],binding['scope']['expected_decision'])
    assert work['state']=='returned' and work['lead']['state']=='returned'
    return SimpleNamespace(root=root,manifest=manifest,project=manifest['project'],version=manifest['version'],
        path=path,wake=wake,binding=binding,work=work)


def dumps(s):
    result={}
    for path in sorted(s.root.glob('*.sqlite')):
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            result[path.name]=list(db.iterdump())
    return result


def official_frames(s):
    question,materials,version,_=rounds.context(s.root,s.project)
    with closing(sqlite3.connect(s.path.as_uri()+'?mode=ro',uri=True)) as db:
        facts=summary.facts(db,s.version)
        records=owner.records(db,s.version)
        state=dispatch.status(db,s.version)
    with closing(sqlite3.connect((s.root/'metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        original=[json.loads(row[0]) for row in db.execute('SELECT input_document FROM model_receipts ORDER BY rowid')]
    return dict(context=(question,materials,version),lead=rounds.lead_request(question,materials,version),
        summary=rounds.summary_request(facts['evidence']),owner_packets=[step['packet'] for record in records for step in record['steps']],
        original_model_frames=original,round_head=state['head'])


def test_local_handoff_reconcile_and_read_do_not_export_raw_or_receipt_metadata(local_source):
    s=local_source
    before=official_frames(s)
    assert len(before['original_model_frames'])==3
    assert handoff.reconcile(s.root)
    rows=handoff.view(s.root,s.project,s.version)
    row,=rows
    assert row['source_kind']=='local_followup' and row['effective_summary'] is False
    assert row['permission']==dict(local_only=True,external_allowed=False,authorized_to_execute=False)
    assert row['specialist']['receipt']==s.work['receipt']
    assert row['lead']['receipt']==s.work['lead']['receipt']
    actual=handoff.require_handoff(s.root,s.project,s.version,row['binding'])
    assert set(actual)=={'row','source'} and actual['row']['binding']==row['binding']
    stored=dumps(s)
    assert handoff.view(s.root,s.project,s.version)==rows
    assert handoff.require_handoff(s.root,s.project,s.version,row['binding'])==actual
    assert dumps(s)==stored
    assert not handoff.reconcile(s.root) and dumps(s)==stored
    assert official_frames(s)==before
    wire=canonical(before)
    for private in (s.wake['wake'],s.binding['resume'],s.work['receipt'],s.work['lead']['receipt'],
                    s.work['packet']['value'],s.work['reply']['reason'],s.work['lead']['reply']['reason']):
        assert private not in wire
    print('LOCAL_HANDOFF_NO_EXPORT',dict(binding=row['binding'],wake=s.wake['wake'],official_tickets_preserved=3,
        new_model_calls=0,new_callbacks=0,permission=row['permission']))


def test_chain_withdrawal_and_stale_current_views_do_not_hide_historical_sources(local_source,monkeypatch):
    s=local_source
    handoff.reconcile(s.root)
    old,=handoff.view(s.root,s.project,s.version)
    chain=chain_budget.project_status(s.root,s.project)['chain']
    chain_budget.ResearchChain(ResearchWorkspace(s.root)).stop(chain['chain_id'],'user_stop','Isolated local history permission probe.')
    monkeypatch.setattr(inbox,'status',lambda *args,**kwargs:[])
    monkeypatch.setattr(summary,'status',lambda *args,**kwargs:dict(state='stale'))
    original_context=rounds.context
    def later(root,project):
        question,materials,_,_=original_context(root,project)
        version='e'*64
        return question,materials,version,s.root/('team-review-'+version+'.sqlite')
    monkeypatch.setattr(rounds,'context',later)
    before=dumps(s)
    history,=handoff.view(s.root,s.project,s.version)
    assert history['binding']==old['binding'] and history['source_current'] is False
    assert history['specialist']==old['specialist'] and history['lead']==old['lead']
    assert history['permission']==old['permission'] and history['effective_summary'] is False
    assert handoff.require_handoff(s.root,s.project,s.version,old['binding'])['row']['binding']==old['binding']
    assert dumps(s)==before


@pytest.mark.parametrize('fault',['project','version','receipt','operator'])
def test_cross_source_or_wrong_owner_cannot_read_a_handoff_as_authority(local_source,monkeypatch,fault):
    s=local_source
    handoff.reconcile(s.root)
    row,=handoff.view(s.root,s.project,s.version)
    project,version,binding=s.project,s.version,row['binding']
    if fault=='project':project='f'*32
    elif fault=='version':version='f'*64
    elif fault=='receipt':binding='f'*64
    else:monkeypatch.setattr(getpass,'getuser',lambda:'another-local-owner')
    before=dumps(s)
    with pytest.raises((ValueError,FileNotFoundError,PermissionError)):
        handoff.require_handoff(s.root,project,version,binding)
    assert dumps(s)==before


@pytest.mark.parametrize('field',['task_id','summary_receipt','specialist_receipt','value_hash','local_successor_rounds','allow_local_challenge','external_allowed'])
def test_resealed_capture_cannot_replace_original_source_or_expand_frozen_consent(local_source,field):
    s=local_source
    handoff.reconcile(s.root)
    dto,=handoff.view(s.root,s.project,s.version)
    actual=handoff.require_handoff(s.root,s.project,s.version,dto['binding'])
    body={key:deepcopy(value) for key,value in actual['row'].items() if key!='binding'}
    if field=='specialist_receipt':body['event']['specialist']['receipt']='f'*64
    elif field=='local_successor_rounds':
        assert body['event']['consent'][field]==0
        body['event']['consent'][field]=1
    elif field in ('allow_local_challenge','external_allowed'):
        assert body['event']['consent'][field] is False
        body['event']['consent'][field]=True
    else:body['event'][field]='f'*64
    forged=seal(body)
    with closing(sqlite3.connect(s.path)) as db,db:
        db.execute('UPDATE specialist_rounds SET binding=?,body=? WHERE binding=?',(forged,canonical(body),dto['binding']))
    before=dumps(s)
    with pytest.raises(ValueError):handoff.require_handoff(s.root,s.project,s.version,forged)
    visible,=handoff.view(s.root,s.project,s.version)
    assert visible['state']=='unverified' and visible['reason']=='source_unverified'
    assert visible['permission']==dict(local_only=True,external_allowed=False,authorized_to_execute=False)
    assert 'specialist' not in visible and 'lead' not in visible
    assert dumps(s)==before


@pytest.mark.parametrize('stage',['specialist','lead'])
def test_wake_returned_flag_cannot_invent_an_unfinished_local_receipt(local_source,stage):
    s=local_source
    assert s.wake['state']=='returned'
    receipt=s.work['receipt'] if stage=='specialist' else s.work['lead']['receipt']
    with closing(sqlite3.connect(s.path)) as db,db:
        db.execute('DELETE FROM specialist_rounds WHERE binding=?',(receipt,))
    before=dumps(s)
    changed=handoff.reconcile(s.root)
    rows=handoff.view(s.root,s.project,s.version)
    if stage=='specialist':
        assert changed is False and rows==[] and dumps(s)==before
    else:
        assert changed is True
        row,=rows
        assert row['specialist']['receipt']==s.work['receipt'] and row['lead'] is None
        assert row['permission']==dict(local_only=True,external_allowed=False,authorized_to_execute=False)
        assert 'needs_permission' not in canonical(row)


def test_missing_original_receipt_remains_a_diagnostic_historical_handoff(local_source):
    s=local_source
    handoff.reconcile(s.root)
    original,=handoff.view(s.root,s.project,s.version)
    with closing(sqlite3.connect(s.path)) as db,db:
        db.execute('DELETE FROM specialist_rounds WHERE binding=?',(s.work['receipt'],))
    before=dumps(s)
    with pytest.raises(ValueError):handoff.require_handoff(s.root,s.project,s.version,original['binding'])
    visible,=handoff.view(s.root,s.project,s.version)
    assert visible['binding']==original['binding'] and visible['state']=='unverified'
    assert visible['reason']=='source_unverified' and visible['source_current'] is False
    assert visible['permission']==original['permission'] and visible['effective_summary'] is False
    assert dumps(s)==before
