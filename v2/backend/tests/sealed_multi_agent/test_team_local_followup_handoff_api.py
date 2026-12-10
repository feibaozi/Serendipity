"""Only the new bridge runs; the original three model/two local returns are frozen."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import importlib
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport
from app.api import research_team_followup as follow, research_team_inbox as inbox
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab import team_workspace as workspace
from local_followup_fixture import unpack
from test_research_lab_dialogue_u2 import ROUTE


def _dump(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        return tuple(db.iterdump())


def test_retained_local_returns_enter_public_records_without_reexecuting_their_sources(tmp_path, monkeypatch):
    root = (tmp_path/'workspace').resolve()
    manifest = unpack(root)
    project, version = manifest['project'], manifest['version']
    with closing(sqlite3.connect(root.joinpath('metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        stored_owner, = db.execute('SELECT owner FROM flow_sessions WHERE project_id=?',(project,)).fetchone()
        assert stored_owner == manifest['source_operator'] == 'fixture-owner'
    # Restore precisely the archived test principal, without changing any stored
    # owner, TTL, grant, consent or model receipt.
    monkeypatch.setattr(getpass,'getuser',lambda:stored_owner)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    forbidden_calls = []
    def no_model(*args, **kwargs):
        forbidden_calls.append('model')
        raise AssertionError('Public handoff reconciliation cannot send a model request')
    def no_local(*args, **kwargs):
        forbidden_calls.append('local_callback')
        raise AssertionError('Already returned local work cannot call its reviewer again')
    monkeypatch.setattr(transport.model_channel,'send_once',no_model)
    module = importlib.import_module('app.research_lab.team_followup_handoff')
    path = root/('team-review-'+version+'.sqlite')
    wake, = inbox._read(root,'owner=?',(stored_owner,))
    wake_binding = json.loads(wake['binding'])
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        original_saved = summary._saved(db,version,receipt=manifest['summary'])
        saved_view = dict(receipt=original_saved['binding'],**original_saved['event'])
        local_work, = follow._work(db,saved_view,project,version,wake_binding['scope']['expected_decision'])
        assert local_work['state'] == local_work['lead']['state'] == 'returned'
        assert local_work['lead']['reply']['specialist_receipt'] == local_work['receipt']
        original_rows = {row['binding']:deepcopy(row) for row in dispatch.specialist_rounds.history(db,dispatch._subject(version))}
    protected = {name:_dump(root/name) for name in ('metadata.sqlite','team-inbox.sqlite','team-jobs.sqlite')}

    def main_state():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            state = dispatch.status(db,version)
            result = dict(dispatch=state,saved=summary._saved(db,version),owners=owner.records(db,version),
                facts=summary.facts(db,version),notebook=workspace.view(db,state['notebook']))
            assert db.total_changes == 0
            return result

    baseline = main_state()
    assert baseline['saved']['binding'] == manifest['summary']
    assert module.view(root,project,version) == []
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda:None
    app.state.local_team_reviewer = no_local
    url = f'/api/v2/research-lab/projects/{project}/team-review'

    async def get():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            response = await client.get(url)
            assert response.status_code == 200,response.text
            return response.json()

    async def reconcile_by_lifespan():
        async with app.router.lifespan_context(app):
            deadline = monotonic()+20
            while monotonic() < deadline:
                public = await get()
                if public['local_handoffs']:
                    break
                await asyncio.sleep(.1)
            handoff, = public['local_handoffs']
            assert handoff['source_kind'] == 'local_followup' and handoff['effective_summary'] is False
            assert handoff['permission'] == dict(local_only=True,external_allowed=False,authorized_to_execute=False)
            assert handoff['project_id'] == project and handoff['review_version'] == version
            assert handoff['summary_receipt'] == manifest['summary'] and handoff['wake'] == wake['wake']
            assert handoff['specialist']['receipt'] == local_work['receipt']
            assert handoff['lead']['receipt'] == local_work['lead']['receipt']
            assert handoff['source_current'] is True
            return handoff

    actual = asyncio.run(reconcile_by_lifespan())
    assert forbidden_calls == []
    assert main_state() == baseline
    for name, before in protected.items():
        assert _dump(root/name) == before
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        assert {row['binding']:row for row in dispatch.specialist_rounds.history(db,dispatch._subject(version))} == original_rows
    history = module.require_handoff(root,project,version,actual['binding'])
    assert history['row']['binding'] == actual['binding']
    assert module.view(root,project,version) == [actual]

    # Separate from maintenance, so any write here belongs to GET itself.
    all_before = {name:_dump(root/name) for name in (*protected,path.name)}
    async def repeat_get():
        for _ in range(3):
            public = await get()
            assert public['local_handoffs'] == [actual]
            assert public['summary_receipt'] == manifest['summary']
    asyncio.run(repeat_get())
    assert module.reconcile(root) is False
    for name, before in all_before.items():
        assert _dump(root/name) == before
    assert forbidden_calls == []
    print('LOCAL_HANDOFF_REUSED_SOURCE '+json.dumps(dict(project=project,version=version,
        archive_sha256=manifest['archive_sha256'],handoff=actual['binding'],summary=manifest['summary'],
        original_model_tickets=3,original_local_returns=2,new_model_calls=0,new_local_callbacks=0,
        main_facts_unchanged=True,get_is_readonly=True),ensure_ascii=False))
