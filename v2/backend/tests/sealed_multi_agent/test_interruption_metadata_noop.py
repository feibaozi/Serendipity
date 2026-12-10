"""Metadata can prove no interruption, without caching or losing damaged intent refs."""
from contextlib import closing
import json,sqlite3,time
from types import SimpleNamespace
import pytest
from app.api import research_team_worker as worker
from app.research_lab import team_round_interruptions as interruptions,team_research_rounds as rounds
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published,stop
from app.research_lab import dialogue,team_followup_handoff
from app.research_lab.chain_budget import ResearchChain,project_status,TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal


def setup(env,monkeypatch):
    path=env.ws.root/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:project,chain,current=published(env,db)
    monkeypatch.setattr(worker,'jobs',lambda root,p:[SimpleNamespace(review_version='v')])
    return path,project,chain,current


def test_unchanged_metadata_skips_publication_proof_on_every_scan(env,monkeypatch):
    _,project,_,_=setup(env,monkeypatch)
    def forbidden(*a,**kw):raise AssertionError('unchanged metadata must not re-prove publication')
    monkeypatch.setattr(rounds,'_publication',forbidden)
    assert interruptions.reconcile(env.ws.root,project) is False
    assert interruptions.reconcile(env.ws.root,project) is False


@pytest.mark.parametrize('action',['stop','epoch'])
def test_new_real_user_change_is_checked_after_previous_noop(env,monkeypatch,action):
    path,project,chain,current=setup(env,monkeypatch)
    assert interruptions.reconcile(env.ws.root,project) is False
    if action=='stop':stop(env,chain)
    else:env.f.answer(project,'Use another observation period.',expected_epoch=0,targets=['population'])
    assert interruptions.reconcile(env.ws.root,project) is True
    with sqlite3.connect(path) as db:
        actual=rounds.rounds(db,'v',project)[current['round_id']]
    assert actual['interruption']['reason']==('user_stop' if action=='stop' else 'user_intent_changed')


@pytest.mark.parametrize('damage',['deleted','invalid'])
def test_missing_or_invalid_confirmation_keeps_original_diagnostic(env,monkeypatch,damage):
    _,project,_,_=setup(env,monkeypatch)
    assert interruptions.reconcile(env.ws.root,project) is False
    with env.ws.connection() as db:
        session=json.loads(db.execute('SELECT document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()[0])
        if damage=='deleted':session['intent_confirmations']=[]
        else:session['intent_confirmations'][0]['binding']='0'*64
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?',(json.dumps(session),project))
    with pytest.raises(ValueError,match='actual intent confirmation'):
        interruptions.reconcile(env.ws.root,project)


def test_deleted_older_confirmation_cannot_hide_behind_a_valid_current_one(env,monkeypatch):
    _,project,_,_=setup(env,monkeypatch)
    env.f.answer(project,'Use another period.',expected_epoch=0,targets=['population'])
    with env.ws.connection() as db:
        session=json.loads(db.execute('SELECT document FROM flow_sessions WHERE project_id=?',(project,)).fetchone()[0])
        # Deliberately damaged fixture: the original bound confirmation was
        # removed and replaced by a structurally valid current-epoch record.
        # This is not a simulated user authorization or a normal write path.
        current=dict(session['intent_confirmations'][0],epoch=1)
        current['binding']=seal({key:value for key,value in current.items() if key!='binding'})
        session['intent_confirmations']=[current]
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?',(json.dumps(session),project))
    with dialogue.connection(env.ws.root) as db:
        db.execute('BEGIN')
        assert interruptions._uninterrupted_confirmations(db,project) is not None
    with pytest.raises(ValueError,match='actual intent confirmation'):
        interruptions.reconcile(env.ws.root,project)


def test_noop_reconcile_does_not_skip_other_maintenance_sources(env,monkeypatch):
    _,project,chain,_=setup(env,monkeypatch)
    row=dict(job_id=seal([project,'v',chain,1]),project_id=project,review_version='v',chain_id=chain,
        round_number=1,state='running',stage='begin',reason='',plan=None,decision=None)
    monkeypatch.setattr(worker,'_rows',lambda root,where,params=():[row])
    calls=[]
    actual=worker._archive_interrupted_owner_receipts
    def archive(root,job):calls.append('owner_archive');return actual(root,job)
    monkeypatch.setattr(worker,'_archive_interrupted_owner_receipts',archive)
    monkeypatch.setattr(worker,'_wake',lambda root:calls.append('independent_wake') or True)
    monkeypatch.setattr(team_followup_handoff,'reconcile',lambda root:calls.append('followup') or False)
    assert worker._maintain(env.ws.root) is True
    assert calls==['owner_archive','independent_wake','followup']


def test_metadata_noop_does_not_turn_an_expired_chain_into_permission(env,monkeypatch):
    create=ResearchChain.create
    def short(self,project,limits,**kwargs):
        return create(self,project,TEAM_OBSERVATION_LIMITS,**dict(kwargs,ttl_seconds=2,mode='live',team_authorization='a'*64,role_design=True))
    monkeypatch.setattr(ResearchChain,'create',short)
    _,project,chain,_=setup(env,monkeypatch)
    row=dict(job_id=seal([project,'v',chain,1]),project_id=project,review_version='v',chain_id=chain,
        round_number=1,state='running',stage='begin',reason='')
    assert interruptions.reconcile(env.ws.root,project) is False
    expiry=project_status(env.ws.root,project)['chain']['expires_at']
    time.sleep(max(0,expiry-time.time())+.05)
    assert interruptions.reconcile(env.ws.root,project) is False
    with pytest.raises(ValueError,match='changed job authorization'):worker._binding(env.ws.root,row)
