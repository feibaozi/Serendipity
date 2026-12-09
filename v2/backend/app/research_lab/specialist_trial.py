"""One frozen synthetic trial. Explicit send/review commands, no production writes."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from . import specialist_comparison as comparison
from . import specialist_pilot as pilot
from .admission import ASSOCIATION, DESCRIPTION
from .model_access import estimate
from .model_channel import configured_route, send_once
from .planning import canonical, seal
from .specialist_replay import reveal
from .specialist_skills import prepare_skill_messages, read_skill_reply


ROOT = Path(__file__).resolve().parents[4]
CASE = ROOT/'v2/docs/audits/specialist-role-pilot/long-task-01.json'
LEDGER = ROOT/'_tmp/specialist-l01/receipts.sqlite'
ORDER = ('shared1','solo2','solo3','data2','method2','team2','team3')
METHODS = [ASSOCIATION, DESCRIPTION]


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS slots (step TEXT PRIMARY KEY, binding TEXT NOT NULL, '
               'wire TEXT NOT NULL,state TEXT NOT NULL, micros INTEGER NOT NULL, response TEXT, '
               'seconds REAL, review TEXT)')


def build(case, step, rows):
    def reply(s):
        return json.loads(json.loads(rows[s]['response'])['content'])
    common = [] if step=='shared1' else [reply('shared1')]
    if step.endswith('3'):
        common.append(reply('solo2' if step=='solo3' else 'team2'))
    task = reveal(case,len(common),common)
    skills = [('K1',), ('K2','K3'), ('K4','K5')][len(common)]
    d = pilot.packet('data',task)
    if step=='data2':
        return d, ('K2',)
    reviewed = None
    if step in ('method2','team2'):
        dr = reply('data2')
        dv = dict(verdict='pass',reviewed_key=comparison.review_key(d,dr))
        m = comparison.reviewed_method(d,d['binding'],dr,METHODS,**dv)
        if step=='method2':
            return m, ('K3',)
        mr = reply('method2')
        reviewed = (d['binding'],dr,dv,m['binding'],mr,
                    dict(verdict='pass',reviewed_key=comparison.review_key(m,mr)))
    return comparison.lead_packet(task,METHODS,reviewed=reviewed), skills


def advance(db, case, route, send):
    db.row_factory = sqlite3.Row
    with db:
        db.execute('BEGIN IMMEDIATE')
        rows = {r['step']:r for r in db.execute('SELECT * FROM slots')}
        if any(r['state']!='accepted' for r in rows.values()):
            raise ValueError('unresolved slot; no send')
        if len(rows)==len(ORDER):
            return {'state':'complete','sent':False}
        step = ORDER[len(rows)]
        pkt,skills = build(case,step,rows)
        req = prepare_skill_messages(pkt,skills)
        wire = req['messages']
        _,reserve = estimate(route,pkt,route['max_output'],build_messages=lambda _:wire)
        arm = ('shared1','solo2','solo3') if step.startswith('solo') else ('shared1','data2','method2','team2','team3')
        if reserve is None or reserve+sum(rows[s]['micros'] for s in arm if s in rows)>5_000_000:
            raise ValueError('arm budget exceeded')
        db.execute('INSERT INTO slots(step,binding,wire,state,micros) VALUES(?,?,?, ?,?)',
                   (step,req['binding'],canonical(wire),'pending',reserve))
    start = time.monotonic()
    cost = reserve
    state = 'unknown'
    try:
        raw = send(route,pkt,route['max_output'],before_send=lambda:None,build_messages=lambda _:wire)
    except Exception as exc:
        raw = dict(error=type(exc).__name__,http_status=getattr(exc,'status_code',None))
    seconds = time.monotonic()-start
    usage = raw.get('usage') or {}
    i,o = usage.get('prompt_tokens'),usage.get('completion_tokens')
    if all(type(n) is int and n>=0 for n in (i,o)):
        cost = i*int(route['input_price'])+o*int(route['output_price'])
        state='rejected'
        if raw.get('finish_reason')=='stop' and cost<=reserve:
            try:
                read_skill_reply(pkt,skills,reserved_binding=req['binding'],sent_messages=wire,
                                 raw=json.loads(raw['content']),methods=METHODS)
                state='review' if step in ('data2','method2') else 'accepted'
            except (ValueError,KeyError,TypeError):
                pass
    with db:
        db.execute('UPDATE slots SET response=?,seconds=?,state=?,micros=? WHERE step=? AND state=?',
                   (canonical(raw),seconds,state,cost,step,'pending'))
    return dict(step=step,state=state,seconds=round(seconds,3),usage=usage,
                review_hash=seal(raw),**({'answer':raw.get('content')} if state=='review' else {}))


def review(db, step, expected, verdict, reason):
    if verdict not in ('accept','reject') or not reason.strip():
        raise ValueError('explicit verdict and reason required')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("SELECT response FROM slots WHERE step=? AND state='review'",(step,)).fetchone()
        if not row or seal(json.loads(row[0]))!=expected:
            raise ValueError('wrong or stale review')
        db.execute('UPDATE slots SET state=?,review=? WHERE step=?',
                   ('accepted' if verdict=='accept' else 'rejected',reason,step))


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('action', choices=('send','review'))
    cli.add_argument('args',nargs='*')
    args=cli.parse_args()
    data=CASE.read_bytes()
    if hashlib.sha256(data).hexdigest()!='b467991d98cb006d5bcf7107a8ff466c406456a8e65796703af721c0c483ce64':
        raise ValueError('case changed')
    LEDGER.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(LEDGER) as db:
        setup(db)
        if args.action=='review':
            review(db,*args.args)
        else:
            route=configured_route()
            if route['max_output']!=393216 or route['extra_params']!={'thinking':{'type':'enabled'}}:
                raise ValueError('route changed')
            print(json.dumps(advance(db,json.loads(data),route,send_once),ensure_ascii=False))
