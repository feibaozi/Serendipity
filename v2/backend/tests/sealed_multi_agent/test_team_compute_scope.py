from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.research_lab.execution import DESCRIPTION_FIXED, FIXED
from app.research_lab.flow_v2 import execution_budget
from app.research_lab.planning import seal
from app.research_lab.team_compute_scope import InitialComputeScope


def rehash(plan):
    plan['plan_hash'] = seal({k: v for k, v in plan.items() if k != 'plan_hash'})


@pytest.fixture
def case():
    question = 'Describe A volume'
    method = DESCRIPTION_FIXED['method']
    scope = dict(question_hash=seal(question), source_hash=seal('source'), symbols=['A'],
                 tools=['prepare_plan'], methods=[dict(method_id=method, parameters={
                     'lookback_sessions': dict(minimum=18, maximum=20)})])
    limits = dict(rounds=2, compute_attempts=1)
    chain = dict(chain_id='chain', member_binding=seal('member'), limits_hash=seal(limits),
                 expires_at=2000000000, mode='local')
    resources = execution_budget()
    guard = InitialComputeScope(project_id='p', epoch=1, scope=scope,
                                chain_binding=chain, execution_budget=resources)
    spec = dict(DESCRIPTION_FIXED, symbols=['A'], availability='retrospective',
                calendar=[f'2026-01-{day:02}' for day in range(1, 22)])
    plan = dict(project_id='p', epoch=1, status='ready_for_confirmation', blockers=[],
                source_hash=scope['source_hash'], method_binding=method, execution_spec=spec,
                chain_budget_binding=chain, execution_budget=resources)
    rehash(plan)
    budget = dict(chain_id='chain', binding=chain['member_binding'], limits_hash=seal(limits),
                  expires_at=chain['expires_at'], state='active', unknown=False,
                  remaining=limits.copy(), limits=limits, used_rounds=[])
    return guard, dict(current_plan=plan, original_text=question, budget=budget,
                       round_number=1, attempt_state='none')


def test_competing_claims_consume_only_once(case):
    guard, args = case
    target = args['current_plan']['plan_hash']
    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=5)
        try:
            return guard.claim(target, **args)['plan_hash']
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(2) as pool:
        outcomes = [pool.submit(claim) for _ in range(2)]
    assert sorted(f.result() for f in outcomes) == sorted([target, 'scope already consumed'])


@pytest.mark.parametrize('change,reason', [
    ('population', 'population_out_of_scope'), ('question', 'question_hash_changed'),
    ('source', 'source_hash_changed'), ('epoch', 'stale plan'), ('project', 'stale plan'),
    ('old_hash', 'stale plan'), ('tamper', 'stale plan'), ('resource', 'compute budget'),
    ('chain', 'chain binding'), ('external', 'compute budget'), ('blocked', 'plan not ready'),
    ('unknown', 'unknown_consumption'), ('pending', 'inspect existing'),
    ('limit', 'no_compute_capacity'), ('expired', 'chain_expired'),
])
def test_denials(case, change, reason):
    guard, args = case
    plan, budget = args['current_plan'], args['budget']
    original = plan['plan_hash']
    if change == 'population': plan['execution_spec']['symbols'] = ['B']
    elif change == 'question': args['original_text'] += '?'
    elif change == 'source': plan['source_hash'] = seal('other')
    elif change == 'epoch': plan['epoch'] += 1
    elif change == 'project': plan['project_id'] = 'other'
    elif change in ('old_hash', 'tamper'): plan['proposal_id'] = 'replacement'
    elif change == 'resource': plan['execution_budget']['seconds'] += 1
    elif change == 'chain': budget['chain_id'] = 'other'
    elif change == 'external': plan['execution_budget']['external_payloads_allowed'] = True
    elif change == 'blocked': plan['blockers'] = ['unresolved']
    elif change == 'unknown': budget['unknown'] = True
    elif change == 'pending': args['attempt_state'] = 'pending'
    elif change == 'limit': budget['remaining']['compute_attempts'] = 0
    elif change == 'expired': budget['state'] = 'expired'
    if change != 'tamper':
        rehash(plan)
    with pytest.raises(ValueError, match=reason):
        guard.claim(original if change == 'old_hash' else plan['plan_hash'], **args)


def test_rejected_association_threshold_does_not_spend_scope(case):
    _, args = case
    plan = args['current_plan']
    params = dict(lookback_sessions=20, horizon_sessions=5, threshold=1)
    scope = dict(question_hash=seal(args['original_text']), source_hash=plan['source_hash'],
                 symbols=['A'], tools=['prepare_plan'], methods=[dict(method_id=FIXED['method'],
                 parameters={k: dict(minimum=v, maximum=v) for k, v in params.items()})])
    guard = InitialComputeScope(project_id='p', epoch=1, scope=scope,
                                chain_binding=plan['chain_budget_binding'],
                                execution_budget=plan['execution_budget'])
    plan.update(method_binding=FIXED['method'], execution_spec=dict(
        FIXED, symbols=['A'], calendar=[f'2026-01-{d:02}' for d in range(1, 27)],
        availability='retrospective'))
    rehash(plan)
    # Caller-owned policy mutation cannot expand the already captured grant.
    scope['methods'][0]['parameters']['threshold']['maximum'] = 2
    for _ in range(2):
        with pytest.raises(ValueError, match='parameter_out_of_scope'):
            guard.claim(plan['plan_hash'], **args)
