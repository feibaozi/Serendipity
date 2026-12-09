"""A durable task keeps its actual tool prompt across renderer changes."""
import json
from copy import deepcopy

from app.api import research_team_tools as tools


def test_frozen_tool_instructions_do_not_change_after_renderer_update(monkeypatch):
    packet = dict(messages=[dict(role='system', content='Original role contract.'),
                            dict(role='user', content=json.dumps(dict(materials={'_question':'Original question'})))],
                  manifest={})
    packet['tool_instructions'] = tools.freeze_instructions('data', packet)
    original = deepcopy(packet)
    before = tools.messages('data', packet)
    assert 'op:material_lookup' in before[0]['content']
    monkeypatch.setattr(tools, 'instructions', lambda *args, **kwargs: 'New renderer must not replace the task snapshot.')
    assert tools.messages('data', packet) == before
    assert packet == original



def test_new_lead_wire_uses_one_current_scope_contract_without_rewriting_source():
    from app.api.research_role_transport import _Provider
    from app.research_lab.team_work_assignment import TASK_MATERIAL_PROTOCOL
    packet = dict(instruction='Current task-scoped instructions.', schema={'type':'object'},
                  owner_work_id='owner', stage_origin={'stage':'lead'},
                  task_material_protocol=TASK_MATERIAL_PROTOCOL, wire_action_schema_only=True,
                  current_business_request=dict(binding='frozen-source', stage='lead',
                      instruction='OLD mandatory full material scope.', schema={'old':'schema'}, question='Original question'))
    original = deepcopy(packet)
    body = json.loads(_Provider._messages(packet)[1]['content'])
    assert set(body['current_business_request']) == {'binding','stage','question'}
    assert packet == original
    # An earlier frozen claim retains its original outbound interpretation.
    packet.pop('wire_action_schema_only')
    old_body = json.loads(_Provider._messages(packet)[1]['content'])
    assert old_body['current_business_request']['instruction'] == original['current_business_request']['instruction']
