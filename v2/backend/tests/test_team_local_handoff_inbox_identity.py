"""Returned inbox source exposes its public identity before maintenance captures it."""
from contextlib import closing
import getpass
import json
import sqlite3

from app.api import research_team_inbox as inbox,research_team_followup as follow
from app.research_lab import team_followup_handoff as handoff
from app.research_lab import model_channel
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import seal
from local_followup_fixture import unpack


def _dump(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        return tuple(db.iterdump())


def test_returned_inbox_identity_precedes_capture_and_matches_public_handoff(tmp_path,monkeypatch):
    root=(tmp_path/'workspace').resolve()
    manifest=unpack(root)
    project,version=manifest['project'],manifest['version']
    with closing(sqlite3.connect(root.joinpath('metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        owner,=db.execute('SELECT owner FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        assert owner==manifest['source_operator']=='fixture-owner'
    monkeypatch.setattr(getpass,'getuser',lambda:owner)
    calls=[]
    def forbidden(*args,**kwargs):
        calls.append('unexpected execution')
        raise AssertionError('Identity projection cannot invoke a model or local reviewer')
    monkeypatch.setattr(ModelAccess,'invoke',forbidden)
    monkeypatch.setattr(model_channel,'send_once',forbidden)
    monkeypatch.setattr(follow,'advance',forbidden)
    row,=inbox._read(root,'owner=?',(owner,))
    assert row['state']=='returned'
    source=json.loads(row['binding'])
    assert source['scope']['expected_version']==version
    expected=seal(['team_local_followup_handoff',project,version,row['wake']])
    protected={name:_dump(root/name) for name in ('metadata.sqlite','team-inbox.sqlite','team-jobs.sqlite')}
    review=root/('team-review-'+version+'.sqlite')
    original_review=_dump(review)
    assert handoff.view(root,project,version)==[]

    before,=inbox.status(root,project,installed=False)
    assert before['state']=='returned' and before['local_lead']['state']=='returned'
    assert before['handoff_id']==expected
    assert handoff.handoff_id(project,version,row['wake'])==expected
    assert _dump(review)==original_review
    assert handoff.reconcile(root) is True
    public,=handoff.view(root,project,version)
    after,=inbox.status(root,project,installed=False)
    assert after==before
    assert public['handoff_id']==before['handoff_id']==expected
    assert public['specialist']['receipt']==before['receipt']
    assert public['lead']['receipt']==before['local_lead']['receipt']
    for name,value in protected.items():
        assert _dump(root/name)==value
    assert calls==[]
