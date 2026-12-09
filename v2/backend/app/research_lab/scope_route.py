"""Pre-plan routing of trusted, branch-scoped receipts. No repository or transport I/O."""
from typing import Literal

from pydantic import Field

from .admission import method_catalogue
from .planning import Contract, seal


MATERIAL_BLOCKERS = frozenset({
    'diagnostics_missing', 'data_checks_not_ready', 'source_semantics_not_confirmed',
    'volume_unit_unknown', 'adjustment_unknown', 'capability_missing',
    'insufficient_or_invalid_calendar', 'missing_metric_fields', 'unverified_numeric_types',
    'association_quality_not_ready', 'unverified_adjustment', 'calendar_inadequate',
    'historical_availability_unknown', 'quality_check_pending_or_failed',
})


class Coverage(Contract):
    status: Literal['full', 'partial', 'none', 'unchecked']
    covered: str
    remaining: str
    refs: list[str]


class Pilot(Contract):
    uncertainty: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    stop: str = Field(min_length=1)


class ReviewedBranch(Contract):
    binding: str
    coverage: Coverage
    method_id: str | None = None
    source_ref: str | None = None
    recheck: dict[str, str] = Field(default_factory=dict)
    pilot: Pilot | None = None


def route_binding(branch, draft, result=None, compiled=None, admission=None):
    # draft.binding alone omits supplements (notably minimum_delivery).
    return seal(dict(branch=branch, draft=draft, result=result, compiled=compiled, admission=admission))


def preview(branch, draft, review, *, result=None, compiled=None, admission=None):
    """draft/clarification apply to this branch only. Coverage is a human assessment."""
    r = ReviewedBranch.model_validate(review)
    binding = route_binding(branch, draft, result, compiled, admission)
    read = None

    def out(action, reason, **details):
        return dict(branch=branch, input_hash=binding, action=action, reason=reason, readable=read, **details,
                    decision_hash=seal([binding,r.model_dump()]), authorized_to_execute=False)

    if not branch or binding != r.binding:
        return out('review_inputs', 'source_or_scope_changed')
    if draft['clarification']:
        return out('ask_user', draft['clarification'])
    if not any(v.get('value') and v.get('origin') != 'unresolved'
               for v in draft['scope']['minimum_delivery']):
        return out('review_inputs','minimum_delivery_unreviewed')
    c = r.coverage
    if c.status == 'unchecked':
        return out('review_inputs', 'coverage_not_reviewed')
    if c.status in ('full','partial'):
        def readable_ref(ref):
            # A human checked the bound detail artifact; this is not a result.json finding.
            if ref == 'samples.parquet' and draft.get('assessment',{}).get('basis') == 'checked_detail':
                return bool(result['provenance'].get('artifacts',{}).get(ref))
            return ref.startswith('result.json#/') and ref[len('result.json#/'):] in result['result']

        if (not result or not result.get('provenance',{}).get('attempt_id') or not c.covered.strip()
                or not c.refs or not all(readable_ref(ref) for ref in c.refs)
                or bool(c.remaining.strip()) != (c.status == 'partial')):
            return out('review_inputs', 'invalid_evidence_scope')
        read = dict(scope=c.covered, refs=c.refs, attempt_id=result['provenance']['attempt_id'])
        if c.status == 'full':
            return out('read_existing', 'covers_minimum_delivery')
    elif c.covered.strip() or c.refs:
        return out('review_inputs', 'inconsistent_coverage')
    if not c.remaining.strip():
        return out('review_inputs', 'unanswered_scope_missing')
    def next_step(action, reason, **details):
        return out(action, reason, remaining=c.remaining, **details)

    if not r.method_id:
        return next_step('review_inputs','method_not_reviewed')
    if r.method_id not in {m['method_id'] for m in method_catalogue()['items']}:
        return next_step('blocked','method_not_supported')
    if not compiled or not admission or not r.source_ref:
        return next_step('review_inputs','method_receipts_missing')
    if (admission['method_id'] != r.method_id or admission['source_ref'] != r.source_ref
            or admission['admission_hash'] != seal({k:v for k,v in admission.items() if k!='admission_hash'})
            or compiled['method_binding'] not in (None, r.method_id)):
        return next_step('review_inputs','method_or_source_mismatch')
    blocks = {b['code'] for b in compiled['blockers']} | set(admission['blockers'])
    layers = {b['layer'] for b in compiled['blockers']}
    if 'permission' in layers or blocks & {'research_not_allowed','research_not_authorized'}:
        return next_step('blocked','research_permission_missing')
    if 'method' in layers or compiled['status']=='unsupported':
        return next_step('blocked','method_not_supported')
    if 'semantic' in layers or 'population_snapshot_mismatch' in blocks:
        return next_step('review_inputs','scope_needs_review')
    if blocks:
        if any((code not in MATERIAL_BLOCKERS and not code.startswith('missing_fields:'))
               or not r.recheck.get(code,'').strip() for code in blocks):
            return next_step('review_inputs','material_or_recheck_condition_unverified')
        return next_step('wait_for_material','specific_missing_material',
                         recheck={k:r.recheck[k] for k in sorted(blocks)})
    if (compiled['status']!='ready_for_confirmation' or compiled['method_binding']!=r.method_id
            or admission['ready'] is not True or not r.pilot
            or not all(v.strip() for v in r.pilot.model_dump().values())):
        return next_step('review_inputs','pilot_not_ready')
    spec = compiled.get('execution_spec') or {}
    if (not spec.get('symbols') or not spec.get('calendar')
            or admission['scope_ref'] != seal(dict(symbols=spec['symbols'],calendar=spec['calendar']))):
        return next_step('review_inputs','compiled_population_or_calendar_mismatch')
    return next_step('prepare_pilot','design_only', pilot=r.pilot.model_dump(), warnings=admission['warnings'])
