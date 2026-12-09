"""Trusted read-only projections from the original chain and run services."""
import getpass
import json
from ..dialogue import connection, read_runs
from ..chain_budget import project_status, _binding
from ..planning import seal


def budget_state(root, project):
    state = project_status(root, project)
    chain = state['chain']
    if chain is None:
        return dict(chain_id=None, state='unbound', unknown=False, limits={'rounds':0},
                    remaining={}, used_rounds=[], binding=state['scope_hash'])
    with connection(root) as conn:
        rows = conn.execute('''SELECT round_number FROM chain_model_links WHERE chain_id=?
            UNION SELECT round_number FROM chain_compute_links WHERE chain_id=?''',
            (chain['chain_id'], chain['chain_id'])).fetchall()
        member = conn.execute('SELECT binding FROM chain_members WHERE project_id=? AND chain_id=?',
                              (project, chain['chain_id'])).fetchone()
        current = member is not None and member['binding'] == _binding(conn, project)
    return dict(chain_id=chain['chain_id'],state=chain['effective_state'] if current else 'scope_changed',
        unknown=chain['usage']['unknown'] and not chain.get('team_authorization'), limits=chain['limits'],
        remaining={k:None if v is None else max(0,v-chain['usage'][k]) for k,v in chain['limits'].items()},
        used_rounds=sorted(r['round_number'] for r in rows), binding=state['scope_hash'],
        limits_hash=seal(chain['limits']), expires_at=chain['expires_at'])


def candidate_attempt(root, project, target):
    if target['action']['kind'] != 'new_experiment':
        return dict(state='none', project_id=None, runs=[])
    key = seal(dict(handoff_hash=target['handoff_hash'], action=target['action']))
    child = seal(dict(candidate_key=key,owner=getpass.getuser()))[:32]
    with connection(root) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='next_plan_candidates'").fetchone():
            return dict(state='none',project_id=None,runs=[])
        row=conn.execute('SELECT owner,document FROM next_plan_candidates WHERE project_id=?',(child,)).fetchone()
        if row is None:return dict(state='none',project_id=None,runs=[])
        candidate=json.loads(row['document'])['candidate']
        if (row['owner']!=getpass.getuser() or candidate['candidate_key']!=key
                or candidate['candidate_hash']!=seal({k:v for k,v in candidate.items() if k!='candidate_hash'})
                or candidate['parent']['project_id']!=project
                or candidate['parent']['handoff_hash']!=target['handoff_hash']
                or candidate['parent']['request_hash']!=target['request_hash']):
            raise ValueError('candidate attempt owner or proposal mismatch')
        reserved=conn.execute('SELECT approval_id FROM chain_compute_links WHERE project_id=?',(child,)).fetchall() \
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='chain_compute_links'").fetchone() else []
    runs=read_runs(root,child)['items']
    states=[]
    for run in runs:
        if run['status']=='dispatching':
            status=run['execution_status']
            states.append('pending' if status in ('preparing','running') else
                          status if status in ('succeeded','failed','cancelled') else 'unknown')
        else:states.append(run['status'])
    if any(r['approval_id'] not in {v['approval_id'] for v in runs} for r in reserved):states.insert(0,'unknown')
    status=next((s for s in ('unknown','pending') if s in states),states[0] if states else 'none')
    return dict(state=status,project_id=child,runs=runs)
