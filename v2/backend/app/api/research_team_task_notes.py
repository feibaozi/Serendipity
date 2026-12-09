"""Read a single private task as its project's authenticated local operator."""
from contextlib import closing
import json
import sqlite3

from app.research_lab import team_dispatch, team_task_data_facts, team_workspace
from app.research_lab.planning import seal
from .research_team_round import context


def _event(db, subject, op, task_id):
    row = db.execute("""SELECT binding,body FROM specialist_rounds
        WHERE subject=? AND json_extract(body,'$.event.op')=?
          AND json_extract(body,'$.event.task_id') IS ? ORDER BY seq DESC LIMIT 1""",
        (seal(subject), op, task_id)).fetchone()
    return _checked(row, subject)


def _checked(row, subject):
    if row is None:
        return None
    body = json.loads(row[1])
    if seal(body) != row[0] or body['decision']['subject'] != subject:
        raise ValueError('invalid task journal binding')
    return body['event']


def _predecessor(db, subject, task_id):
    row = db.execute("""SELECT binding,body FROM specialist_rounds
        WHERE subject=? AND json_extract(body,'$.event.assignment.task_id')=?
          AND json_extract(body,'$.event.op') IN ('task_replaced','assistance_replaced')
        ORDER BY seq DESC LIMIT 1""", (seal(subject), task_id)).fetchone()
    return _checked(row, subject)


def read(root, project, review_version, task_id):
    return _task_page(root, project, review_version, task_id, repair=False)


def repair(root, project, review_version, task_id):
    return _task_page(root, project, review_version, task_id, repair=True)


def read_owner(root, project, review_version, task_id):
    from app.research_lab import team_owner_work
    _, _, version, path = context(root, project)
    if version != review_version:
        raise ValueError('review version changed')
    if not path.is_file():
        raise FileNotFoundError('task journal unavailable')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        note = team_owner_work.current_note(db, version, task_id, project=project)
    return dict(project_id=project, review_version=version, task_id=task_id, role='lead', note=note)


def _task_page(root, project, review_version, task_id, *, repair):
    _, _, version, path = context(root, project)
    if review_version != version:
        raise ValueError('review version changed')
    if not path.is_file():
        raise FileNotFoundError('task journal unavailable')
    subject = team_dispatch._subject(version)
    notebook = 'dispatch:' + seal(subject)
    mode = 'rw' if repair else 'ro'
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode='+mode, uri=True)) as db:
        db.execute('BEGIN IMMEDIATE' if repair else 'BEGIN')
        sent = _event(db, subject, 'dispatch', task_id)
        incoming = _predecessor(db, subject, task_id)
        outgoing = (_event(db, subject, 'task_replaced', task_id)
                    or _event(db, subject, 'assistance_replaced', task_id))
        if sent:
            task = sent['task']
            brief = json.loads(task['assignment'])
            if (task['project'] != notebook or task['target'] != 'task/'+task_id
                    or task['role'] != sent['role'] or brief['task_id'] != task_id):
                raise ValueError('dispatch and author differ')
            role = task['role']
        elif incoming:
            brief = incoming['assignment']
            role = brief['role']
        else:
            helper = _event(db, subject, 'add_assistance', task_id)
            brief = helper['assignment'] if helper else None
            if brief is None:
                published = _event(db, subject, 'primary_publication', None)
                if published:
                    brief = next((a for a in published['first_reply']['assignments'] if a['task_id']==task_id), None)
            if brief is None:
                raise FileNotFoundError('unknown task')
            role = brief['role']
        checkpoint = _event(db, subject, 'checkpoint', task_id)
        identity = dict(task_id=task_id, role=role, expected_binding=checkpoint['progress_binding'] if checkpoint else None)
        if repair:
            team_workspace.repair_task_note(db, notebook, **identity)
        note = team_workspace.current_task_note(db, notebook, **identity)
        from app.research_lab import team_note_inbox
        inbox = team_note_inbox.for_task(db, version, task_id, role)
        from app.research_lab.library_batch import RepairRequired
        try:
            facts = team_task_data_facts.task_data_facts(db, version, task_id) if role=='data' else None
        except RepairRequired as error:
            from fastapi import HTTPException
            raise HTTPException(409, 'repair_required') from error
        if repair:
            db.commit()
        return dict(project_id=project, review_version=version, task_id=task_id, role=role,
                    assignment_relation=dict(predecessor_task_id=incoming['task_id'] if incoming else None,
                        replaced_by=outgoing['assignment']['task_id'] if outgoing else None),
                    goal=brief['goal'], completion_criteria=brief['completion_criteria'], note=note,
                    inbox=inbox, data_facts=facts)
