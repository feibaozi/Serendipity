"""Actual frozen local receipts become public pointers, never official work."""
from contextlib import closing
import getpass
import importlib
import sqlite3
import hashlib
import json

import pytest

from app.api import research_team_followup as follow,research_team_inbox as inbox
from app.research_lab import team_dispatch_summary as summary
from local_followup_fixture import unpack


def source(tmp_path,monkeypatch):
    monkeypatch.setattr(getpass,'getuser',lambda:'fixture-owner')
    root=tmp_path/'workspace'
    manifest=unpack(root)
    row,=inbox._read(root,'owner=?',('fixture-owner',))
    import json
    binding=json.loads(row['binding'])
    scope=binding['scope']
    path=root/('team-review-'+manifest['version']+'.sqlite')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        saved=summary._saved(db,manifest['version'],receipt=manifest['summary'])
        saved=dict(receipt=saved['binding'],**saved['event'])
        work,=follow._work(db,saved,manifest['project'],manifest['version'],scope['expected_decision'])
        assert work['state']=='returned' and work['lead']['state']=='returned'
        assert work['reply']['ref']=='dataset' and work['lead']['reply']['specialist_receipt']==work['receipt']
    return root,manifest,row,work


def test_actual_local_specialist_and_lead_receipts_are_reconciled_without_research_writes(tmp_path,monkeypatch):
    root,manifest,wake,work=source(tmp_path,monkeypatch)
    module=importlib.import_module('app.research_lab.team_followup_handoff')
    assert module.view(root,manifest['project'],manifest['version'])==[]
    assert module.reconcile(root) is True
    row,=module.view(root,manifest['project'],manifest['version'])
    assert row['source_kind']=='local_followup' and row['effective_summary'] is False
    assert row['specialist']['receipt']==work['receipt'] and row['lead']['receipt']==work['lead']['receipt']
    assert row['permission']==dict(local_only=True,external_allowed=False,authorized_to_execute=False)
    assert module.require_handoff(root,manifest['project'],manifest['version'],row['binding'])['row']['binding']==row['binding']
    assert module.reconcile(root) is False


