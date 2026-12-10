import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from app.api import research_team_inbox as inbox, research_team_worker as worker
from test_research_lab_data_registration import e
from test_research_team_followup import setup_task
from test_research_team_inbox import form


def setup(e, limit=1):
    (root, project), scope, _, _ = setup_task(e, 'ask_user')
    body = dict(**scope, branch='method', material=dict(ref='user_answer', value='Report by observed day.'),
                allow_local_review=True, allow_local_lead=True)
    if limit:
        body['local_successor_rounds'] = limit
    posted = inbox.submit(root, project, inbox.Supplement(**body))
    return root, project, scope, body, posted


def reviewer(trace, case='conflict'):
    def local(role, ticket, packet):
        trace.append((role, ticket))
        assert not packet['external_allowed'] and not packet['authorized_to_execute']
        if packet.get('stage') == 'targeted_review':
            if role == 'method':
                assert 'branches' not in packet and 'parent_evidence' not in packet
                if case == 'lost':
                    raise TimeoutError('no verified receipt')
                return dict(ticket=ticket, outcome='confirmed', reason='Only observed dates are comparable.')
            assert packet['specialist_reply']['outcome'] == 'confirmed'
            return dict(specialist_receipt=packet['specialist_receipt'] if case != 'foreign' else 'wrong',
                        outcome='adopt', next_step='limited_delivery', reason='Retain observed dates only.')
        if role != 'lead':
            return dict(ref=packet['ref'], outcome='maintain' if case=='equivalent' else 'revise',
                        reason='The supplied convention distinguishes observed from calendar dates.')
        branch = packet['branches']['method']
        if case == 'no_check':
            return dict(specialist_receipt=packet['specialist_receipt'], outcome='maintain',
                        reason='Equivalent convention.', next_step='stop_round')
        target = dict(basis='conflict', prior_work=branch['work_id'], prior_quote=branch['reply']['reason'],
                      supplement_quote='observed day', check='Compare the two date conventions.',
                      if_confirmed='Retain observed dates only.', if_refuted='Keep calendar dates.')
        if case == 'reword':
            target['if_refuted'] = ' RETAIN observed dates only. '
        if case == 'foreign_quote':
            target['prior_quote'] = 'undocumented fact'
        return dict(specialist_receipt=packet['specialist_receipt'], outcome='unresolved', next_step='targeted_review',
                    reason='The convention changes the minimum deliverable.', target=target)
    return local


def test_scheduler_completes_exactly_one_successor_and_keeps_receipts(e, monkeypatch):
    root, project, scope, _, posted = setup(e)
    trace, done = [], Event()
    inner = reviewer(trace)
    def local(role, ticket, packet):
        result = inner(role, ticket, packet)
        if role == 'lead' and packet.get('stage') == 'targeted_review':
            done.set()
        return result
    monkeypatch.setattr(inbox.api, 'WORKSPACE_ROOT', root)
    async def run():
        async with worker.lifespan(SimpleNamespace(state=SimpleNamespace(local_team_reviewer=local))):
            assert await asyncio.to_thread(done.wait, 8)
    asyncio.run(run())
    assert [r for r,_ in trace] == ['method','lead','method','lead'] and len(set(trace)) == 4
    row, = inbox.status(root, project, True)
    assert row['wake'] == posted['wake']
    s = row['local_lead']['successor']
    assert s['state'] == 'returned' and s['parent'] == row['local_lead']['receipt']
    assert s['next_step'] == 'limited_delivery' and s['receipt'] != s['specialist_receipt']
    assert s['decision'] != scope['expected_decision'] and 'observed day' not in str(s)
    assert s['final_evidence_version'] != s['evidence_version']
    assert not inbox.consume_wake(root, local_review=local)
    with e.ws.connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_starts', 'model_receipts'):
            assert db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] == 0


def test_old_consent_proposes_but_cannot_authorize_successor(e):
    root, project, scope, body, posted = setup(e, 0)
    trace = []
    assert inbox.consume_wake(root, local_review=reviewer(trace))
    assert not inbox.consume_wake(root, local_review=reviewer(trace))
    s = inbox.status(root, project, True)[0]['local_lead']['successor']
    assert s['state'] == 'proposed' and s['round_limit'] == 0 and len(trace) == 2
    assert inbox.submit(root, project, inbox.Supplement(**body))['wake'] == posted['wake']
    with pytest.raises(ValueError, match='consent differs'):
        inbox.submit(root, project, inbox.Supplement(**body, local_successor_rounds=1))
    for invalid in (2, -1, True, '1'):
        with pytest.raises(ValueError):
            inbox.Supplement(**body, local_successor_rounds=invalid)


