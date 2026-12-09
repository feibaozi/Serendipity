"""Read-only research handoff and bounded next-action assessment."""
from typing import Literal

from pydantic import Field, model_validator

from ..admission import ASSOCIATION, DESCRIPTION
from ..dialogue import read_dialogue
from ..planning import Contract, seal
from ..run_results import read_result


class Action(Contract):
    kind: Literal['review_evidence', 'new_experiment', 'clarify']
    target_question: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=1000)
    decision_use: str = Field(min_length=1, max_length=1000)
    evidence_view: Literal['stock_event_groups', 'stock_volume_distribution'] | None = None
    method_id: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode='after')
    def check_target(self):
        if not all(s.strip() for s in (self.target_question, self.reason, self.decision_use)):
            raise ValueError('action rationale required')
        if self.kind == 'review_evidence':
            if self.evidence_view is None or self.method_id is not None:
                raise ValueError('review requires only an evidence view')
        elif self.kind == 'new_experiment' and (self.method_id is None or self.evidence_view is not None):
            raise ValueError('experiment requires only a method')
        elif self.kind == 'clarify' and (self.method_id is not None or self.evidence_view is not None):
            raise ValueError('clarification cannot bind a method or evidence view')
        return self


def read_handoff(root, project, approval_id):
    detail = read_result(root, project, approval_id)
    question = read_dialogue(root, project)['original_text']
    bundle, result = detail['bundle'], detail['result']
    scope = detail['dataset']
    evidence = dict(validation_status=bundle['validation_status'])
    if scope['method'] == DESCRIPTION:
        evidence.update(existing_view='stock_volume_distribution',
                        sample_count=result['observation_count'], statistics=result['statistics'],
                        coverage=result['coverage'], refs=['result.json#/statistics', 'result.json#/coverage'])
        unanswered = ['future_returns', 'stable_pattern', 'causality']
    elif scope['method'] == ASSOCIATION:
        evidence.update(existing_view='stock_event_groups', sample_count=result['sample_count'],
                        groups=result['groups'], findings=bundle['findings'],
                        refs=['result.json#/groups', 'result.json#/difference_pct', 'result.json#/interval_pct'])
        unanswered = ['between_stock_inference', 'independent_validation', 'causality']
    else:
        raise ValueError('unsupported handoff method')
    provenance = detail['provenance']
    handoff = dict(schema_version='research_result_handoff_v1', original_question=question, scope=scope,
                   conclusion_type=bundle['conclusion_type'], summary=bundle['summary'],
                   limitations=bundle['limitations'], unanswered=unanswered, evidence=evidence,
                   provenance={k: provenance[k] for k in (
                       'project_id', 'plan_hash', 'attempt_id', 'fingerprint', 'source_hash',
                       'snapshot_sha256', 'execution_code_ref', 'artifacts')})
    return dict(handoff, handoff_hash=seal(handoff))


def assess(handoff, proposals, *, reviewed_views=()):
    """Evaluate typed proposals, without dispatching even the eligible read-only action."""
    if len(proposals) > 2:
        raise ValueError('at most two action proposals')
    seen_views = set(reviewed_views)
    actions = []
    selected = clarification = None
    for proposal in proposals:
        blockers = []
        if proposal.kind == 'review_evidence':
            if proposal.evidence_view != handoff['evidence']['existing_view']:
                blockers.append('evidence_view_unavailable')
            elif proposal.evidence_view in seen_views:
                blockers.append('duplicate_action')
            else:
                seen_views.add(proposal.evidence_view)
        elif proposal.kind == 'clarify':
            blockers.append('user_input_required')
            if clarification is None:
                clarification = len(actions)
        else:
            if proposal.method_id not in (ASSOCIATION, DESCRIPTION):
                blockers.append('method_not_supported')
            blockers.extend(('new_plan_required', 'no_compute_budget'))
        if selected is None and not blockers:
            selected = len(actions)
        actions.append(dict(proposal=proposal.model_dump(), can_propose=True,
                            can_execute=not blockers, authorized_to_execute=False, blockers=blockers))
    decision = ('review_existing_evidence' if selected is not None else
                'ask_user' if clarification is not None else
                'stop_no_eligible_actions' if actions else 'stop_no_proposals')
    return dict(schema_version='research_next_action_assessment_v1', handoff_hash=handoff['handoff_hash'],
                decision=decision, selected_index=selected if selected is not None else clarification,
                actions=actions, compute_attempt_budget=0,
                external_payloads_allowed=False)


def read_round(root, project, approval_id):
    handoff = read_handoff(root, project, approval_id)
    evidence = handoff['evidence']
    proposals = []
    if handoff['conclusion_type'] == 'insufficient_conditions':
        proposals.append(Action(kind='clarify',
            target_question='是否有可登记的补充资料，或者希望把问题缩小到现有资料可以回答的范围？',
            reason='原运行的条件不足，不能用同样的证据给出更强结论。',
            decision_use='没有新增资料且不缩小问题时，保留条件不足的结论并停止。'))
    elif evidence['existing_view'] == 'stock_event_groups':
        proposals.append(Action(kind='review_evidence', evidence_view='stock_event_groups',
            target_question='总体差异是否掩盖了个股之间的不同表现？',
            reason='既有报告保存了分股事件组与对照组的数量和均值。',
            decision_use='先查看分组覆盖和均值；只记录探索线索，不据此认定组间差异或启动新实验。'))
    from .action_history import summary, action_key
    handled = {e['action_key'] for e in summary(root, project, approval_id)
               if e['status'] in ('completed','not_adopted')}
    reviewed_views = [p.evidence_view for p in proposals if p.kind=='review_evidence'
        and action_key(dict(handoff_hash=handoff['handoff_hash']),p.model_dump()) in handled]
    assessment = assess(handoff, proposals, reviewed_views=reviewed_views)
    return dict(assessment, attempt_id=handoff['provenance']['attempt_id'],
                evidence_refs=evidence['refs'] if assessment['decision'] == 'review_existing_evidence' else [])
