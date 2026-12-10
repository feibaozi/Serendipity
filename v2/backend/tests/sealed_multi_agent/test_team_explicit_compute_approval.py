"""A team's initial zero allowance is distinct from an explicit current plan approval."""
import json
import sqlite3

import pytest

from app.research_lab.chain_budget import _require_team_compute_approval
from app.research_lab.planning import seal


@pytest.mark.parametrize('change', [None, 'missing', 'owner', 'epoch', 'plan', 'budget', 'revoked', 'facts'])
def test_compute_requires_exact_current_user_approval(change):
    with sqlite3.connect(':memory:') as db:
        db.row_factory = sqlite3.Row
        db.executescript('''
            CREATE TABLE flow_sessions(project_id TEXT, owner TEXT, document TEXT);
            CREATE TABLE flow_v2_plans(project_id TEXT, plan_hash TEXT, document TEXT);
            CREATE TABLE flow_v2_approvals(project_id TEXT, approval_id TEXT, document TEXT);
            CREATE TABLE flow_sources(dataset_id TEXT, document TEXT);
            CREATE TABLE flow_v2_facts(dataset_id TEXT, source_hash TEXT, document TEXT);
        ''')
        source = dict(dataset_id='source', research_allowed=True)
        facts = dict(dataset_id='source', fields=['value'])
        source_hash = seal(source)
        plan = dict(project_id='project', epoch=2, status='ready_for_confirmation', execution_budget=dict(seconds=30),
                    dataset_id='source', source_hash=source_hash, capability_ref=seal(facts))
        plan['plan_hash'] = seal(plan)
        session = dict(epoch=2, plan=dict(plan_hash=plan['plan_hash']))
        approval = dict(approval_id='approval', project_id='project', epoch=2, plan_hash=plan['plan_hash'],
            confirmed_by='user', budget_hash=seal(plan['execution_budget']), model_calls_allowed=0, execution_started=False)
        if change == 'owner': approval['confirmed_by'] = 'role'
        if change == 'epoch': session['epoch'] = 3
        if change == 'plan': session['plan']['plan_hash'] = 'another-plan'
        if change == 'budget': approval['budget_hash'] = 'changed-budget'
        if change == 'revoked': source['research_allowed'] = False
        if change == 'facts': facts['fields'] = ['different']
        db.execute('INSERT INTO flow_sources VALUES (?,?)', ('source', json.dumps(source)))
        db.execute('INSERT INTO flow_v2_facts VALUES (?,?,?)', ('source', source_hash, json.dumps(facts)))
        db.execute('INSERT INTO flow_sessions VALUES (?,?,?)', ('project', 'user', json.dumps(session)))
        db.execute('INSERT INTO flow_v2_plans VALUES (?,?,?)', ('project', plan['plan_hash'], json.dumps(plan)))
        if change != 'missing':
            db.execute('INSERT INTO flow_v2_approvals VALUES (?,?,?)', ('project', 'approval', json.dumps(approval)))
        if change:
            with pytest.raises(ValueError): _require_team_compute_approval(db, 'project', 'approval')
        else:
            _require_team_compute_approval(db, 'project', 'approval')
