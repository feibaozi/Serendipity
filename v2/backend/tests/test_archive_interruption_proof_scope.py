"""Both archive discovery views share one proof, before any writer or send."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_worker as worker, research_role_transport as transport
from app.api.research_team_round import _record_round_owner
from app.research_lab import team_research_rounds as rounds, team_work_assignment as assignment
from app.research_lab import specialist_rounds
from test_round_attached_assignments import assigned
from test_metadata_proof_exit import registered, metadata, initial_owner, lead_start, env, mutate

ARCHIVES=('_archive_interrupted_owner_receipts','_archive_interrupted_role_receipts')


@pytest.mark.parametrize('entry',ARCHIVES)
def test_uninterrupted_attached_publication_skips_archive_snapshot_and_round_replay(tmp_path,monkeypatch,entry):
    path=tmp_path/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        current,publication=assigned(db)
        rounds.attach_assignment(db,'v','fixture',current['round_id'],publication)
    sends=[]
    def forbidden(*args,**kwargs):
        raise AssertionError('uninterrupted archive discovery rebuilt historical proof')
    def no_send(*args,**kwargs):
        sends.append(1)
        raise AssertionError('archive discovery cannot send')
    monkeypatch.setattr(assignment,'_require_application',forbidden)
    monkeypatch.setattr(rounds,'rounds',forbidden)
    monkeypatch.setattr(specialist_rounds,'read_snapshot',forbidden)
    monkeypatch.setattr(transport.model_channel,'send_once',no_send)
    assert getattr(worker,entry)(tmp_path,dict(review_version='v',project_id='fixture',chain_id='unused')) is False
    assert sends==[]


@pytest.mark.parametrize('entry',ARCHIVES)
def test_archive_exit_rechecks_registered_metadata_and_never_turns_failure_into_false(registered,monkeypatch,entry):
    s,root,_,_,counts,require=registered
    with closing(sqlite3.connect(s['path'])) as db,db:
        _record_round_owner(db,s['version'],s['project'],s['packet'])
    original=rounds.rounds
    sends=[]
    def changed(db,*args,**kwargs):
        require(db);require(db)
        actual=original(db,*args,**kwargs)
        mutate(root,'dictionary')
        return actual
    def no_send(*args,**kwargs):
        sends.append(1)
        raise AssertionError('no sends in archive discovery')
    monkeypatch.setattr(rounds,'rounds',changed)
    # Force only the discovery gate to exercise the unchanged proof-scope exit.
    # This fixed boundary probe is not evidence of a real interrupted round.
    monkeypatch.setattr(rounds,'latest_interruption',lambda *args,**kwargs:dict(reason='fixed-proof-boundary'))
    monkeypatch.setattr(transport.model_channel,'send_once',no_send)
    with pytest.raises(ValueError,match='metadata result changed'):
        getattr(worker,entry)(s['root'],dict(review_version=s['version'],project_id=s['project'],chain_id=s['chain']))
    assert counts==[1] and sends==[]


def test_owner_before_first_publication_preserves_initial_intent_archive_path(initial_owner,monkeypatch):
    s=initial_owner
    class ReachedOriginalArchive(Exception):
        pass
    def reached(*args,**kwargs):
        raise ReachedOriginalArchive()
    monkeypatch.setattr(specialist_rounds,'read_snapshot',reached)
    with pytest.raises(ReachedOriginalArchive):
        worker._archive_interrupted_owner_receipts(s['root'],dict(
            review_version=s['version'],project_id=s['project'],chain_id=s['chain']))


@pytest.mark.parametrize('entry',ARCHIVES)
def test_real_stop_without_a_completed_original_never_invents_a_receipt(env,monkeypatch,entry):
    from app.research_lab import team_dispatch as dispatch
    from test_round_interruption import published, stop, interrupt
    path=env.ws.root/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        project,chain,current=published(env,db)
        task_id=current['task_ids'][0]
        dispatch.dispatch(db,'v',task_id)
        stop(env,chain)
        interrupted=interrupt(env,db,project)
        assert interrupted['interruption']['reason']=='user_stop'
        before=dispatch._history(db,'v')
    def forbidden(*args,**kwargs):
        raise AssertionError('interruption archival cannot create a model send')
    monkeypatch.setattr(transport.model_channel,'send_once',forbidden)
    assert getattr(worker,entry)(env.ws.root,dict(review_version='v',project_id=project,chain_id=chain)) is False
    with closing(sqlite3.connect(path)) as db:
        assert dispatch._history(db,'v')==before
        observed=rounds.rounds(db,'v',project)[current['round_id']]
        assert not observed['late_replies'] and not observed['late_owner_replies']
        assert observed['unreceived_task_ids']==current['task_ids']