@pytest.mark.parametrize("step", ["ask_user", "wait_material", "limited_delivery"])
def test_terminal_successor_projects_only_the_bound_pause_condition(e, step):
    root, project, _, _, _ = setup(e)
    trace = []
    inner = reviewer(trace)

    def local(role, ticket, packet):
        reply = inner(role, ticket, packet)
        if role == "lead" and packet.get("stage") == "targeted_review":
            reply.update(next_step=step, reason="Private rationale must not be projected.")
            if step != "limited_delivery":
                reply["condition"] = "Provide the calendar definition for the missing sessions."
        return reply

    for _ in range(3):
        assert inbox.consume_wake(root, local_review=local)
    assert not inbox.consume_wake(root, local_review=local)
    row, = inbox.status(root, project, True)
    s = row["local_lead"]["successor"]
    assert s["next_step"] == step and s["wake_state"] == "returned"
    if step == "limited_delivery":
        assert "condition" not in s
    else:
        assert s["condition"] == "Provide the calendar definition for the missing sessions."
    assert "Private rationale" not in str(row)
    assert len(trace) == 4


@pytest.mark.parametrize('case', ['equivalent','reword','foreign_quote','no_check'])
def test_non_material_or_unbound_does_not_dispatch(e, case):
    root, project, scope, _, _ = setup(e)
    trace = []
    assert inbox.consume_wake(root, local_review=reviewer(trace, case))
    assert not inbox.consume_wake(root, local_review=reviewer(trace, case))
    assert len(trace) == 2
    s = inbox.status(root, project, True)[0]['local_lead'].get('successor')
    if case in ('equivalent', 'reword'):
        assert s['state'] == 'held' and s['reason'] == 'no_progress'
    else:
        assert s is None


@pytest.mark.parametrize('case', ['lost','foreign','race'])
def test_reopen_and_duplicate_ticks_never_replay_claim(e, case):
    root, project, _, _, _ = setup(e)
    trace = []
    tick = lambda: inbox.consume_wake(root, local_review=reviewer(trace, case))
    assert tick()
    if case == 'lost':
        with pytest.raises(TimeoutError):
            tick()
    else:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _:tick(), range(2)))
        tick()
    assert not tick()
    s = inbox.status(root, project, True)[0]['local_lead']['successor']
    assert s['state'] == {'lost':'branch_claimed', 'foreign':'blocked', 'race':'returned'}[case]
    assert len(trace) == len(set(ticket for _,ticket in trace))


def test_parent_scope_changed_before_successor_claim(e):
    root, project, _, _, posted = setup(e)
    trace = []
    assert inbox.consume_wake(root, local_review=reviewer(trace))
    with e.ws.connection() as db:
        row = db.execute('SELECT document FROM flow_sessions WHERE project_id=?', (project,)).fetchone()
        session = json.loads(row[0])
        session['epoch'] += 1
        db.execute('UPDATE flow_sessions SET document=? WHERE project_id=?', (json.dumps(session), project))
    assert inbox.consume_wake(root, local_review=reviewer(trace))
    assert not inbox.consume_wake(root, local_review=reviewer(trace))
    assert len(trace) == 2 and inbox.status(root, project, True) == []
    assert inbox._read(root, 'wake=?', (posted['wake'],))[0]['state'] == 'blocked'


def test_http_form_freezes_one_local_pair_and_get_does_not_advance(e, monkeypatch):
    root, _, _, request, body = form(e, monkeypatch, 'ask_user')
    body.update(allow_local_lead=True, local_successor_rounds=1)
    assert request('POST', body | dict(local_successor_rounds=2)).status_code == 422
    posted = request('POST', body)
    assert posted.status_code == 202 and posted.json()['local_successor_rounds'] == 1
    assert request('POST', body | dict(local_successor_rounds=0)).status_code == 409
    body_quote = body['material']['value']
    trace = []
    inner = reviewer(trace)
    def local(role, ticket, packet):
        reply = inner(role, ticket, packet)
        if 'target' in reply:
            reply['target']['supplement_quote'] = body_quote
        return reply
    assert inbox.consume_wake(root, local_review=local)
    for _ in range(2):
        lead = request('GET').json()[0]['local_lead']
        assert lead['successor']['state'] == 'proposed' and lead['successor']['round_limit'] == 1
    assert len(trace) == 2
