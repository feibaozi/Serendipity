from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_workspace as ws
from app.research_lab import team_dispatch


def test_note_uses_current_author_version_after_reopen(tmp_path):
    path = tmp_path / 'notes.sqlite'
    with closing(sqlite3.connect(path)) as db:
        ws.initialize(db)
        ws.seed(db, 'p', 'v', 'question', {'a': 'material'},
                {'task/t': dict(kind='open', text='inspect', refs=['a'])})
        def save(text):
            task = ws.task(db, 'p', 'data', 'task/t', ['a'], 'inspect')
            return ws.record_progress(db, 'p', 't', task, request_binding=text,
                                      progress=dict(summary=text, evidence_refs=['a']),
                                      source_versions=task['material_versions'], source_scope={})
        first = save('first')
        second = save('second')
        db.commit()
        save('uncommitted')
        db.rollback()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        def read(role, binding):
            return ws.current_task_note(db,'p',task_id='t',role=role,expected_binding=binding)
        assert read('method',None) is None
        with pytest.raises(ValueError, match='accepted checkpoint'):
            read('data',first)
        sql = []
        db.set_trace_callback(sql.append)
        note = read('data',second)
        db.set_trace_callback(None)
        assert note['previous_progress'] == first and note['progress']['summary'] == 'second'
        assert list(note['evidence_versions']) == ['a']
        plan = list(db.execute('EXPLAIN QUERY PLAN '+sql[0]))
        assert len(sql) == 1 and len(plan) == 2
        assert all('SEARCH' in step[3] for step in plan)


@pytest.mark.parametrize('missing',[True,False],ids=['deleted','wrong-binding'])
def test_explicit_repair_only_recovers_current_author_and_is_idempotent(missing):
    version = 'review'
    notebook = 'dispatch:'+ws.seal(team_dispatch._subject(version))
    with closing(sqlite3.connect(':memory:')) as db:
        ws.initialize(db)
        ws.seed(db, notebook, version, 'question', {'a':'source'},
                {f'task/{key}':dict(kind='open',text='inspect',refs=['a']) for key in ('t','other')})
        stamps = []
        for text in ('first','second'):
            t = ws.task(db,notebook,'data','task/t',['a'],'inspect')
            stamp = ws.record_progress(db,notebook,'t',t,request_binding=text,
                progress=dict(summary=text,evidence_refs=['a']),source_versions=t['material_versions'],
                source_scope={})
            team_dispatch._append(db,version,team_dispatch._history(db,version),
                dict(op='checkpoint',task_id='t',role='data',progress_binding=stamp))
            stamps.append(stamp)
        packet = ws.task(db,notebook,'data','task/other',['a'],'inspect')
        other = ws.record_progress(db,notebook,'other',packet,request_binding='other_request',
            progress=dict(summary='still valid',evidence_refs=['a']),source_versions=packet['material_versions'],
            source_scope={})
        if missing:
            db.execute("DELETE FROM workspace_note_heads WHERE task='t'")
        else:
            db.execute("UPDATE workspace_note_heads SET binding=? WHERE task='t'",(other,))
        db.commit()
        args = dict(task_id='t',role='data',expected_binding=stamp)
        db.execute('BEGIN IMMEDIATE')
        changes = db.total_changes
        with pytest.raises(ws.TaskNoteRepairRequired):
            ws.current_task_note(db,notebook,**args)
        assert ws.current_task_note(db,notebook,task_id='other',role='data',expected_binding=other)['binding']==other
        assert db.total_changes==changes
        with pytest.raises(ws.TaskNoteRepairRequired):
            ws.repair_task_note(db,notebook,**dict(args,expected_binding=stamps[0]))
        fixed = ws.repair_task_note(db,notebook,**args)
        assert fixed['binding']==stamp
        n=db.total_changes
        assert ws.repair_task_note(db,notebook,**args)==fixed
        assert db.total_changes==n
        db.commit()
        assert ws.current_task_note(db,notebook,**args)==fixed
        assert db.execute("SELECT repaired_from_checkpoint IS NOT NULL FROM workspace_note_heads WHERE task='t'").fetchone()==(1,)
        changed_role=dict(args,role='method')
        with pytest.raises(ws.TaskNoteRepairRequired):
            ws.current_task_note(db,notebook,**changed_role)


def test_second_connection_rejects_stale_author_base_but_can_save_independent_task(tmp_path):
    path = tmp_path/'racing.sqlite'
    def save(db,task_id,packet,text):
        return ws.record_progress(db,'p',task_id,packet,request_binding=text,
            progress=dict(summary=text,evidence_refs=['a']),source_versions=packet['material_versions'],
            source_scope={})
    with closing(sqlite3.connect(path)) as first, closing(sqlite3.connect(path)) as second:
        ws.initialize(first)
        ws.seed(first,'p','v','question',{'a':'source'},
                {f'task/{i}':dict(kind='open',text='inspect',refs=['a']) for i in ('x','y')})
        first.commit()
        old_x=ws.task(second,'p','data','task/x',['a'],'inspect')
        old_y=ws.task(second,'p','data','task/y',['a'],'inspect')
        with first:
            winner=save(first,'x',old_x,'new accepted opinion')
        with pytest.raises(ValueError,match='stale task progress inputs'), second:
            save(second,'x',old_x,'late answer')
        with second:
            other=save(second,'y',old_y,'independent opinion')
        for task_id,binding in [('x',winner),('y',other)]:
            note=ws.current_task_note(second,'p',task_id=task_id,role='data',expected_binding=binding)
            assert note['binding']==binding and note['previous_progress'] is None
