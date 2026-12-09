"""New owner assignments carry confirmed intent without replacing stage contracts."""
from copy import deepcopy
import json

import pytest

from app.research_lab import specialist_pilot as pilot, specialist_skills as skills
from app.research_lab import team_research_context as context, team_work_assignment as assignment


def confirmed():
    return dict(protocol=context.PROTOCOL, project='project', version='version', dispatch_binding='prefix',
        clarifications=[], delivery_intents=[dict(minimum_delivery='整题交付要求')], authorized_to_execute=False)


def test_role_wire_and_consumer_keep_confirmed_context_separate_from_stage():
    inputs = dict(question_version='version', question='原题', minimum_delivery='负责人阶段任务',
                  materials={'source': '已审合成材料'})
    packet = pilot.packet('data', inputs, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL,
                          confirmed_research_context=confirmed())
    request = skills.prepare_skill_messages(packet)
    wire = json.loads(request['messages'][1]['content'])
    assert wire['minimum_delivery'] == inputs['minimum_delivery']
    assert wire['confirmed_research_context'] == confirmed()
    assert wire['materials'] == inputs['materials']
    assert packet['schema']['oneOf'][0]['properties']['refs']['items']['enum'] == ['source']
    pilot._check(packet, 'data', packet['binding'])
    raw = dict(observed='已读取合成说明', refs=['source'], limits=[])
    transferred = pilot.handoff(packet, packet['binding'], raw, [])
    assert transferred['confirmed_research_context'] == confirmed()
    assert transferred['inputs']['task']['minimum_delivery'] == inputs['minimum_delivery']
    pilot._check(transferred, 'method', transferred['binding'])


@pytest.mark.parametrize('fault', [None, 'changed_context', 'wrong_owner_protocol', 'revoked_authority'])
def test_role_context_requires_actual_assigning_owner_and_current_authority(monkeypatch, fault):
    frozen = dict(assignment_scope_protocol=assignment.SCOPE_PROTOCOL, confirmed_research_context=confirmed())
    sent = dict(task_id='task', task=dict(assignment=json.dumps(frozen)))
    owner_packet = dict(stage_origin=dict(stage='summary'), materials={'dataset': json.dumps(dict(
        dispatch_policy=assignment.RESEARCH_CONTINUATION_POLICY))}, **deepcopy(frozen))
    if fault == 'changed_context':
        owner_packet['confirmed_research_context']['delivery_intents'][0]['minimum_delivery'] = '另一交付要求'
    if fault == 'wrong_owner_protocol':
        owner_packet.pop('assignment_scope_protocol')
    monkeypatch.setattr(context.dispatch, 'status', lambda *args: dict(tasks={'task': dict(owner_assignment='assignment')}))
    monkeypatch.setattr(assignment, 'require_task', lambda *args: dict(row=dict(event=dict(
        owner_work_id='owner', owner_step_binding='step'))))
    from app.research_lab import team_owner_work
    monkeypatch.setattr(team_owner_work, 'require_known_result', lambda *args: dict(packet=owner_packet))
    checks = []
    def verify(*args, **kwargs):
        checks.append(kwargs)
        if fault == 'revoked_authority':
            raise ValueError('current context authority revoked')
    monkeypatch.setattr(context, 'require_context', verify)
    if fault is None:
        context.require_task_context(None, 'root', 'project', 'version', sent, current=True)
        assert checks == [dict(root='root', current=True)]
    elif fault == 'revoked_authority':
        with pytest.raises(ValueError, match='authority revoked'):
            context.require_task_context(None, 'root', 'project', 'version', sent, current=True)
        assert checks == [dict(root='root', current=True)]
    else:
        with pytest.raises(ValueError, match='differs from its assigning owner'):
            context.require_task_context(None, 'root', 'project', 'version', sent, current=True)
        assert not checks
