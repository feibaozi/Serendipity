from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner


def business():
    evidence = dict(materials={'_question': 'question', 'dataset': '{}'},
                    items=[dict(task_id='method-task', role='method', work_id='method-work',
                                state='returned', reply={}, refs=[], depends_on=[])],
                    peer_assistance=[dict(request_id='answered', state='returned'),
                                     dict(request_id='pending', state='waiting')],
                    user_clarifications=[dict(binding='clarification')], pending_peer_updates=[])
    return dict(stage='summary', evidence=evidence, materials=evidence['materials'],
                schema=summary.output_schema(evidence))


def raw(refs):
    return dict(business_decision=dict(items=[dict(task_id='method-task', role='method', work_id='method-work',
        outcome='adopt', reason='Role reviewed work.', basis='Role basis.')],
        next_step='stop_round', reason='Keep the reviewed candidate.',
        design_revision=dict(clarification_binding='clarification', design=dict(evidence_refs=refs,
            steps=['Role selected step.'], output='Role selected output.', stop='Role selected stop.', execution=None))))


def test_new_scope_schema_matches_normalization_without_inheriting_outer_materials():
    body = business()
    outer = dict(body['materials'], work_contract='contract', **{'tool:' + 'a' * 64: 'diagnostic'})
    scope = summary.design_reference_scope(body['evidence'])
    assert scope == dict(protocol='summary_design_reference_scope_v1',
                         refs=['_question', 'dataset', 'peer:answered'])
    before = deepcopy(body)
    schema = owner._schema(body, outer, design_reference_scope=scope)
    validator = Draft202012Validator(schema)
    assert validator.is_valid(raw(['dataset', 'peer:answered']))
    summary.normalize(body['evidence'], raw(['dataset'])['business_decision'])
    for ref in ('work_contract', 'tool:' + 'a' * 64, 'peer:pending'):
        assert not validator.is_valid(raw([ref]))
        with pytest.raises(summary.DesignRevisionRejected):
            summary.normalize(body['evidence'], raw([ref])['business_decision'])
    assert body == before


def test_forged_scope_is_rejected_and_unmarked_schema_remains_unconstrained():
    body = business()
    scope = summary.design_reference_scope(body['evidence'])
    old = owner._schema(body, body['materials'])
    assert old['$defs']['ResearchDesign']['properties']['evidence_refs']['items'] == {'type': 'string'}
    for forged in (dict(scope, protocol='other'), dict(scope, refs=[*scope['refs'], 'work_contract'])):
        with pytest.raises(ValueError, match='actual summary evidence'):
            owner._schema(body, body['materials'], design_reference_scope=forged)