def test_historical_capture_ignores_current_callback_capacity_and_registration(tmp_path,monkeypatch):
    root,m,_,work=source(tmp_path,monkeypatch)
    from app.research_lab import team_followup_handoff as h
    assert h.reconcile(root)
    row,=h.view(root,m['project'],m['version'])
    def forbidden(*args,**kwargs):
        raise AssertionError('historical source must not depend on a current callback or capacity gate')
    from app.api import research_team_actions as actions
    monkeypatch.setattr(actions,'_current',forbidden)
    monkeypatch.setattr(inbox,'status',forbidden)
    monkeypatch.setattr(summary,'status',lambda *args,**kwargs:dict(state='stale'))
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.sqlite')}
    with closing(sqlite3.connect(h._path(root,m['version']).as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        total=db.total_changes
        visible,=h.project_view(db,root,m['project'],m['version'])
        assert db.total_changes==total
    assert visible['state']=='verified' and visible['source_current'] is False
    assert visible['specialist']['receipt']==work['receipt'] and visible['lead']['receipt']==work['lead']['receipt']
    assert h.require_handoff(root,m['project'],m['version'],row['binding'])['row']['binding']==row['binding']
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.sqlite')}


def test_missing_original_receipt_keeps_safe_public_identity_and_require_rejects(tmp_path,monkeypatch):
    root,m,_,work=source(tmp_path,monkeypatch)
    from app.research_lab import team_followup_handoff as h
    assert h.reconcile(root)
    original,=h.view(root,m['project'],m['version'])
    with closing(sqlite3.connect(h._path(root,m['version']))) as db,db:
        db.execute('DELETE FROM specialist_rounds WHERE binding=?',(work['receipt'],))
    result,=h.view(root,m['project'],m['version'])
    assert result==dict(state='unverified',binding=original['binding'],handoff_id=original['handoff_id'],
        project_id=m['project'],review_version=m['version'],source_kind='local_followup',
        permission=dict(local_only=True,external_allowed=False,authorized_to_execute=False),
        effective_summary=False,source_current=False,reason='source_unverified')
    assert work['reply']['reason'] not in json.dumps(result)
    with pytest.raises(ValueError):
        h.require_handoff(root,m['project'],m['version'],original['binding'])


def test_closed_guard_prevents_capture_but_preserves_existing_history(tmp_path,monkeypatch):
    root,m,_,work=source(tmp_path,monkeypatch)
    from app.research_lab import team_followup_handoff as h
    # Fixed closure guard observation only: no user project is actually closed.
    owned=h._owned
    monkeypatch.setattr(h,'_owned',lambda root,p: (owned(root,p),True)[1])
    assert h.reconcile(root) is False
    assert h.view(root,m['project'],m['version'])==[]
    monkeypatch.setattr(h,'_owned',owned)
    assert h.reconcile(root)
    row,=h.view(root,m['project'],m['version'])
    monkeypatch.setattr(h,'_owned',lambda root,p: (owned(root,p),True)[1])
    assert h.reconcile(root) is False
    historical,=h.view(root,m['project'],m['version'])
    assert historical['state']=='verified' and historical['source_current'] is False
    assert h.require_handoff(root,m['project'],m['version'],row['binding'])['source']['lead']['receipt']==work['lead']['receipt']


def test_partial_capture_appends_original_local_lead_history_and_keeps_old_capture(tmp_path,monkeypatch):
    root,m,wake,work=source(tmp_path,monkeypatch)
    from app.research_lab import team_followup_handoff as h,specialist_rounds
    from app.research_lab.planning import seal
    # Fixed original-receipt replay only, not new callback/research evidence.
    # Retain the genuine specialist prefix, then restore byte-exact original lead rows.
    with closing(sqlite3.connect(h._path(root,m['version']))) as db,db:
        original=db.execute('SELECT subject,seq,binding,body FROM specialist_rounds WHERE subject=? AND seq>1 ORDER BY seq',
            (seal(['team_followup',work['lead']['ticket']]),)).fetchall()
        db.execute('DELETE FROM specialist_rounds WHERE subject=? AND seq>1',
            (seal(['team_followup',work['lead']['ticket']]),))
    assert h.reconcile(root)
    first,=h.view(root,m['project'],m['version'])
    assert first['lead'] is None and first['specialist']['receipt']==work['receipt']
    with closing(sqlite3.connect(h._path(root,m['version']))) as db,db:
        db.executemany('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES(?,?,?,?)',original)
    assert h.reconcile(root)
    latest,=h.view(root,m['project'],m['version'])
    assert latest['handoff_id']==first['handoff_id'] and latest['binding']!=first['binding']
    assert latest['lead']['receipt']==work['lead']['receipt']
    assert h.require_handoff(root,m['project'],m['version'],first['binding'])['source']['lead'] is None
    assert h.reconcile(root) is False


def test_real_successor_proposal_without_execution_consent_does_not_hide_parent(tmp_path,monkeypatch):
    root,m,_,work=source(tmp_path,monkeypatch)
    from app.research_lab import team_followup_handoff as h
    from app.api import research_team_successor as successor
    from copy import deepcopy
    # Exercise register's actual proposed/held records with original bound quote
    # facts. No child is claimed or executed; this is a local domain test.
    lead=deepcopy(work['lead'])
    branch=lead['packet']['branches'][work['packet']['branch']]
    target=dict(basis='testable_alternative',prior_work=branch['work_id'],
        prior_quote=next(successor._texts(branch['reply'])),supplement_quote=branch['followup']['value'][:80],
        check='Check this concrete supplement against the existing limitation.',
        if_confirmed='Revise the local design assessment.',if_refuted='Retain the existing limitation.')
    lead['reply']=dict(lead['reply'],next_step='targeted_review',target=target)
    with closing(sqlite3.connect(h._path(root,m['version']))) as db,db:
        registered=successor.register(db,lead,lead['receipt'],target)
        assert registered['state'] in ('proposed','held')
        local=deepcopy(work)
        local['lead']=lead
        assert h._successor(db,local,dict(branch=work['packet']['branch']),
            dict(local_successor_rounds=0,allow_local_challenge=False)) is None
