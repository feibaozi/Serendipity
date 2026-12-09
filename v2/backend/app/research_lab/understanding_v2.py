"""Isolated typed understanding compiler. No model, DB, approval or execution I/O."""
from datetime import date
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import Field, model_validator, TypeAdapter

from .execution import FIXED, DESCRIPTION_FIXED, validate_spec
from .admission import calendar_ready, ASSOCIATION, DESCRIPTION
from .planning import Contract, seal

SCHEMA_VERSION = 'understanding_v2'
COMPILER_POLICY = 'sourced_research_intent_v1'
METHOD_ID = FIXED['method']
TARGETS = ('population', 'signal', 'outcome', 'decision_time')
INTENT_TARGETS = ('narrative.purpose', 'narrative.requested_mode')
BUSINESS_TARGETS = TARGETS + ('metric',) + INTENT_TARGETS
METHOD_DEFAULTS = dict(block_days=FIXED['block_days'], bootstrap=FIXED['bootstrap'], seed=FIXED['seed'],
    interval='shared_date_moving_block_percentile_95', min_valid_draws=900,
    missing_policy='exclude_incomplete_window_no_shift',
    effect_statistic='equal_weight_event_control_mean_difference')


class Evidence(Contract):
    turn_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)


T = TypeVar('T')


class Slot(Contract, Generic[T]):
    origin: Literal['user_explicit', 'suggested', 'unresolved']
    value: T | None
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode='after')
    def check_origin(self):
        if self.origin == 'user_explicit' and (self.value is None or not self.evidence):
            raise ValueError('explicit value needs evidence')
        if self.origin == 'unresolved' and self.value is not None:
            raise ValueError('unresolved value must be null')
        return self


class VolumeRatio(Contract):
    kind: Literal['volume_ratio']
    lookback_sessions: int = Field(gt=0)
    baseline_stat: Literal['mean','median']
    exclude_current: bool
    comparison: Literal['greater_or_equal','greater','equal','less']
    threshold: float = Field(gt=0, allow_inf_nan=False)


class PriceReturn(Contract):
    kind: Literal['price_return']
    price_basis: Literal['adjusted_close','raw_close','open']
    anchor: Literal['signal_close','next_open','previous_close']
    horizon_sessions: int = Field(gt=0)
    benchmark: str | None


class OtherDefinition(Contract):
    kind: Literal['other']
    description: str = Field(min_length=1, max_length=1000)


class Narrative(Contract):
    question: str = Field(min_length=1, max_length=2000)
    purpose: Literal['description','association','prediction','trading','causal','unresolved']
    requested_mode: Literal['retrospective','historical_prediction','unresolved']
    evidence: dict[Literal['purpose','requested_mode'], list[Evidence]]
    mechanism_hypothesis: str = ''
    alternative_explanations: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def check_intent_sources(self):
        if set(self.evidence) != {'purpose','requested_mode'}:
            raise ValueError('both intent evidence keys required')
        for key in self.evidence:
            if (getattr(self,key)=='unresolved') != (not self.evidence[key]):
                raise ValueError('known intent needs evidence; unresolved intent cannot claim evidence')
        return self


class Issue(Contract):
    target: Literal['population','signal','outcome','decision_time','metric','narrative.purpose','narrative.requested_mode','data.availability','data.fields',
                    'method.interval','method.missing_policy','extension.event_filter','presentation.language']
    question: str = Field(min_length=1, max_length=1000)


class ProposalV2(Contract):
    schema_version: Literal['understanding_v2']
    original_text: str = Field(min_length=1, max_length=12000)
    minimum_delivery: str | None = Field(default=None, min_length=1, max_length=2000,
        description='Natural-language minimum-deliverable suggestion for user review; null when unknown. This field records no confirmation or execution approval.')
    narrative: Narrative
    population: Slot[list[str]]
    signal: Slot[Annotated[VolumeRatio | OtherDefinition, Field(discriminator='kind')]]
    outcome: Slot[Annotated[PriceReturn | OtherDefinition, Field(discriminator='kind')]]
    decision_time: Slot[str]
    method_candidate: str | None
    issues: list[Issue] = Field(default_factory=list, max_length=20)


class VolumeMetric(Contract):
    kind: Literal['volume_metric']
    lookback_sessions: int = Field(gt=0)
    baseline_stat: Literal['mean','median']
    exclude_current: bool


class DescriptionNarrative(Narrative):
    purpose: Literal['description','unresolved']


