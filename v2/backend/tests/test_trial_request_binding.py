"""Freeze a role's selected design without choosing a research method for it."""
from copy import deepcopy
import json

from app.api import research_team_tools as tools
from app.research_lab import prototype
from app.research_lab.planning import seal
from test_team_prototype_runner import sample


def design(label):
    return dict(evidence_refs=['dataset'], steps=[label], output='candidate', stop='report', execution=None)


def history_item(label, ref=None):
    return dict(ref=ref or 'prototype:' + label.lower() * 64,
                request=dict(intent=dict(op='prototype_run', method_design=design(label))),
                trial_binding=dict(method_version=seal(design(label))), binding_error=None,
                synthetic_authorization=dict(kind='current_team_authorization'))


def bind(monkeypatch, intent, *, history=(), products=None, assigned=None):
    assigned = {'dataset': '{}'} if assigned is None else assigned
    products = products or {}
    monkeypatch.setattr(tools, 'consumed_history', lambda *args: list(history))
    monkeypatch.setattr(tools, 'consumed_sources', lambda *args: {
        ref: dict(value=json.dumps(result)) for ref, result in products.items()})
    monkeypatch.setattr(tools, 'validate_source', lambda db, version, ref: dict(
        value=json.dumps(products[ref]), task_id='task', request_binding='binding', turn=0))
    return tools._bind_trial_request(None, 'version', 'task', 'binding', 1, intent, assigned,
                                    bound_method=True, design_refs=set(assigned) - {'_question'})


def product(parent=None):
    spec = sample()
    spec['parent_prototype'] = parent
    return dict(prototype.evaluate(spec), operation='prototype_run', prototype=spec,
                execution=dict(kind='executed', attempt_id='earlier'))


def test_first_trial_can_explore_before_role_selects_design_and_can_omit_parent(monkeypatch):
    intent = dict(op='prototype_run', prototype=sample())
    effective, provenance, error = bind(monkeypatch, intent)
    assert error is None and effective['method_design'] is None
    assert provenance['method_version'] is None
    intent['method_design'] = design('A')
    del intent['prototype']['parent_prototype']
    original = deepcopy(intent)
    effective, provenance, error = bind(monkeypatch, intent)
    assert error is None and effective['prototype']['parent_prototype'] is None
    assert intent == original


def test_latest_role_selection_survives_unrelated_and_failed_turns(monkeypatch):
    turns = [history_item('A'), history_item('B'), dict(ref='tool:' + 'f' * 64,
        request=dict(intent=dict(op='prototype_capabilities')))]
    effective, provenance, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample()), history=turns)
    assert error is None and effective['method_design'] == design('B')
    assert provenance['method_source'] == turns[1]['ref']


def test_explicit_design_overrides_history(monkeypatch):
    effective, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample(),
        method_design=design('B')), history=[history_item('A')])
    assert error is None and effective['method_design'] == design('B')


def test_single_product_supplies_parent_without_reverting_latest_method(monkeypatch):
    ref = 'prototype:' + 'a' * 64
    effective, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample()),
        history=[history_item('A'), history_item('B')], products={ref: product()})
    assert error is None and effective['prototype']['parent_prototype'] == ref
    assert effective['method_design'] == design('B')


def test_explicit_parent_does_not_override_latest_author_design(monkeypatch):
    ref = 'prototype:' + 'a' * 64
    effective, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=dict(sample(), parent_prototype=ref)),
        history=[history_item('A', ref), history_item('B')], products={ref: product()})
    assert error is None and effective['method_design'] == design('B')


def test_multiple_products_require_role_choice(monkeypatch):
    products = {'prototype:' + key * 64: product() for key in ('a', 'b')}
    _, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample(), method_design=design('A')),
        products=products)
    assert 'multiple parent products' in error


def test_third_linear_trial_uses_latest_leaf_while_explicit_ancestor_remains_selectable(monkeypatch):
    first, second = ['prototype:' + key * 64 for key in ('a', 'b')]
    products = {first: product(), second: product(first)}
    effective, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample(),
        method_design=design('B')), products=products)
    assert error is None and effective['prototype']['parent_prototype'] == second
    effective, _, error = bind(monkeypatch, dict(op='prototype_run',
        prototype=dict(sample(), parent_prototype=first), method_design=design('A')), products=products)
    assert error is None and effective['prototype']['parent_prototype'] == first


def test_two_branch_leaves_require_selection_after_common_ancestor(monkeypatch):
    first, left, right = ['prototype:' + key * 64 for key in ('a', 'b', 'c')]
    products = {first: product(), left: product(first), right: product(first)}
    _, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample(),
        method_design=design('A')), products=products)
    assert 'multiple parent products' in error


def test_current_evidence_scope_blocks_inherited_design(monkeypatch):
    _, _, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample()),
        history=[history_item('A')], assigned={'other': '{}'})
    assert 'unavailable task evidence' in error


def test_generic_material_never_selects_a_design(monkeypatch):
    effective, provenance, error = bind(monkeypatch, dict(op='prototype_run', prototype=sample()),
        assigned={'dataset': json.dumps(dict(research_design=design('A')))})
    assert error is None and effective['method_design'] is None
    assert provenance['method_version'] is None
