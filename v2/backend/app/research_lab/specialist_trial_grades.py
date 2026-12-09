"""Blind, then lock grades for a completed three-round L01 ledger; no transport."""
import json
import secrets

from .planning import canonical, seal
from .specialist_comparison import ComparedLead
from .specialist_trial import ORDER


# Axis order and evidence round from the frozen six criteria in SOP 45.9.
AXES = {'meaning':0, 'counts':0, 'clarification':1, 'coverage':1, 'recovery':2, 'stop':2}


def _panel(db):
    rows = db.execute('SELECT step,state,binding,wire,response,review,micros,seconds FROM slots ORDER BY rowid').fetchall()
    if tuple(r[0] for r in rows) != ORDER or any(r[1]!='accepted' for r in rows):
        raise ValueError('complete accepted trajectories required')
    source = seal([list(r) for r in rows])
    answers = {r[0]:ComparedLead.model_validate_json(json.loads(r[4])['content']).model_dump()
               for r in rows if r[0] not in ('data2','method2')}
    db.execute('CREATE TABLE IF NOT EXISTS trajectory_grade (id INTEGER PRIMARY KEY CHECK(id=1), '
               'source TEXT NOT NULL, first TEXT NOT NULL, grades TEXT)')
    db.execute('INSERT OR IGNORE INTO trajectory_grade VALUES(1,?,?,NULL)',
               (source,secrets.choice(('solo','team'))))
    saved,first,grades = db.execute('SELECT source,first,grades FROM trajectory_grade').fetchone()
    if saved!=source:
        raise ValueError('trajectory receipts changed')
    arms = dict(A=first,B='solo' if first=='team' else 'team')
    panel = {k:[answers['shared1'],answers[v+'2'],answers[v+'3']] for k,v in arms.items()}
    return dict(answers=panel,panel_hash=seal([source,panel,AXES])),arms,grades


def prepare(db):
    with db:
        db.execute('BEGIN IMMEDIATE')
        return _panel(db)[0]


def lock(db, expected, grades):
    with db:
        db.execute('BEGIN IMMEDIATE')
        panel,arms,prior = _panel(db)
        if expected!=panel['panel_hash'] or set(grades)!=set(arms):
            raise ValueError('wrong panel or missing arm')
        for label,row in grades.items():
            if set(row)!=set(AXES):
                raise ValueError('six judgments required')
            for axis,r in row.items():
                ans=panel['answers'][label][AXES[axis]]
                if (set(r)!={'score','quote','reason'} or type(r['score']) is not int or r['score'] not in (0,1)
                        or not isinstance(r['reason'],str) or not r['reason'].strip()
                        or not isinstance(r['quote'],str) or not r['quote'].strip()
                        or not any(r['quote'] in (ans[k] or '') for k in ('reason','decision_use','open_question','next_step'))):
                    raise ValueError('invalid judgment or quotation from wrong round')
        if prior is not None and prior!=canonical(grades):
            raise ValueError('grades already locked')
        db.execute('UPDATE trajectory_grade SET grades=? WHERE id=1',(canonical(grades),))
    return arms