class DescriptionProposal(Contract):
    schema_version: Literal['understanding_v2']
    original_text: str = Field(min_length=1,max_length=12000)
    minimum_delivery: str | None = Field(default=None, min_length=1, max_length=2000,
        description='Natural-language minimum-deliverable suggestion for user review; null when unknown. This field records no confirmation or execution approval.')
    narrative: DescriptionNarrative
    population: Slot[list[str]]
    metric: Slot[Annotated[VolumeMetric | OtherDefinition,Field(discriminator='kind')]]
    method_candidate: str | None
    issues: list[Issue] = Field(default_factory=list,max_length=20)


PROPOSAL_SCHEMA=TypeAdapter(ProposalV2 | DescriptionProposal)


def parse_proposal(value):
    return DescriptionProposal.model_validate(value) if 'metric' in value else ProposalV2.model_validate(value)


def proposal_targets(proposal):
    return ('population','metric')+INTENT_TARGETS if isinstance(proposal,DescriptionProposal) else TARGETS+INTENT_TARGETS


class Turn(Contract):
    turn_id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class Context(Contract):
    """Server-supplied user turns and explicit reply-to targets, not model declarations."""
    turns: list[Turn] = Field(min_length=1)
    required_turns: dict[Literal['population','signal','outcome','decision_time','metric','narrative.purpose','narrative.requested_mode'], str]
    epoch: int = Field(ge=0)


class DataFacts(Contract):
    """Trusted local data-tool output. Not part of the model output schema."""
    dataset_id: str
    version: str
    research_allowed: bool
    fields: list[str]
    numeric_fields: list[str]
    calendar: list[str]
    symbols: list[str]
    available_time: Literal['source_verified','rule_inferred','unknown']
    adjustment_verified: bool
    quality_ready: bool | None


def method_contract(method_id=ASSOCIATION):
    if method_id==DESCRIPTION:
        return dict(method_id=DESCRIPTION,purpose='description',mode='retrospective',required_slots=['population','metric'],
            supported_metric=dict(kind='volume_metric',lookback_sessions=20,baseline_stat='mean',exclude_current=True),
            defaults=dict(quantile_interpolation='linear',sample_policy='ratio_only',missing_policy='exclude_incomplete_volume_window_no_shift'),
            required_fields=['stock_code','trade_date','volume'])
    if method_id!=ASSOCIATION:raise ValueError('unknown method')
    return dict(method_id=METHOD_ID, purpose='association', mode='retrospective',
        required_slots=list(TARGETS),
        supported_signal=VolumeRatio(kind='volume_ratio',lookback_sessions=FIXED['lookback'],baseline_stat='mean',
            exclude_current=True,comparison='greater_or_equal',threshold=float(FIXED['threshold'])).model_dump(),
        supported_outcome=PriceReturn(kind='price_return',price_basis='adjusted_close',anchor='signal_close',
            horizon_sessions=FIXED['horizon'],benchmark=None).model_dump(),
        decision_time='after_close', defaults=dict(METHOD_DEFAULTS),
        required_fields=['stock_code','trade_date','volume','close','adj_factor'])


def evidence_for(proposal, target):
    if target in INTENT_TARGETS:
        return proposal.narrative.evidence[target.split('.')[1]]
    return getattr(proposal,target).evidence


