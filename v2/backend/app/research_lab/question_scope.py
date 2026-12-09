"""Read-only, pre-method scope draft. Supplemental field roles are reviewed inputs."""
from typing import Literal

from pydantic import Field, model_validator

from .planning import Contract, seal
from .understanding_v2 import Context, PriceReturn, Slot, parse_proposal, proposal_targets, evidence_for


Role = Literal['main_period', 'background_window', 'result_window', 'observation_unit', 'minimum_delivery']
ROLES = ('main_period', 'background_window', 'result_window', 'observation_unit', 'minimum_delivery')


class Detail(Slot[str]):
    rationale: str = ''

    @model_validator(mode='after')
    def check_detail(self):
        if self.origin == 'unresolved':
            raise ValueError('omit unknown details')
        if not self.value or not self.value.strip():
            raise ValueError('missing scope value')
        if self.origin == 'suggested' and not self.rationale.strip():
            raise ValueError('suggestions need a rationale')
        # New explicit details are excerpts. Normalisation goes in a separate suggestion.
        if self.origin == 'user_explicit' and not any(self.value == e.quote for e in self.evidence):
            raise ValueError('explicit scope detail must quote its user turn')
        return self


class Ambiguity(Contract):
    target: Role
    impact: Literal['direction', 'observation_unit', 'minimum_delivery', 'optional_detail']
    question: str = Field(min_length=1)
    difference: str = Field(min_length=1)


class Supplement(Contract):
    binding: str
    details: dict[Role, list[Detail]] = Field(default_factory=dict)
    ambiguities: list[Ambiguity] = Field(default_factory=list)


def scope_binding(context, understanding=None):
    return seal(dict(context=Context.model_validate(context).model_dump(), understanding=understanding))


def draft(context, supplement, understanding=None):
    """Never selects a method. A current validated understanding is optional."""
    c = Context.model_validate(context)
    s = Supplement.model_validate(supplement)
    turns = {t.turn_id: t.text for t in c.turns}
    if len(turns) != len(c.turns) or s.binding != scope_binding(context, understanding):
        raise ValueError('scope source changed')

    def check(evidence):
        if any(e.turn_id not in turns or e.quote not in turns[e.turn_id] for e in evidence):
            raise ValueError('scope evidence not in user turn')

    fields = {}
    for role in ROLES:
        rows = s.details.get(role, [])
        for row in rows:
            check(row.evidence)
        fields[role] = [row.model_dump() for row in rows]
    p = parse_proposal(understanding) if understanding is not None else None
    if p:
        if p.original_text != c.turns[0].text:
            raise ValueError('original question changed')
        for target in proposal_targets(p):
            ev = evidence_for(p, target)
            check(ev)
            if target in c.required_turns and not any(e.turn_id == c.required_turns[target] for e in ev):
                raise ValueError('understanding needs current user evidence')
        outcome = getattr(p, 'outcome', None)
        if outcome and isinstance(outcome.value, PriceReturn):
            # The existing contract owns this definition, including its origin and evidence.
            fields['result_window'].insert(0, dict(source='outcome', **outcome.model_dump()))
    for role in fields:
        if not fields[role]:
            fields[role] = [dict(value=None, origin='unresolved', evidence=[])]
    ask = next((a.model_dump() for a in s.ambiguities if a.impact != 'optional_detail'), None)
    return dict(binding=s.binding, original_text=c.turns[0].text,
                narrative=p.narrative.model_dump() if p else None,
                definitions={k:getattr(p,k).model_dump() for k in ('population','metric','signal','decision_time','outcome')
                             if p and hasattr(p,k)}, scope=fields, clarification=ask)
