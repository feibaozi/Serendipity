"""Isolated local-compute eligibility. No approval, reservation or dispatch API."""
from threading import Lock

from .execution import ASSOCIATION, validate_spec
from .followup.bounded_scope import ResearchScope, assess
from .planning import seal


class InitialComputeScope:
    """One process-local instance per explicit user opt-in at topic creation.

    Construction is a trusted application operation, never a model tool or a
    conversion from a plan approval. claim's current inputs must be read by
    the coordinator, not supplied by the party requesting the plan hash.
    """

    def __init__(self, *, project_id, epoch, scope, chain_binding, execution_budget):
        self._project = project_id
        self._epoch = epoch
        self._scope = ResearchScope.model_validate(scope).model_dump()
        self._chain_hash = seal(chain_binding)
        self._budget_hash = seal(execution_budget)
        self._lock = Lock()
        self._used = False

    def claim(self, requested_hash, *, current_plan, original_text, budget, round_number, attempt_state):
        """Consume this scope once; even a lost response must not be reissued."""
        with self._lock:
            if self._used:
                raise ValueError('scope already consumed')
            plan = current_plan
            if (plan['plan_hash'] != requested_hash
                    or requested_hash != seal({k: v for k, v in plan.items() if k != 'plan_hash'})
                    or plan['project_id'] != self._project or plan['epoch'] != self._epoch):
                raise ValueError('stale plan or topic')
            if plan['status'] != 'ready_for_confirmation' or plan['blockers']:
                raise ValueError('plan not ready')
            chain = plan['chain_budget_binding']
            if (seal(chain) != self._chain_hash or not chain['chain_id']
                    or chain['chain_id'] != budget['chain_id']
                    or chain['member_binding'] != budget['binding']
                    or chain['limits_hash'] != budget['limits_hash']
                    or chain['expires_at'] != budget['expires_at']):
                raise ValueError('chain binding changed')
            limits = plan['execution_budget']
            if (seal(limits) != self._budget_hash or limits['external_payloads_allowed'] is not False
                    or limits['model_calls_allowed'] != 0 or limits['max_attempts'] != 1):
                raise ValueError('outside local compute budget')
            spec = plan['execution_spec']
            validate_spec(spec)
            if plan['method_binding'] != spec['method']:
                raise ValueError('method binding changed')
            params = {'lookback_sessions': spec['lookback']}
            if spec['method'] == ASSOCIATION:
                params.update(threshold=spec['threshold'], horizon_sessions=spec['horizon'])
            request = dict(question_hash=seal(original_text), source_hash=plan['source_hash'],
                           symbols=spec['symbols'], tool='prepare_plan',
                           method=dict(method_id=spec['method'], parameters={
                               k: dict(minimum=v, maximum=v) for k, v in params.items()}))
            decision = assess(self._scope, request, expected_scope_hash=seal(self._scope),
                              budget=budget, round_number=round_number, method_ready=True,
                              attempt_state=attempt_state)
            if budget['unknown'] is not False or not decision['can_handoff']:
                raise ValueError(','.join(decision['blockers']) or 'inspect existing usage or attempt')
            self._used = True
            return dict(project_id=self._project, epoch=self._epoch, plan_hash=requested_hash,
                        scope_hash=decision['scope_hash'], round_number=round_number,
                        chain_id=chain['chain_id'])
