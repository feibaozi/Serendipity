"""Fresh synthetic workspace, fixed compiler evidence, one real local description run."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from threading import Barrier
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pandas as pd
import pytest

from app.research_lab import execution, team_compute_authority as h3
from app.research_lab.admission import DESCRIPTION
from app.research_lab.planning import seal
from test_research_lab_description_plan import proposal, fixed_receipt
from test_research_lab_dialogue_u2 import ROUTE


class SyntheticComputeFixture(h3._IsolatedComputeWorkspace):
    def _write_fixture(self, stream):
        days = pd.bdate_range('2025-01-01', periods=21).strftime('%Y-%m-%d').tolist()
        pd.DataFrame([dict(stock_code='X', trade_date=d, volume=200. if i == 20 else 100.,
                           close=10., adj_factor=1.) for i, d in enumerate(days)]).to_parquet(stream, index=False)
        return dict(symbols=['X'], calendar=days, calendar_basis='Synthetic', semantics=dict(
            source_label='Synthetic', source_basis='Synthetic only', confirmed=True, research_allowed=True,
            volume_unit='lot', adjustment='close_times_factor', available_time='unknown', availability_basis=''))


@pytest.fixture
def fixture_topic(tmp_path):
    fixture = SyntheticComputeFixture(tmp_path/'h3-only', ROUTE)
    flow, dataset = fixture.flow, fixture.dataset
    question = '只描述合成X的量比分布：以此前20日均量为基准，不含当日，做历史回顾，不研究收益。'
    scope = dict(question_hash=seal(question), source_hash=seal(flow._source(dataset).model_dump()),
                 methods=[dict(method_id=DESCRIPTION, parameters={
                     'lookback_sessions': dict(minimum=20, maximum=20)})], symbols=['X'], tools=['prepare_plan'])
    return fixture, question, scope


@pytest.fixture
def scoped(fixture_topic, monkeypatch):
    fixture, question, scope = fixture_topic
    flow = fixture.flow
    forbidden = lambda *a, **kw: pytest.fail('unexpected dispatch or plan approval')
    monkeypatch.setattr(execution, 'execute', forbidden)
    monkeypatch.setattr(flow, 'confirm_plan', forbidden)
    with pytest.raises(PermissionError):
        fixture.create_topic(question, dict(action='execute', scope=scope), confirmed_by='model', ttl_seconds=600)
    project, chain, grant = fixture.create_topic(question, dict(action='execute', scope=scope),
                                                confirmed_by=flow.owner, ttl_seconds=600)
    pid = fixed_receipt(flow, project, proposal(question))
    plan = flow.prepare_plan(project, pid, expected_epoch=0)
    return flow, (project, grant, chain, 1), plan['plan_hash']


def stored(flow):
    with flow.ws.connection(readonly=True) as conn:
        return (conn.execute('SELECT consumed_plan FROM team_compute_grants').fetchone()[0],
                *(conn.execute('SELECT COUNT(*) FROM ' + t).fetchone()[0] for t in
                  ('chain_compute_links', 'flow_v2_starts', 'flow_v2_approvals')))


def test_existing_workspace_cannot_be_enrolled(tmp_path):
    existing = tmp_path/'existing'
    existing.mkdir()
    sentinel = existing/'metadata.sqlite'
    sentinel.write_bytes(b'untouched')
    with pytest.raises(FileExistsError):
        SyntheticComputeFixture(existing, ROUTE)
    assert list(existing.iterdir()) == [sentinel] and sentinel.read_bytes() == b'untouched'


def test_isolated_identity_must_still_match_at_start(scoped):
    flow, args, target = scoped
    with flow.ws.connection() as conn:
        conn.execute("UPDATE h3_fixture SET identity='different'")
    with pytest.raises(ValueError, match='workspace binding'):
        flow._start(*args, scope_plan_hash=target)
    assert stored(flow) == (None, 0, 0, 0)


def test_execute_is_separate_from_plan_scope_and_simulation(fixture_topic, monkeypatch):
    fixture, question, scope = fixture_topic
    flow = fixture.flow
    for consent in (scope, dict(scope=scope, action='prepare_plan')):
        with pytest.raises(ValueError):
            fixture.create_topic(question, consent, confirmed_by=flow.owner, ttl_seconds=600)
    assert scope['tools'] == ['prepare_plan']
    project, chain, grant = h3.create_simulation_topic(flow, question, fixture.dataset, scope,
                                                       confirmed_by=flow.owner, ttl_seconds=600)
    pid = fixed_receipt(flow, project, proposal(question))
    plan = flow.prepare_plan(project, pid, expected_epoch=0)
    monkeypatch.setattr(execution, 'execute', lambda *a, **kw: pytest.fail('simulation cannot execute'))
    with pytest.raises(ValueError, match='grant binding'):
        flow._start(project, grant, chain, 1, scope_plan_hash=plan['plan_hash'])
    assert stored(flow) == (None, 0, 0, 0)


def test_one_real_isolated_product(fixture_topic, monkeypatch):
    fixture, question, scope = fixture_topic
    flow = fixture.flow
    project, chain, grant = fixture.create_topic(question, dict(scope=scope, action='execute'),
                                                 confirmed_by=flow.owner, ttl_seconds=600)
    pid = fixed_receipt(flow, project, proposal(question))
    target = flow.prepare_plan(project, pid, expected_epoch=0)['plan_hash']
    record = flow._start(project, grant, chain, 1, scope_plan_hash=target)
    assert record['status'] == 'succeeded', record
    binding = record['attempt_binding']
    receipt = record['run_receipt']
    assert all(receipt[k] == v for k, v in binding.items())
    run = flow.ws.root/'runs'/binding['attempt_id']
    assert binding['inputs']['snapshot.parquet'] == flow._source(fixture.dataset).sha256
    assert json.loads((run/'resolved.json').read_bytes())['plan_binding']['plan_hash'] == target
    result = json.loads((run/'published'/'result.json').read_bytes())
    assert result['observation_count'] == 1
    assert (run/'published'/'report.html').is_file()
    monkeypatch.setattr(execution, 'execute', lambda *a, **kw: pytest.fail('duplicate computation'))
    assert flow._start(project, grant, chain, 1, scope_plan_hash=target) == record
    assert stored(flow) == (target, 1, 1, 0)


@pytest.mark.parametrize('change', ['source', 'budget', 'stopped_after_reservation'])
def test_changed_inputs_do_not_dispatch(scoped, monkeypatch, change):
    from app.research_lab import chain_budget, flow_v2
    flow, args, target = scoped
    if change == 'stopped_after_reservation':
        check = chain_budget.before_compute
        def stop_then_check(root, chain, project, round_number, **kwargs):
            assert stored(flow) == (target, 1, 1, 0)
            chain_budget.ResearchChain(flow.ws).stop(chain, 'user_stop', 'Synthetic operator stop')
            check(root, chain, project, round_number, **kwargs)
        monkeypatch.setattr(chain_budget, 'before_compute', stop_then_check)
        assert flow._start(*args, scope_plan_hash=target)['status'] == 'failed'
        assert flow._start(*args, scope_plan_hash=target)['status'] == 'failed'
    else:
        if change == 'source':
            source = flow._source(flow.read(args[0])['dataset_id'])
            flow.register_dataset(source.model_copy(update={'volume_unit':'share'}))
        else:
            budget = flow_v2.execution_budget()
            monkeypatch.setattr(flow_v2, 'execution_budget', lambda: dict(budget, seconds=budget['seconds'] + 1))
        with pytest.raises(ValueError):
            flow._start(*args, scope_plan_hash=target)
        assert stored(flow) == (None, 0, 0, 0)


def test_denials_and_atomic_rollback(scoped, monkeypatch):
    flow, args, target = scoped
    project, grant, chain, _ = args
    with pytest.raises(ValueError, match='explicit confirmation missing'):
        flow.start(project, grant, chain_id=chain, round_number=1)
    for bad_args, bad_hash in [(args, 'stale'), ((project,'old-approval',chain,1),target),
                               ((project,grant,chain,2),target)]:
        with pytest.raises(ValueError):
            flow._start(*bad_args, scope_plan_hash=bad_hash)
    with flow.ws.connection() as conn:
        conn.execute("""CREATE TRIGGER reject_start BEFORE INSERT ON flow_v2_starts
                        BEGIN SELECT RAISE(ABORT,'injected start failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match='injected start failure'):
        flow._start(*args, scope_plan_hash=target)
    assert stored(flow) == (None, 0, 0, 0)
    with flow.ws.connection() as conn:
        conn.execute('DROP TRIGGER reject_start')
    monkeypatch.setattr(execution, 'execute', lambda *a, **kw: dict(status='succeeded'))
    assert flow._start(*args, scope_plan_hash=target)['status'] == 'failed'
    assert stored(flow) == (target, 1, 1, 0)


def test_sqlite_race_and_new_process_replay(scoped, monkeypatch):
    flow, args, target = scoped
    # Bypass only the outer file mutex: test the transaction with two actual
    # sqlite writers, not just one winner and a FileExistsError.
    monkeypatch.setattr(flow, '_write', nullcontext)
    sent = []
    def simulate(*a, **kw):
        sent.append(True)
        return dict(status='cancelled')
    monkeypatch.setattr(execution, 'execute', simulate)
    gate = Barrier(2)
    def race():
        gate.wait(timeout=10)
        return flow._start(*args, scope_plan_hash=target)
    with ThreadPoolExecutor(2) as pool:
        records = [pool.submit(race) for _ in range(2)]
    assert all(f.result()['plan_hash'] == target for f in records)
    assert sent == [True] and stored(flow) == (target, 1, 1, 0)
    result = flow._start(*args, scope_plan_hash=target)
    script = """
import json, sys
from app.research_lab import execution, team_compute_authority as h3
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace
def forbidden(*a, **kw): raise SystemExit(9)
execution.execute = forbidden
root, route, args, target = json.loads(sys.stdin.read())
flow = ResearchFlowV2(ResearchWorkspace(root), route)
print(json.dumps(flow._start(*args, scope_plan_hash=target)))
"""
    child = subprocess.run([sys.executable, '-B', '-c', script], cwd=Path(__file__).resolve().parents[1],
                           input=json.dumps([str(flow.ws.root), ROUTE, args, target]), text=True,
                           capture_output=True, timeout=30)
    assert child.returncode == 0, child.stderr
    assert json.loads(child.stdout) == result


@pytest.mark.parametrize('crash', [False, True])
def test_committed_attempt_never_refunded(scoped, monkeypatch, crash):
    flow, args, target = scoped
    def broken(*a, **kw):
        if crash:
            raise SystemExit(3)
        raise RuntimeError('synthetic failure')
    monkeypatch.setattr(execution, 'execute', broken)
    if crash:
        with pytest.raises(SystemExit):
            flow._start(*args, scope_plan_hash=target)
    else:
        assert flow._start(*args, scope_plan_hash=target)['status'] == 'failed'
    monkeypatch.setattr(execution, 'execute', lambda *a, **kw: pytest.fail('duplicate dispatch'))
    assert flow._start(*args, scope_plan_hash=target)['status'] == ('dispatching' if crash else 'failed')
    assert stored(flow) == (target, 1, 1, 0)


def test_unknown_charge_in_ledger_blocks_without_spending(scoped):
    flow, args, target = scoped
    project, _, chain, _ = args
    with flow.ws.connection() as conn:
        grant, key = 'fixed-unreconciled-grant', 'unrelated-request'
        conn.execute('INSERT INTO model_receipts VALUES (?,?,?,?,?,?)',
                     (grant, key, 1, 1, '{}', '{"status":"unknown"}'))
        conn.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)', (chain, grant, key, project, 1))
    with pytest.raises(ValueError, match='unknown_consumption'):
        flow._start(*args, scope_plan_hash=target)
    assert stored(flow) == (None, 0, 0, 0)


def test_hard_exit_after_commit_leaves_inspectable_pending_start(scoped):
    flow, args, target = scoped
    script = """
import json, os, sys
from app.research_lab import execution
from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import ResearchWorkspace
root, route, args, target = json.loads(sys.stdin.read())
execution.execute = lambda *a, **kw: os._exit(23)
ResearchFlowV2(ResearchWorkspace(root), route)._start(*args, scope_plan_hash=target)
"""
    child = subprocess.run([sys.executable, '-B', '-c', script], cwd=Path(__file__).resolve().parents[1],
                           input=json.dumps([str(flow.ws.root), ROUTE, args, target]), text=True,
                           capture_output=True, timeout=30)
    assert child.returncode == 23, child.stderr
    assert stored(flow) == (target, 1, 1, 0)
    with flow.ws.connection(readonly=True) as conn:
        row = conn.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?', (args[1],)).fetchone()
    assert json.loads(row[0])['status'] == 'dispatching'
    # The existing crash-left workspace mutex must not be stolen automatically.
    with pytest.raises(FileExistsError):
        flow._start(*args, scope_plan_hash=target)
