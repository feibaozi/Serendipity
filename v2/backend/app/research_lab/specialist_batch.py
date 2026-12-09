"""Local experiment slot ledger; no model transport or access to research storage."""
import json
from decimal import Decimal

from .admission import ASSOCIATION, DESCRIPTION
from .model_access import estimate
from .model_channel import FLASH_PEAK_INPUT, FLASH_PEAK_OUTPUT
from .planning import canonical, seal
from .specialist_comparison import messages

CASES = ('03','04','07')
STEPS = ('solo','data','method','team')
METHODS = (ASSOCIATION, DESCRIPTION)
TASK_HASHES = dict(zip(CASES, (
    '18fed3ce38425c426a916d866a3917b9fa4748e9aff7af9d4da5d31e1d578dfc',
    '85240e34f5cfaf95a5d2c86bce36e0929332877a28a5535480320f3f0bbcbb7f',
    '867d2dd7da80dd1a8333a092bcb262b2d30b48c5f4558a59f5106c0ef19eb091')))


def reserve(db, case, step, p, route, *, task_hashes=TASK_HASHES, build_messages=messages, budget_micros=300000):
    """A committed pending slot survives lost replies. Caller supplies a dedicated SQLite DB."""
    cases=tuple(task_hashes)
    if case not in cases or step not in STEPS:
        raise ValueError('outside frozen batch')
    if (route['model'] != 'deepseek-flash' or route['endpoint'] != 'https://api.deepseek.com/v1'
            or route['extra_params'] != {'thinking':{'type':'enabled'}}
            or Decimal(route['input_price']) != FLASH_PEAK_INPUT or Decimal(route['output_price']) != FLASH_PEAK_OUTPUT):
        raise ValueError('route or estimate changed')
    if (p['role'] != {'solo':'lead','team':'lead','data':'data','method':'method'}[step]
            or p['binding'] != seal({k:v for k,v in p.items() if k!='binding'})):
        raise ValueError('packet role or fingerprint changed')
    if step in ('solo','team') and (p['inputs']['specialist_advice'] is None) != (step=='solo'):
        raise ValueError('lead arm mismatch')
    if step != 'data' and p['inputs']['methods'] != list(METHODS):
        raise ValueError('method catalogue changed')
    task = p['inputs'] if step=='data' else p['inputs']['task']
    if seal(task) != task_hashes[case]:
        raise ValueError('wrong question version')
    output=route['max_output']
    tokens,cost = estimate(route,p,output,build_messages=build_messages)
    if output<=0 or tokens-output > 8000 or cost is None:
        raise ValueError('input exceeds frozen envelope')
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS specialist_slots (q TEXT, step TEXT, binding TEXT, '
                   'state TEXT, micros INTEGER, response TEXT, PRIMARY KEY(q,step))')
        existing = db.execute('SELECT binding,state,response FROM specialist_slots WHERE q=? AND step=?',
                              (case,step)).fetchone()
        if existing:
            if existing[0]!=p['binding'] or existing[1]!='accepted':
                raise ValueError('slot consumed or changed')
            return dict(send=False, receipt=json.loads(existing[2]))
        if db.execute("SELECT 1 FROM specialist_slots WHERE state!='accepted' LIMIT 1").fetchone():
            raise ValueError('pending, rejected or unknown slot; batch stopped')
        used,spent=db.execute('SELECT count(*),coalesce(sum(micros),0) FROM specialist_slots').fetchone()
        if type(budget_micros) is not int or used>=min(12,len(cases)*4) or spent+cost>budget_micros or (case,step)!=(cases[used//4],STEPS[used%4]):
            raise ValueError('budget or frozen order violation')
        db.execute('INSERT INTO specialist_slots VALUES (?,?,?,?,?,?)',
                   (case,step,p['binding'],'pending',cost,canonical({'output_tokens':output,
                       'input_rate':FLASH_PEAK_INPUT,'output_rate':FLASH_PEAK_OUTPUT})))
    return dict(send=True,estimated_micros=cost)


def settle(db,case,step,binding,*,response,accepted):
    """Record the original response after review; never turn unknown billing into zero."""
    usage=response.get('usage') or {}
    i,o=usage.get('prompt_tokens'),usage.get('completion_tokens')
    known=all(type(v) is int and v>=0 for v in (i,o))
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("SELECT micros,response FROM specialist_slots WHERE q=? AND step=? AND binding=? AND state='pending'",
                       (case,step,binding)).fetchone()
        if not row:
            raise ValueError('pending slot missing')
        quote=json.loads(row[1])
        cost=i*quote['input_rate']+o*quote['output_rate'] if known else None
        state=('unknown' if not known else 'accepted' if accepted is True and i<=8000 and o<=quote['output_tokens']
               and cost<=row[0] else 'rejected')
        db.execute('UPDATE specialist_slots SET state=?,micros=?,response=? WHERE q=? AND step=?',
                   (state,row[0] if cost is None else cost,canonical(response),case,step))
    return state
