"""Retired controllers may read paid receipts but cannot schedule new calls."""
from types import SimpleNamespace

import pytest

from app.api import research_team_round as rounds
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_team_task_material_scope import initial_owner, lead_start, env


def test_missing_sdk_blocks_before_any_ordinary_method_call_or_checkpoint(tmp_path):
    calls = []
    provider = SimpleNamespace(role=lambda *a: calls.append(a))
    with pytest.raises(PlatformExecutionBlocked) as blocked:
        rounds._run_method_sdk(tmp_path, 'project', 'version', provider, {})
    assert blocked.value.code == 'role_preflight_invalid'
    assert calls == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('status,expected', [('rejected', []), ('claimed', ['case'])])
def test_legacy_coordination_discovery_exposes_only_already_claimed_receipts(monkeypatch, status, expected):
    state = dict(tasks={'task': dict(state='awaiting_coordination',coordination_case='case')},
        coordinations={'case': dict(rejected=dict(claim_binding='original'),decision=None,
                                  request=dict(task_id='task'))})
    monkeypatch.setattr(rounds.team_rejection, 'replay', lambda *a: dict(status=status))
    assert [case for case, family in rounds._coordination_repairs(None,'v',state)] == expected


@pytest.mark.parametrize('repair,available', [(False, True), (True, True), (True, False)])
def test_legacy_coordination_intake_reads_original_paid_claim_only(monkeypatch, repair, available):
    claim = dict(binding='original',case_id='case')
    repaired = dict(binding='original-repair')
    record = dict(owner_start=None, claim=claim, status='rejected' if repair else 'claimed')
    monkeypatch.setattr(rounds.team_coordination, 'pending', lambda *a: ['case'])
    monkeypatch.setattr(rounds.team_coordination, 'replay', lambda *a: record)
    monkeypatch.setattr(rounds.team_rejection, 'replay', lambda *a:
        dict(status='claimed', claim=repaired, claim_ticket='original-repair-ticket'))
    calls, received = [], []
    raw = dict(original_paid_value=True) if available else None
    def known(packet, ticket):
        calls.append((packet,ticket))
        return raw
    provider = SimpleNamespace(known_coordination=known, known_coordination_repair=known)
    intake = '_receive_coordination_repair' if repair else '_receive_coordination'
    monkeypatch.setattr(rounds, intake, lambda db, root, p, v, packet, value: received.append((packet,value)))
    result = rounds._receive_known_coordination_receipt(SimpleNamespace(commit=lambda: None), None, 'p', 'v', provider)
    assert result is available
    if repair:
        assert calls == [(repaired,'original-repair-ticket')]
    else:
        from app.api.research_role_transport import coordination_ticket
        assert calls == [(claim,coordination_ticket('p','v',claim))]
    assert received == ([(repaired if repair else claim, raw)] if available else [])


def test_dispatched_primary_method_without_sdk_never_uses_ordinary_role(initial_owner):
    from contextlib import closing
    import sqlite3
    from test_team_lead_owner_transport import accept
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Synthetic task.',
        minimum_delivery='Scoped method evidence.', assignments=[dict(task_ref='method',role='method',
            goal='Inspect controlled tools.',completion_criteria='Explain scope.',refs=sorted(s['packet']['materials']),
            depends_on=[],method_delivery='candidate')])) )
    with closing(sqlite3.connect(s['path'])) as db,db:
        task, = rounds.team_dispatch.status(db,s['version'])['tasks'].values()
        packet = rounds.team_dispatch.dispatch(db,s['version'],task['task_id'])
    class WithoutSDK:
        method_harness_call = None
        def __init__(self): self.ordinary_calls = []
        def __getattr__(self, name): return getattr(s['provider'],name)
        def role(self,*args):
            self.ordinary_calls.append(args)
            raise AssertionError('method may never fall back to the ordinary role loop')
    provider = WithoutSDK()
    before = list(s['calls'])
    result = rounds.begin(s['root'],s['project'],s['version'],provider,resume_existing=True)
    assert result['execution_errors'][task['task_id']]['code'] == 'role_preflight_invalid'
    assert provider.ordinary_calls == [] and s['calls'] == before
    with closing(sqlite3.connect(s['path'])) as db:
        current = rounds.team_dispatch.status(db,s['version'])['tasks'][task['task_id']]
        assert current['state'] == 'dispatched' and current['binding'] == packet['binding']
