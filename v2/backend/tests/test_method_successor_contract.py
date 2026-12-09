"""New method delivery targets survive the owner's replacement decision."""
from copy import deepcopy
import json

from jsonschema import Draft202012Validator
import pytest

from app.api.research_metadata_jobs import METHOD_VALIDATION_POLICY
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, team_stalled_review as stalled


def packet(new_policy, kind='primary'):
    materials = dict(dataset=json.dumps(dict(dispatch_policy=METHOD_VALIDATION_POLICY if new_policy else 'synthetic_trials_v4')),
                     _question='银行与科技盘中联动。')
    task = dict(task_id='old', source_task=True, kind=kind, state='failed', request_binding='a' * 64,
                depends_on=[], refs=list(materials), source_scope={})
    return dict(stage='stalled_review', materials=materials, source_versions={key:'b' * 64 for key in materials},
                affected_task_ids=['old'], task_kind=kind,
                tasks=[task], peer_share_scope=dict(materials=materials, source_versions={key:'b' * 64 for key in materials}))


def replacement(new_policy, role='method', delivery='validated_method'):
    chosen = dict(role=role, goal='核方法。', completion_criteria='交实际依据。',
                  refs=['dataset', '_question'], depends_on=[], approach='核验样例。',
                  decision_use='判断能否推荐。')
    if new_policy:
        chosen['method_delivery'] = delivery
    return dict(action='replace_task', reason='以不同办法接回原缺项。', new_task=chosen, redirects=[])


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
@pytest.mark.parametrize('new_policy', [False, True])
def test_owner_schema_parser_and_replacement_preserve_delivery(new_policy, kind):
    business = packet(new_policy, kind)
    business['schema'] = stalled.decision_schema(business)
    schema = owner._schema(business, business['materials'])
    action = dict(business_decision=replacement(new_policy))
    assert Draft202012Validator(schema).is_valid(action)
    frozen = dict(stage_origin=dict(stage='stalled_review'), current_business_request=business,
                  materials=business['materials'], schema=schema)
    _, value = owner._parse(frozen, action)
    assert value == stalled.require_decision(business, action['business_decision'])
    old = dict(business['tasks'][0], binding='a' * 64, assignment=json.dumps(
        dict(method_delivery='validated_method') if new_policy else {}), role='method',
        request_id='request', parent_task_id='parent', parent_origin=dict(kind='task', task_id='parent'))
    tasks = dict(old=old)
    if kind == 'primary':
        compiled, redirects = dispatch._replacement_plan(tasks, ['old'], 'old', 'new', value,
                                                        business['peer_share_scope']['source_versions'])
        assert redirects == []
    else:
        compiled, _ = dispatch._assistance_replacement_plan(tasks, 'old', 'new', value, business['peer_share_scope'])
    saved = json.loads(compiled['assignment'])
    assert ('method_delivery' in saved) == new_policy
    if new_policy:
        assert saved['method_delivery'] == 'validated_method'
        alternate = deepcopy(value)
        alternate['new_task']['method_delivery'] = 'candidate'
        versions = business['peer_share_scope']['source_versions']
        assert dispatch._successor_signature(tasks, value, versions) != dispatch._successor_signature(tasks, alternate, versions)
    else:
        assert 'MethodSuccessorTask' not in schema['$defs']


@pytest.mark.parametrize('fault', ['missing', 'null_method', 'other_role', 'unknown'])
def test_new_successor_contract_rejects_missing_or_misbound_delivery(fault):
    business = packet(True)
    action = replacement(True)
    chosen = action['new_task']
    if fault == 'missing':
        del chosen['method_delivery']
    elif fault == 'null_method':
        chosen['method_delivery'] = None
    elif fault == 'other_role':
        chosen['role'] = 'data'
    else:
        chosen['method_delivery'] = 'invented'
    with pytest.raises(ValueError):
        stalled.require_decision(business, action)


def test_other_successor_role_uses_explicit_null():
    business = packet(True)
    action = replacement(True, role='data', delivery=None)
    assert stalled.require_decision(business, action)['new_task']['method_delivery'] is None
