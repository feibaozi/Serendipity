import sqlite3

import pytest

from app.research_lab import team_workspace as ws


def test_current_workspace_reads_do_not_replay_prior_events(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        ws.initialize(db)
        ws.seed(db,'p','v','Question',{'e':'Evidence'},
                {'item':dict(kind='open',text='Task',refs=['e'])})
        for index in range(12):
            ws.add_assistance_item(db,'p',str(index),str(index),'Help')
        expected=ws._view_rows(ws.history(db,ws._subject('p')),'p')
        def reject_history(*args):
            raise AssertionError('ordinary view replayed historical events')
        monkeypatch.setattr(ws,'history',reject_history)
        assert ws.view(db,'p')==expected
        assert list(ws.view(db,'p')['items'])==list(expected['items'])
        db.commit()
        db.execute('BEGIN')
        db.execute('DELETE FROM workspace_current_state')
        with pytest.raises(ws.TaskNoteRepairRequired):
            ws.view(db,'p')
        db.rollback()
        assert ws.view(db,'p')==expected


def test_existing_workspace_requires_explicit_engineering_initialization():
    with sqlite3.connect(':memory:') as db:
        ws.initialize(db)
        ws.seed(db,'p','v','Question',{'e':'Evidence'},
                {'item':dict(kind='open',text='Task',refs=['e'])})
        expected=ws.view(db,'p')
        db.execute('DROP TABLE workspace_current_state')
        with pytest.raises(ws.TaskNoteRepairRequired):
            ws.view(db,'p')
        assert ws.initialize_current_state(db,'p')==expected
        assert ws.view(db,'p')==expected
