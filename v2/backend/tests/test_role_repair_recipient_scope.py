"""A repair's new send needs current public inputs; paid history stays frozen."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept
from test_team_dispatch import sample_reply
from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import dialogue, team_dispatch as team, team_research_rounds as research
from app.research_lab import team_rejection as rejection, team_primary_repair as primary
from app.research_lab import team_submission_source as public, team_workspace as ws
from app.research_lab.planning import canonical
from app.research_lab.team_execution_errors import PlatformExecutionBlocked


@pytest.fixture
def repair_case(initial_owner):
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(
        initial_answer='Check then review.', minimum_delivery='Evidence and limits.', assignments=[
            dict(task_ref='parent', role='data', goal='Check attached metadata.',
                 completion_criteria='Actual limitations.', refs=['dataset']),
            dict(task_ref='child', role='data', goal='Independently review the public conclusion.',
                 completion_criteria='Evidence and limits.', depends_on=['parent'])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        research.publish(db, s['version'], s['project'], team.require_primary_publication(db, s['version'])['binding'])
        ids = {task['task_ref']: key for key, task in team.status(db, s['version'])['tasks'].items()}
        parent_request = team.dispatch(db, s['version'], ids['parent'])
    data = sample_reply('data', 'dataset')
    s['outputs'].append(data)
    assert s['provider'].role('data', parent_request) == data
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', parent_request, data)
        child_request = team.dispatch(db, s['version'], ids['child'])
        sent = team._sent(team._history(db, s['version']), ids['child'])
        ref = next(ref for ref in sent['task']['materials'] if ref.startswith('submission:'))
        assert 'dataset' not in sent['task']['materials']
    bad = dict(unexpected='Fixed actual role schema failure.')
    s['outputs'].append(bad)
    assert s['provider'].role('data', child_request) == bad
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', child_request, bad)
        base = primary.base(db, s['version'], ids['child'], project=s['project'])
        claim = rejection.prepare(db, s['version'], 'primary', base['origin_ticket'], base_request=base, project=s['project'])
    return dict(s=s, ids=ids, parent_request=parent_request, child_request=child_request,
                sent=sent, ref=ref, bad=bad, claim=claim,
                ticket=transport.role_repair_ticket(s['project'], s['version'], claim))


def reopen_parent(case):
    s, ids = case['s'], case['ids']
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook = ws.view(db, team.status(db, s['version'])['notebook'])
        changed = json.loads(notebook['sources']['dataset'])
        changed['engineering_revision'] = 'New reviewed source metadata.'
        ws.correct_source(db, notebook['project'], parent=notebook['head'], ref='dataset',
                          value=canonical(changed), reason='Existing correction path in an isolated fixture.')
        state = team.status(db, s['version'])
        feedback = team.feedback(db, s['version'], ids['parent'], expected_head=state['head'],
            binding=case['parent_request']['binding'], issue='parent-source-update', kind='progress',
            evidence_ref='dataset', note='Resume the parent after its source metadata changed.')
        state = team.status(db, s['version'])
        assert feedback['action'] == 'continue'
        assert state['tasks'][ids['parent']]['state'] in ('ready', 'waiting')
        assert state['tasks'][ids['child']]['state'] == 'failed'
        assert state['tasks'][ids['child']]['binding'] == case['child_request']['binding']
        with pytest.raises(ValueError, match='audience or published version'):
            public.require_current_materials(db, s['version'], ids['child'], case['sent']['task']['materials'])
        assert public.require_source(db, s['version'], case['ref'])


def ledger(s):
    with dialogue.connection(s['root']) as db:
        return tuple(tuple(tuple(row) for row in db.execute(sql)) for sql in (
            'SELECT grant_id,document,revoked FROM model_grants ORDER BY grant_id',
            'SELECT grant_id,request_key,result FROM model_receipts ORDER BY grant_id,request_key',
            'SELECT grant_id,request_key FROM chain_model_links ORDER BY grant_id,request_key'))


def observe_recipient(case, monkeypatch):
    actual = public.require_current_materials
    calls = []

    def checked(db, version, task_id, materials):
        if task_id == case['ids']['child'] and case['ref'] in materials:
            calls.append(dict(task_id=task_id, materials=deepcopy(materials)))
        return actual(db, version, task_id, materials)

    monkeypatch.setattr(public, 'require_current_materials', checked)
    return calls


def test_current_public_parent_allows_new_repair_fixed_send(repair_case, monkeypatch):
    case = repair_case
    s = case['s']
    checks = observe_recipient(case, monkeypatch)
    reply = sample_reply('data', case['ref'])
    s['outputs'].append(reply)
    before = list(s['calls'])
    assert s['provider'].repair_role('data', case['claim'], case['ticket']) == reply
    assert s['calls'] == before + ['repair_data']
    assert checks and all(item['task_id'] == case['ids']['child'] for item in checks)
    assert all(item['materials'] == case['sent']['task']['materials'] for item in checks)


def test_reopened_parent_rejects_new_repair_without_grant_or_reservation(repair_case, monkeypatch):
    case = repair_case
    s = case['s']
    reopen_parent(case)
    checks = observe_recipient(case, monkeypatch)
    before, sends = ledger(s), list(s['calls'])
    ticket = case['ticket']
    s['outputs'].append(sample_reply('data', case['ref']))
    with pytest.raises(PlatformExecutionBlocked) as blocked:
        s['provider'].repair_role('data', case['claim'], ticket)
    assert 'public submission' in str(blocked.value.__cause__)
    assert ledger(s) == before and s['calls'] == sends
    assert checks and ticket == transport.role_repair_ticket(s['project'], s['version'], case['claim'])
    with closing(sqlite3.connect(s['path'])) as db:
        rows = team._history(db, s['version'])
        assert team._sent(rows, case['ids']['child']) == case['sent']
        failures = [row['event'] for row in rows if row['event']['op'] == 'collect'
                    and row['event']['task_id'] == case['ids']['child']]
        assert len(failures) == 1 and failures[0]['rejected_reply'] == case['bad']


def test_paid_repair_history_stays_readable_after_parent_reopens(repair_case, monkeypatch):
    case = repair_case
    s = case['s']
    reply = sample_reply('data', case['ref'])
    s['outputs'].append(reply)
    assert s['provider'].repair_role('data', case['claim'], case['ticket']) == reply
    reopen_parent(case)
    checks = observe_recipient(case, monkeypatch)
    before, sends = ledger(s), list(s['calls'])
    assert s['provider'].known_role_repair('data', case['claim'], case['ticket']) == reply
    assert s['calls'] == sends and ledger(s) == before and checks == []
