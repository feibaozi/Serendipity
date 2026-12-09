"""Offline scope assessment; never a grant, ledger, scheduler or executor."""
from typing import Literal
from pydantic import Field, model_validator
from ..planning import Contract, seal


class ParameterRange(Contract):
    minimum: float = Field(allow_inf_nan=False)
    maximum: float = Field(allow_inf_nan=False)

    @model_validator(mode='after')
    def ordered(self):
        if self.minimum > self.maximum:
            raise ValueError('parameter range reversed')
        return self


class MethodScope(Contract):
    method_id: Literal['daily_metric_description_v1', 'daily_volume_association_v1']
    parameters: dict[str, ParameterRange]


class ResearchScope(Contract):
    question_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    symbols: list[str] = Field(min_length=1)
    tools: list[Literal['read_evidence', 'ask_user', 'prepare_plan']] = Field(min_length=1)
    methods: list[MethodScope]

    @model_validator(mode='after')
    def unique(self):
        groups = [self.symbols, self.tools, [m.method_id for m in self.methods]]
        if any(len(g) != len(set(g)) for g in groups) or any(not s.strip() for s in self.symbols):
            raise ValueError('scope entries must be nonempty and unique')
        return self


class StepRequest(Contract):
    question_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    symbols: list[str] = Field(min_length=1)
    tool: Literal['read_evidence', 'ask_user', 'prepare_plan']
    method: MethodScope | None = None

    @model_validator(mode='after')
    def shape(self):
        if (self.tool == 'prepare_plan') != (self.method is not None):
            raise ValueError('only plan preparation requires method and parameters')
        if len(self.symbols) != len(set(self.symbols)) or any(not s.strip() for s in self.symbols):
            raise ValueError('invalid population')
        if self.method and any(r.minimum != r.maximum for r in self.method.parameters.values()):
            raise ValueError('step parameters must be resolved values, not search ranges')
        return self


def assess(scope, request, *, expected_scope_hash, budget, round_number,
           method_ready=False, attempt_state='none', parameters_pending=False):
    """Budget is the existing chain projection, not a new allocation.

    A recovered pending/unknown attempt must be inspected, never resubmitted.
    Even an eligible request only opens an existing human review destination.
    """
    scope = ResearchScope.model_validate(scope)
    request = StepRequest.model_validate(request)
    if parameters_pending and (request.tool != 'prepare_plan' or request.method.parameters):
        raise ValueError('pending parameters require an empty plan-preparation request')
    if type(round_number) is not int or round_number < 1:
        raise ValueError('explicit positive round required')
    if attempt_state not in {'none', 'pending', 'unknown', 'failed', 'cancelled', 'succeeded'}:
        raise ValueError('unknown attempt state')
    scope_hash = seal(scope.model_dump())
    blockers = []
    if scope_hash != expected_scope_hash:
        blockers.append('scope_review_changed')
    for key in ('question_hash', 'source_hash'):
        if getattr(scope, key) != getattr(request, key):
            blockers.append(key + '_changed')
    if not set(request.symbols) <= set(scope.symbols):
        blockers.append('population_out_of_scope')
    if request.tool not in scope.tools:
        blockers.append('tool_out_of_scope')
    if request.method:
        allowed = next((m for m in scope.methods if m.method_id == request.method.method_id), None)
        if allowed is None:
            blockers.append('method_out_of_scope')
        elif not parameters_pending and set(allowed.parameters) != set(request.method.parameters):
            blockers.append('parameter_set_changed')
        elif not parameters_pending and any(not (allowed.parameters[k].minimum <= v.minimum <= allowed.parameters[k].maximum)
                 for k, v in request.method.parameters.items()):
            blockers.append('parameter_out_of_scope')
        if not method_ready:
            blockers.append('method_not_ready')
        if budget['state'] != 'active':
            blockers.append('chain_' + budget['state'])
        if budget['unknown']:
            blockers.append('unknown_consumption')
        if budget['remaining'].get('compute_attempts', 0) < 1:
            blockers.append('no_compute_capacity')
        round_limit = budget['limits']['rounds']
        if round_limit is not None and round_number > round_limit:
            blockers.append('round_out_of_scope')
        # Reuse of an already charged round is not another round allocation.
        if round_limit is not None and round_number not in budget['used_rounds'] and budget['remaining'].get('rounds', 0) < 1:
            blockers.append('no_round_capacity')
    destination = {'read_evidence': 'existing_result', 'ask_user': 'manual_dialogue',
                   'prepare_plan': 'candidate_review'}[request.tool]
    if blockers:
        state = 'blocked'
    elif attempt_state != 'none':
        state = 'inspect_existing_attempt'
        destination = 'existing_run'
    else:
        state = 'await_user_choice'
    result = dict(schema_version='bounded_research_scope_v1', scope_hash=scope_hash,
                  request_hash=seal(request.model_dump()), round_number=round_number,
                  state=state, blockers=blockers, destination=None if blockers else destination,
                  can_handoff=state == 'await_user_choice',
                  parameters_pending=parameters_pending,
                  required_confirmations=['source_and_parameters', 'new_plan', 'human_approval', 'explicit_start']
                      if request.tool == 'prepare_plan' else ['explicit_handoff'],
                  authorized_to_execute=False, automatic_next_round=False, external_allowed=False,
                  ledger_changed=False, research_problem_solved=False)
    return dict(result, decision_hash=seal(result))
