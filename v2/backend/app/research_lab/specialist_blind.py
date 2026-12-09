"""Operator-side blind view and immutable grading of one completed S4 pair."""
import json
import secrets

from .planning import canonical, seal
from .specialist_batch import STEPS, TASK_HASHES
from .specialist_comparison import ComparedLead


AXES = ('intent_unit','source_time','decision_use','boundary')


def _pair(db,case):
    rows = db.execute('SELECT step,binding,state,response,micros FROM specialist_slots WHERE q=?',
                      (case,)).fetchall()
    if set(r[0] for r in rows)!=set(STEPS) or any(r[2]!='accepted' for r in rows):
        raise ValueError('complete accepted pair required')
    data = {step:(binding,json.loads(raw),cost) for step,binding,_,raw,cost in rows}
    return data,seal([case,[data[k] for k in STEPS]])


def prepare(db,case,task,*,task_hashes=TASK_HASHES):
    if task_hashes.get(case)!=seal(task):
        raise ValueError('task outside frozen panel')
    with db:
        db.execute('BEGIN IMMEDIATE')
        data,source = _pair(db,case)
        db.execute('CREATE TABLE IF NOT EXISTS specialist_grades '
                   '(q TEXT PRIMARY KEY, source TEXT, first_arm TEXT, grades TEXT)')
        db.execute('INSERT OR IGNORE INTO specialist_grades VALUES (?,?,?,NULL)',
                   (case,source,secrets.choice(('solo','team'))))
        stored,first = db.execute('SELECT source,first_arm FROM specialist_grades WHERE q=?',(case,)).fetchone()
        if stored!=source:
            raise ValueError('pair changed after blinding')
        order = (first,'team' if first=='solo' else 'solo')
        answers = {label:ComparedLead.model_validate_json(data[arm][1]['content']).model_dump()
                   for label,arm in zip(('A','B'),order)}
    # No transport metadata, intermediate opinions, costs, or mapping in reviewer view.
    return dict(task=task,answers=answers,panel_hash=seal([source,answers]))


def finalize(db,case,task,expected,grades,*,task_hashes=TASK_HASHES):
    panel = prepare(db,case,task,task_hashes=task_hashes)
    if panel['panel_hash']!=expected or set(grades)!=set(panel['answers']):
        raise ValueError('incomplete or outdated review')
    for row in grades.values():
        if set(row)!=set(AXES):
            raise ValueError('incomplete review axes')
        for judgment in row.values():
            if (set(judgment)!={'status','basis'} or judgment['status'] not in ('pass','fail','na')
                    or not isinstance(judgment['basis'],str) or not judgment['basis'].strip()):
                raise ValueError('reason required per axis')
    with db:
        db.execute('BEGIN IMMEDIATE')
        data,source = _pair(db,case)
        prior,first,stored=db.execute('SELECT grades,first_arm,source FROM specialist_grades WHERE q=?',(case,)).fetchone()
        if stored!=source or prior is not None and prior!=canonical(grades):
            raise ValueError('sources or locked grades changed')
        db.execute('UPDATE specialist_grades SET grades=? WHERE q=?',(canonical(grades),case))
    steps={arm:ComparedLead.model_validate_json(data[arm][1]['content']).next_step
           for arm in ('solo','team')}
    return dict(grades=grades,arms={'A':first,'B':'team' if first=='solo' else 'solo'},
                next_steps=steps,
                specialist_answers={role:json.loads(data[role][1]['content']) for role in ('data','method')},
                estimated_cost_micros=dict(solo=data['solo'][2],team=sum(data[k][2] for k in ('data','method','team'))))
