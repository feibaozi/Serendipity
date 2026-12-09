import json
import sqlite3
from pathlib import Path

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from team_primary_fixture import current_primary
from test_team_dispatch import inputs, DATA


def test_current_dispatch_and_materials_need_no_ancestor_proofs(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        ids=current_primary(db,'current',**inputs())['task_ids']
        packet=dispatch.dispatch(db,'current',ids['data'])
        def forbidden(*args,**kwargs):
            raise AssertionError('current dispatch read an ancestor chain')
        monkeypatch.setattr(dispatch,'_history',forbidden)
        monkeypatch.setattr(dispatch,'_state',forbidden)
        monkeypatch.setattr(workspace,'history',forbidden)
        sent=dispatch.current_dispatch(db,'current',ids['data'])
        assert sent['request']==packet
        transport._require_current_task_materials(db,Path('.'),'project','current','chain',sent)
        row=db.execute("SELECT binding,body FROM specialist_rounds WHERE json_extract(body,'$.event.op')='dispatch'").fetchone()
        body=json.loads(row[1])
        body['event']['request']['assignment']='modified'
        db.execute('UPDATE specialist_rounds SET body=? WHERE binding=?',(json.dumps(body),row[0]))
        with pytest.raises(ValueError,match='differs'):
            dispatch.current_dispatch(db,'current',ids['data'])


def test_checkpoint_supersedes_the_previous_dispatch():
    with sqlite3.connect(':memory:') as db:
        ids=current_primary(db,'current',**inputs())['task_ids']
        packet=dispatch.dispatch(db,'current',ids['data'])
        dispatch.checkpoint(db,'current',ids['data'],binding=packet['binding'],
            progress=dict(summary='Need another check.',evidence_refs=['catalog'],
                          unresolved='Coverage.',next_action='continue'))
        with pytest.raises(ValueError,match='active dispatched'):
            dispatch.current_dispatch(db,'current',ids['data'])


def test_dispatch_freezes_concise_input_and_receives_without_rerender(monkeypatch):
    from app.research_lab import specialist_skills
    from app.research_lab import team_rejection
    from app.api import research_team_tools
    with sqlite3.connect(':memory:') as db:
        ids=current_primary(db,'current',**inputs())['task_ids']
        packet=dispatch.dispatch(db,'current',ids['data'])
        visible=json.loads(packet['messages'][1]['content'])
        assignment=json.loads(visible['minimum_delivery'])
        while 'assignment' in assignment:
            assignment=json.loads(assignment['assignment'])
        for key in ('scope_application','input_scope_fingerprint','creator_application',
                    'progress_binding','wake_binding','task_note_version'):
            assert key not in assignment
        assert assignment['goal']=='Check data'
        def forbidden(*args,**kwargs):
            raise AssertionError('receiving frozen work rerendered the old wire')
        wire=research_team_tools.messages('data',packet)
        monkeypatch.setattr(team_rejection,'_current_role_context',forbidden)
        assert research_team_tools.messages('data',packet)==wire
        monkeypatch.setattr(specialist_skills,'prepare_skill_messages',forbidden)
        received=dispatch.collect(db,'current',ids['data'],binding=packet['binding'],reply=DATA)
        assert received['tasks'][ids['data']]['state']=='returned'


def test_peer_can_deliver_using_its_frozen_concise_request():
    from app.research_lab import team_consultation as peers
    with sqlite3.connect(':memory:') as db:
        ids=current_primary(db,'current',**inputs())['task_ids']
        request=dispatch.dispatch(db,'current',ids['data'])
        asked=peers.submit_task(db,'current',request['binding'],dict(role='observer',
            question='Check declared scope.',decision_use='Choose a check.',refs=['catalog']))
        helper=dispatch.dispatch(db,'current',asked['task_id'])
        dispatch.collect(db,'current',asked['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='The catalogue describes its scope.',refs=['catalog']))
        answer=peers.view(db,'current',asked['request_id'])['answer']
        assert answer['reply']['finding']=='The catalogue describes its scope.'


def test_dependency_review_pending_blocks_an_already_dispatched_child():
    from app.research_lab.planning import seal
    with sqlite3.connect(':memory:') as db:
        ids=current_primary(db,'current',**inputs())['task_ids']
        parent=dispatch.dispatch(db,'current',ids['data'])
        dispatch.collect(db,'current',ids['data'],binding=parent['binding'],reply=DATA)
        dispatch.dispatch(db,'current',ids['method'])
        sent=dispatch.current_dispatch(db,'current',ids['method'])
        # Isolate the current-fact consumption boundary after a reviewer reopens the parent.
        document=dispatch._current(db,'current')
        document['state']['tasks'][ids['data']]['review_pending']=True
        db.execute('UPDATE dispatch_current SET document=?,digest=?',
            (json.dumps(document),seal(document)))
        with pytest.raises(ValueError,match='dependency is no longer ready'):
            transport._require_current_task_materials(db,Path('.'),'project','current','chain',sent)
