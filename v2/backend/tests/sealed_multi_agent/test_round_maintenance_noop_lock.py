"""A no-op maintenance proof must not monopolize the live review writer."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from types import SimpleNamespace
import sqlite3
import pytest

from app.api import research_team_worker as worker
from app.research_lab import team_research_rounds as rounds, team_round_interruptions as interruptions
from test_research_lab_dialogue_u2 import env
from test_round_interruption import published


@pytest.mark.parametrize('entry',['reconcile','owner_archive','role_archive'])
def test_no_interruption_proof_leaves_live_journal_writer_available(env, monkeypatch, entry):
    path=env.ws.root/'team-review-v.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        project,chain,_=published(env,db)
    monkeypatch.setattr(worker,'jobs',lambda root,p:[SimpleNamespace(review_version='v')])
    if entry=='reconcile':
        # Exercise the conservative full-proof branch when metadata cannot
        # establish a no-op; the ordinary proven no-op has its own tests.
        monkeypatch.setattr(interruptions,'_uninterrupted_confirmations',lambda metadata,project:None)
    entered,release=Event(),Event()
    point='_publication' if entry=='reconcile' else 'rounds'
    original=getattr(rounds,point)
    def proof(db,*args):
        entered.set()
        assert release.wait(10),'test release not received'
        return original(db,*args)
    monkeypatch.setattr(rounds,point,proof)
    error=None
    with ThreadPoolExecutor(max_workers=1) as pool:
        row=dict(project_id=project,review_version='v',chain_id=chain)
        action=(lambda:interruptions.reconcile(env.ws.root,project)) if entry=='reconcile' else (
            lambda:getattr(worker,'_archive_interrupted_'+('owner' if entry=='owner_archive' else 'role')+'_receipts')(env.ws.root,row))
        future=pool.submit(action)
        try:
            assert entered.wait(10),'did not reach actual publication proof'
            with closing(sqlite3.connect(path,timeout=.05)) as competing:
                try:
                    competing.execute('BEGIN IMMEDIATE')
                    competing.execute('CREATE TABLE concurrent_writer_probe(value INTEGER)')
                    competing.execute('INSERT INTO concurrent_writer_probe VALUES (1)')
                    competing.commit()
                except sqlite3.OperationalError as exc:error=exc
        finally:
            release.set()
        assert future.result(timeout=10) is False
    assert error is None, f'no-op interruption proof held live writer: {error}'
