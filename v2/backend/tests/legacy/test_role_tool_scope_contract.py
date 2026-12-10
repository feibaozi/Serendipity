"""Declared assignment tools follow the same conditions as real role schemas."""
from copy import deepcopy
import json

import pytest

from app.api import research_internal_check as checks, research_team_tools as tools
from app.research_lab import specialist_pilot as pilot, team_summary_work as work, team_owner_work as owner
from app.research_lab.planning import seal


def materials(intraday=False, policy='synthetic_trials_v4'):
    result = {'_question': 'Synthetic scope question.', 'dataset': json.dumps({'dispatch_policy': policy})}
    if intraday:
        result['intraday_catalogue'] = '{}'
    return result


def schema_operations(packet):
    names = set()
    for item in tools._schema_actions(packet['schema']):
        op = item.get('properties', {}).get('op', {})
        names.update(op.get('enum', []))
        if 'const' in op:
            names.add(op['const'])
    return names & set(checks._INTENTS)


@pytest.mark.parametrize('intraday,policy', [(False, 'synthetic_trials_v4'), (True, 'synthetic_trials_v4'),
                                           (True, 'synthetic_trials_v3'), (False, 'none')])
def test_owner_assignment_operations_equal_actual_data_schema(intraday, policy):
    scope = materials(intraday, policy)
    manifest = work.platform_capabilities(None, scope)
    packet = pilot.packet('data', dict(question_version='version', question='Synthetic scope question.',
        minimum_delivery='State the scope.', materials=scope))
    assert set(manifest['role_operations']['data']) == schema_operations(packet)
    assert 'listing_lookup' in manifest['registered_role_operations']['data']
    assert ('listing_lookup' in manifest['role_operations']['data']) == (intraday and policy == 'synthetic_trials_v4')
    assert manifest['material_scope'] == dict(refs=sorted(scope), fingerprint=seal(scope))
    assert manifest['authorized_to_execute'] is False
    if not intraday:
        assert 'intraday_catalogue' in manifest['conditional_operations']['data']['listing_lookup']['missing']


def test_query_semantics_are_in_new_guidance_not_metadata_receipts():
    manifest = work.platform_capabilities(None, materials())
    assert manifest['metadata_search'] == dict(scope='metadata_text_only', entity_value_search=False,
        zero_hits_establish_entity_absence=False)
    frozen = tools.freeze_instructions('data', dict(messages=[{}, dict(content=json.dumps({'materials': materials()}))]))
    for text in (frozen,
                 pilot.sdk_method_tool_contract()['description'], work.platform_tool_guidance(manifest)):
        assert 'metadata text' in text
        assert 'entity' in text and 'zero' in text


def test_manifest_contract_update_is_exact_scoped_and_does_not_mutate_old_claim():
    scope = materials()
    previous = dict(protocol='research_role_capabilities_v1', role_operations={'data': ['listing_lookup']})
    packet = dict(stage_origin={'stage': 'lead'}, materials=scope, platform_capabilities=deepcopy(previous),
                  owner_assistance_wire_protocol=owner.OWNER_ASSISTANCE_WIRE_PROTOCOL)
    original = deepcopy(packet)
    current = work.platform_capabilities(None, scope)
    capability = work.platform_contract_capability(packet, current)
    assert capability is not None and owner._valid_contract_capability(packet, capability)
    assert owner.needs_contract_refresh(packet)
    assert packet == original
    changed = deepcopy(capability)
    changed['reference']['previous_manifest_hash'] = 'a' * 64
    assert not owner._valid_contract_capability(packet, changed)
    other_scope = work.platform_capabilities(None, materials(True))
    assert work.platform_contract_capability(packet, other_scope) is None
    modern = dict(packet, platform_capabilities=current)
    assert not owner.needs_contract_refresh(modern)


def test_external_opinion_projection_keeps_conditions_and_old_manifest_shape():
    from app.research_lab.owner_review_opinion_projection import _capabilities
    current=work.platform_capabilities(None,materials())
    wire=_capabilities(current)
    for key in ('registered_role_operations','role_operations','conditional_operations','material_scope','metadata_search'):
        assert wire[key]==current[key]
    old=dict(protocol='research_role_capabilities_v1',role_operations={'data':['listing_lookup']})
    assert _capabilities(old)==old


def test_unfrozen_historical_help_keeps_its_original_text():
    assert pilot.METADATA_SEARCH_GUIDANCE not in tools.instructions('data',intraday_selected=False)


def test_v2_summary_carries_safe_capability_resume_reason_but_v1_wire_stays_frozen():
    from test_owner_summary_opinion_projection import packet, OLD
    from app.research_lab import owner_review_opinion_projection as projection
    from app.research_lab.planning import canonical
    value=packet()
    declaration=work.platform_capabilities(None,value['materials'])
    capability=work.platform_contract_capability(dict(materials=value['materials'],
        platform_capabilities={'protocol':'research_role_capabilities_v1'}),declaration)
    capability['raw']=OLD
    capability['declaration']['raw']=OLD
    value['work_resume_context']=dict(works=[],purpose=dict(review_question='Which declared capability changed?',
        decision_uses=[capability],raw=OLD))
    value['platform_capabilities']=declaration
    original=deepcopy(value)
    wire=projection.project_summary(value)
    purpose=wire['work_resume_context']['purpose']
    assert purpose['review_question']=='Which declared capability changed?'
    fact,=purpose['decision_uses']
    assert fact['kind']=='owner_contract_capability'
    assert fact['decision']==dict(capability='role_tool_scope',authorized_to_execute=False)
    assert fact['declaration']['metadata_search']==declaration['metadata_search']
    assert OLD not in canonical(wire)
    assert value==original
    value['platform_capabilities']={'protocol':'research_role_capabilities_v1','role_operations':{'data':[]}}
    frozen=projection.project_summary(value)
    without_new_purpose=deepcopy(value)
    without_new_purpose['work_resume_context']['purpose']={}
    assert canonical(frozen)==canonical(projection.project_summary(without_new_purpose))
