"""One interruption check owns one immutable, current-permission proof call."""
from collections import Counter
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_worker as worker, research_team_tools as tools, research_role_transport as transport
from app.research_lab import specialist_rounds, team_research_rounds as rounds, team_owner_work as owner
from app.research_lab.planning import DatasetCapability
from test_round_attached_assignments import assigned
from test_metadata_proof_exit import registered, metadata, initial_owner, lead_start, env, mutate
from test_team_role_receipt_boundaries import prepare_data


def test_attached_round_reuses_actual_owner_history_within_one_interruption_check(tmp_path,monkeypatch):
    path=tmp_path/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        current,publication=assigned(db)
        rounds.attach_assignment(db,'v','fixture',current['round_id'],publication)
    calls=Counter()
    replay=owner._replay
    def counted(db,version,identity):
        calls[identity]+=1
        return replay(db,version,identity)
    monkeypatch.setattr(owner,'_replay',counted)
    assert worker._interrupted_round(tmp_path,dict(review_version='v',project_id='fixture')) is None
    assert calls and max(calls.values())==1,dict(calls)


def test_interruption_check_batches_actual_registered_metadata_until_exit(registered,monkeypatch):
    s,_,_,_,counts,require=registered
    source_checks=[]
    validate=tools.validate_source
    def checked(*args,**kwargs):
        source_checks.append(1)
        return validate(*args,**kwargs)
    monkeypatch.setattr(tools,'validate_source',checked)
    # A fixed repeated proof body isolates this public read boundary. The
    # registered source, source validation and metadata builder are real.
    def repeated(db,*args,**kwargs):
        before=len(counts)
        require(db);require(db)
        assert len(counts)==before
        return {'fixed':dict(interruption=None)}
    monkeypatch.setattr(rounds,'rounds',repeated)
    assert worker._interrupted_round(s['root'],dict(review_version=s['version'],project_id=s['project'])) is None
    assert counts==[1] and len(source_checks)==2
    assert worker._interrupted_round(s['root'],dict(review_version=s['version'],project_id=s['project'])) is None
    assert counts==[1,1] and len(source_checks)==4


def test_metadata_change_at_scope_exit_is_not_treated_as_no_interruption(registered,monkeypatch):
    s,root,_,_,_,require=registered
    def changed(db,*args,**kwargs):
        require(db)
        mutate(root,'dictionary')
        return {'fixed':dict(interruption=None)}
    monkeypatch.setattr(rounds,'rounds',changed)
    with pytest.raises(ValueError,match='metadata result changed'):
        worker._interrupted_round(s['root'],dict(review_version=s['version'],project_id=s['project']))


def test_catalogue_research_revocation_is_rechecked_inside_the_same_call(initial_owner,env,monkeypatch):
    s=initial_owner
    task,packet=prepare_data(s)
    source=env.f._source(env.d['dataset_id']).model_dump()
    raw=dict(tool_request=dict(op='catalogue_inspect',dataset_id=source['dataset_id']))
    s['outputs'].append(raw)
    assert s['provider'].role('data',packet)==raw
    result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
    assert result['status']=='available'
    with specialist_rounds.read_snapshot(s['path']) as db:
        values={key:item['value'] for key,item in tools.consumed_sources(db,s['version'],task['task_id'],packet['binding']).items()}
    def revoked(db,*args,**kwargs):
        transport._require_tool_scope(db,s['root'],s['project'],s['version'],s['chain'],values)
        env.f.register_dataset(DatasetCapability.model_validate(dict(source,research_allowed=False)))
        transport._require_tool_scope(db,s['root'],s['project'],s['version'],s['chain'],values)
        return {'fixed':dict(interruption=None)}
    monkeypatch.setattr(rounds,'rounds',revoked)
    with pytest.raises((ValueError,PermissionError),match='permission|research|source'):
        worker._interrupted_round(s['root'],dict(review_version=s['version'],project_id=s['project']))


def test_real_user_stop_remains_visible_on_a_fresh_check_without_journal_writes(env):
    from test_round_interruption import published,stop,interrupt
    path=env.ws.root/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        project,chain,current=published(env,db)
    row=dict(review_version='v',project_id=project)
    assert worker._interrupted_round(env.ws.root,row) is None
    stop(env,chain)
    with closing(sqlite3.connect(path)) as db,db:
        expected=interrupt(env,db,project)['interruption']
    with closing(sqlite3.connect(path)) as db:
        before=db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY subject,seq').fetchall()
    assert worker._interrupted_round(env.ws.root,row)==expected
    assert expected['reason']=='user_stop'
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT subject,seq,binding,body FROM specialist_rounds ORDER BY subject,seq').fetchall()==before