def compile_proposal(proposal, context, data, *, adopted_design=False):
    p = parse_proposal(proposal)
    if isinstance(p,DescriptionProposal):return compile_description(p,context,data,adopted_design=adopted_design)
    c = Context.model_validate(context)
    d = DataFacts.model_validate(data)
    turns = {t.turn_id:t.text for t in c.turns}
    if len(turns) != len(c.turns): raise ValueError('duplicate turn id')
    if p.original_text != c.turns[0].text: raise ValueError('original text mismatch')
    if any(t not in turns for t in c.required_turns.values()): raise ValueError('unknown required evidence turn')
    registry = method_contract()
    blockers=[]; warnings=[]; questions=[]; values={}
    current_questions = {
        target: list(dict.fromkeys(i.question for i in p.issues if i.target == target))
        for target in BUSINESS_TARGETS
    }

    def block(layer, code, target):
        blockers.append(dict(layer=layer,code=code,target=target))

    for target in TARGETS:
        slot=getattr(p,target)
        for e in slot.evidence:
            if e.turn_id not in turns or e.quote not in turns[e.turn_id]:
                raise ValueError('evidence missing or fabricated')
        fresh = target not in c.required_turns or any(e.turn_id==c.required_turns[target] for e in slot.evidence)
        chosen = slot.origin=='user_explicit' or (adopted_design and slot.origin=='suggested' and bool(slot.evidence) and slot.value is not None)
        if not chosen or not fresh:
            block('semantic','missing_or_stale_user_definition',target)
            pending = current_questions[target] or ['请明确或确认该业务定义：'+target]
        else:
            values[target]=slot.value.model_dump() if isinstance(slot.value,Contract) else slot.value
            pending = current_questions[target]
            if pending:
                # A sourced candidate does not resolve a question in this same proposal.
                block('semantic','current_business_question_unresolved',target)
        questions.extend(dict(target=target,question=question) for question in pending)
    if 'population' in values and (not values['population'] or len(set(values['population']))!=len(values['population'])):
        block('semantic','invalid_population','population')
    for target in INTENT_TARGETS:
        key=target.split('.')[1]
        evidence=evidence_for(p,target)
        for e in evidence:
            if e.turn_id not in turns or e.quote not in turns[e.turn_id]:
                raise ValueError('intent evidence missing or fabricated')
        value=getattr(p.narrative,key)
        fresh=target not in c.required_turns or any(e.turn_id==c.required_turns[target] for e in evidence)
        pending=current_questions[target]
        if value=='unresolved' or not fresh:
            block('semantic','missing_or_stale_user_definition',target)
            pending=pending or [
                '请明确研究目的：描述、事后关联、预测、交易验证或因果？' if key=='purpose' else
                '请明确研究模式：事后研究，还是要求历史时点真实可用的预测检验？']
        else:
            values[target]=value
            if pending:block('semantic','current_business_question_unresolved',target)
        questions.extend(dict(target=target,question=q) for q in pending)
    if p.narrative.purpose not in {'unresolved','association'}:block('method','unsupported_purpose','purpose')
    if p.narrative.requested_mode=='historical_prediction':
        block('method','unsupported_research_mode','research_mode')
        if d.available_time!='source_verified':block('data','historical_availability_unknown','availability')
    if p.method_candidate not in {None,METHOD_ID}:block('method','unregistered_method','method_candidate')
    for target,key in [('signal','supported_signal'),('outcome','supported_outcome'),('decision_time','decision_time')]:
        if target in values and values[target]!=registry[key]:
            block('method','parameters_outside_method_contract',target)

    if not d.research_allowed:block('permission','research_not_authorized','dataset')
    missing=sorted(set(registry['required_fields'])-set(d.fields))
    if missing:block('data','missing_fields:'+','.join(missing),'fields')
    if not {'volume','close','adj_factor'}.issubset(d.numeric_fields):block('data','unverified_numeric_types','fields')
    if not d.adjustment_verified:block('data','unverified_adjustment','adjustment')
    if d.quality_ready is not True:block('data','quality_check_pending_or_failed','quality')
    if not calendar_ready(ASSOCIATION,d.calendar):
        block('data','calendar_inadequate','calendar')
    for day in d.calendar:
        if date.fromisoformat(day).isoformat()!=day:raise ValueError('noncanonical date')
    if 'population' in values and sorted(values['population'])!=sorted(d.symbols):
        block('data','population_snapshot_mismatch','population')
    if d.available_time=='unknown' and p.narrative.requested_mode=='retrospective':
        warnings.append(dict(layer='data',code='unknown_historical_availability_retrospective_only'))

    handled=[]
    for issue in p.issues:
        if issue.target in BUSINESS_TARGETS:
            disposition='await_user_definition'
        elif issue.target.startswith('data.'):
            disposition='program_data_check'
        elif issue.target.startswith('method.'):
            disposition='versioned_method_default_for_plan_confirmation'
        elif issue.target.startswith('extension.'):
            disposition='optional_future_branch'
        else:disposition='presentation_only'
        handled.append(dict(issue.model_dump(),disposition=disposition))
    layers={b['layer'] for b in blockers}
    status='data_not_ready' if 'permission' in layers else 'unsupported' if 'method' in layers else 'needs_clarification' if 'semantic' in layers else 'data_not_ready' if 'data' in layers else 'ready_for_confirmation'
    spec=None
    if not blockers:
        spec=dict(FIXED,symbols=values['population'],calendar=d.calendar,availability=d.available_time+'; retrospective only')
        validate_spec(spec)
    hash_input=dict(schema_version=SCHEMA_VERSION,compiler_policy=COMPILER_POLICY,
        proposal=p.model_dump(),context=c.model_dump(),data=d.model_dump(),method_contract=registry)
    if adopted_design:hash_input['adopted_design']=True
    return dict(schema_version='compiled_understanding_v2',status=status,
        understanding_state='needs_clarification' if 'semantic' in layers else 'clear',
        approval_status='not_requested',approved=False,execution_started=False,
        semantic_values=values,method_binding=METHOD_ID if spec is not None else None,
        method_defaults=dict(METHOD_DEFAULTS),issues=handled,questions=questions,blockers=blockers,warnings=warnings,
        execution_spec=spec,validation_status='exploratory',plan_hash=seal(hash_input))


