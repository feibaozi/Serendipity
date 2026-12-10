"""Old frozen tool contracts retain their wire while new contracts opt in."""
from copy import deepcopy
import json

import pytest

from app.api import research_team_tools as tools
from app.research_lab import specialist_pilot as pilot, specialist_skills as skills
from app.research_lab import team_workspace_roles as roles
from app.research_lab.planning import canonical, seal
from test_trial_request_binding import design


def test_legacy_trial_schema_keeps_original_required_fields_and_instruction():
    materials = dict(dataset=json.dumps(dict(dispatch_policy='method_validation_v1')))
    old = dict(role='method', instruction='', schema={'$defs': {}, 'oneOf': []})
    pilot.apply_prototype_contract(old, materials)
    run = old['schema']['oneOf'][-1]['properties']['tool_request']['oneOf'][1]
    assert run['required'] == ['op', 'prototype', 'method_design']
    assert 'parent_prototype' in run['properties']['prototype']['required']
    assert old['instruction'] == ('\n方法试跑须同时提交 method_design 和 prototype。'
        'method_design 为本次受试的完整研究设计，结果携带其版本指纹。'
        '样例需说明验证该方法的哪项行为，版本相符仍需审阅实际适用范围。')
    fresh = dict(role='method', instruction='', schema={'$defs': {}, 'oneOf': []},
                 trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL)
    pilot.apply_prototype_contract(fresh, materials)
    run = fresh['schema']['oneOf'][-1]['properties']['tool_request']['oneOf'][1]
    assert 'method_design' not in run['required']
    assert 'parent_prototype' not in run['properties']['prototype']['required']


def test_legacy_tool_wire_has_no_new_current_design_projection(monkeypatch):
    raw_wire = [dict(role='system', content='rules'), dict(role='user', content=canonical(
        dict(task=dict(materials={'dataset': '{}'}))))]
    monkeypatch.setattr(skills, 'prepare_skill_messages', lambda *args: dict(messages=deepcopy(raw_wire)))
    monkeypatch.setattr(tools, 'instructions', lambda *args, **kwargs: 'tools')
    history = [dict(ref='prototype:' + 'a' * 64,
        request=dict(intent=dict(op='prototype_run', method_design=design('A'))),
        result=dict(status='rejected'))]
    wire = tools.messages('method', dict(manifest=dict(skills=[])), history, reply_packet={})
    expected = deepcopy(raw_wire)
    expected[0]['content'] += '\ntools'
    expected.extend([dict(role='assistant', content=canonical(dict(tool_request=dict(op='prototype_run')))),
        dict(role='user', content=canonical(dict(source_ref=history[0]['ref'],
            local_tool_receipt=history[0]['result'], method_version=seal(design('A')))))])
    assert wire == expected


@pytest.mark.parametrize('protocol', ['forged', pilot.TRIAL_BINDING_PROTOCOL])
def test_tool_wire_rejects_protocol_not_bound_to_original_manifest(protocol):
    with pytest.raises(ValueError, match='trial protocol changed'):
        tools.messages('method', dict(manifest=dict(skills=[])), [dict()],
            reply_packet=dict(trial_binding_protocol=protocol))


def test_skill_manifest_binds_new_protocol_and_rejects_unknown(monkeypatch):
    monkeypatch.setattr(skills, 'messages', lambda *args: [dict(role='system', content='rules')])
    old = dict(role='method', inputs={})
    old['binding'] = seal(old)
    legacy = skills.prepare_skill_messages(old)
    assert 'trial_binding_protocol' not in legacy['manifest']
    fresh = dict(role='method', inputs={}, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL)
    fresh['binding'] = seal(fresh)
    updated = skills.prepare_skill_messages(fresh)
    assert updated['manifest']['trial_binding_protocol'] == pilot.TRIAL_BINDING_PROTOCOL
    assert updated['binding'] != legacy['binding']
    wrong = dict(role='method', inputs={}, trial_binding_protocol='forged')
    wrong['binding'] = seal(wrong)
    with pytest.raises(ValueError, match='unknown trial binding protocol'):
        skills.prepare_skill_messages(wrong)


def test_final_reply_contract_check_rebuilds_its_frozen_trial_protocol():
    inputs = dict(question_version='version', question='核对方法', minimum_delivery='保留证据',
        materials={'dataset': json.dumps(dict(dispatch_policy='synthetic_trials_v4'))})
    packet = pilot.packet('data', inputs, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL)
    pilot._check(packet, 'data', packet['binding'])
    changed = deepcopy(packet)
    changed['trial_binding_protocol'] = 'forged'
    with pytest.raises(ValueError, match='unknown trial binding protocol'):
        pilot._check(changed, 'data', packet['binding'])


def test_tool_peer_submission_rebuilds_its_frozen_trial_protocol(monkeypatch):
    inputs = dict(question_version='version', question='核对方法', minimum_delivery='保留证据',
                  materials={'dataset': '{}'})
    packet = pilot.peer_packet('observer', inputs, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL)
    task = dict(role='observer', binding='version', materials=inputs['materials'],
        assignment=canonical(dict(trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL)))
    monkeypatch.setattr(roles, '_require_current', lambda *args: None)
    monkeypatch.setattr(roles.ws, 'submit', lambda *args, **kwargs: kwargs)
    raw = dict(status='supported', finding='已核对', refs=['dataset'])
    receipt = dict(raw=raw, hash=seal(raw), binding=packet['binding'])
    producer = dict(slot='tool_observer', ticket='ticket', wire_hash='wire', tool_turn=0, source_scope={})
    result = roles.submit_tool(None, task, packet, [], receipt=receipt, producer=producer)
    assert result['proposal'] == raw['finding']
    task['assignment'] = canonical({})
    with pytest.raises(ValueError, match='tool peer reply contract changed'):
        roles.submit_tool(None, task, packet, [], receipt=receipt, producer=producer)


@pytest.mark.parametrize('protocol', [None, pilot.TRIAL_BINDING_PROTOCOL])
def test_data_to_method_handoff_preserves_frozen_protocol(protocol):
    inputs = dict(question_version='version', question='核对方法', minimum_delivery='保留证据',
                  materials={'source': '已审合成说明'})
    packet = pilot.packet('data', inputs, trial_binding_protocol=protocol)
    raw = dict(observed='已读取合成说明', refs=['source'], limits=[])
    method = pilot.handoff(packet, packet['binding'], raw, [])
    assert method.get('trial_binding_protocol') == protocol
    pilot._check(method, 'method', method['binding'])