def compile_description(p,context,data,*,adopted_design=False):
    c=Context.model_validate(context);d=DataFacts.model_validate(data);registry=method_contract(DESCRIPTION)
    turns={t.turn_id:t.text for t in c.turns}
    if len(turns)!=len(c.turns) or p.original_text!=c.turns[0].text:raise ValueError('original text or turns mismatch')
    if any(t not in turns for t in c.required_turns.values()):raise ValueError('unknown evidence turn')
    blockers=[];questions=[];warnings=[];values={}
    def block(layer,code,target):blockers.append(dict(layer=layer,code=code,target=target))
    targets=proposal_targets(p)
    for target in targets:
        evidence=evidence_for(p,target)
        if any(e.turn_id not in turns or e.quote not in turns[e.turn_id] for e in evidence):raise ValueError('invalid evidence')
        fresh=target not in c.required_turns or any(e.turn_id==c.required_turns[target] for e in evidence)
        if target in INTENT_TARGETS:
            value=getattr(p.narrative,target.split('.')[1]);explicit=value!='unresolved'
        else:
            slot=getattr(p,target)
            explicit=slot.origin=='user_explicit' or (adopted_design and slot.origin=='suggested' and bool(evidence) and slot.value is not None)
            value=slot.value.model_dump() if isinstance(slot.value,Contract) else slot.value
        pending=list(dict.fromkeys(i.question for i in p.issues if i.target==target))
        if not explicit or not fresh:
            block('semantic','missing_or_stale_user_definition',target)
            pending=pending or ['请明确或确认描述研究定义：'+target]
        else:
            values[target]=value
            if pending:block('semantic','current_business_question_unresolved',target)
        questions.extend(dict(target=target,question=q) for q in pending)
    if 'population' in values and (not values['population'] or len(set(values['population']))!=len(values['population'])):
        block('semantic','invalid_population','population')
    if values.get('metric',registry['supported_metric'])!=registry['supported_metric']:
        block('method','parameters_outside_method_contract','metric')
    if p.narrative.requested_mode=='historical_prediction':block('method','unsupported_research_mode','research_mode')
    if p.method_candidate not in (None,DESCRIPTION):block('method','unregistered_method','method_candidate')
    if not d.research_allowed:block('permission','research_not_authorized','dataset')
    if not set(registry['required_fields']).issubset(d.fields):block('data','missing_metric_fields','fields')
    if 'volume' not in d.numeric_fields:block('data','unverified_numeric_types','fields')
    if not calendar_ready(DESCRIPTION,d.calendar):block('data','calendar_inadequate','calendar')
    if 'population' in values and sorted(values['population'])!=sorted(d.symbols):block('data','population_snapshot_mismatch','population')
    if d.available_time=='unknown':warnings.append(dict(layer='data',code='unknown_historical_availability_retrospective_only'))
    layers={b['layer'] for b in blockers}
    status='data_not_ready' if 'permission' in layers else 'unsupported' if 'method' in layers else 'needs_clarification' if 'semantic' in layers else 'data_not_ready' if 'data' in layers else 'ready_for_confirmation'
    spec=None
    if not blockers:
        spec=dict(DESCRIPTION_FIXED,symbols=values['population'],calendar=d.calendar,availability=d.available_time+'; retrospective only')
        validate_spec(spec)
    handled=[dict(i.model_dump(),disposition='await_user_definition' if i.target in targets else
        'not_applicable_to_description' if i.target in ('signal','outcome','decision_time') else
        'program_data_check' if i.target.startswith('data.') else 'versioned_method_default_for_plan_confirmation' if i.target.startswith('method.') else 'optional_future_branch') for i in p.issues]
    return dict(schema_version='compiled_understanding_v2',status=status,
        understanding_state='needs_clarification' if 'semantic' in layers else 'clear',
        approval_status='not_requested',approved=False,execution_started=False,semantic_values=values,
        method_binding=DESCRIPTION if spec is not None else None,method_defaults=registry['defaults'],issues=handled,
        questions=questions,blockers=blockers,warnings=warnings,execution_spec=spec,validation_status='exploratory',
        plan_hash=seal(dict(compiler_policy='description_intent_v1_role_design' if adopted_design else 'description_intent_v1',
                            proposal=p.model_dump(),context=c.model_dump(),data=d.model_dump(),method_contract=registry)))
