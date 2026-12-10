"""Pure adapter contract, not a new study or a claim of scientific method fit."""
from copy import deepcopy

import pytest

from app.research_lab import team_association_handoff as association, team_dispatch_summary as summary
from app.research_lab.admission import ASSOCIATION
from app.research_lab.planning import canonical


def packet():
    old, successor, method = '1' * 64, '2' * 64, '3' * 64
    data_work, method_work = '4' * 64, '5' * 64
    question = '原六案输入合同桩；只核任务映射，不发出或立研究课题。'
    refs = ['dataset']
    items = [dict(task_id=old, role='data', state='stopped', work_id=None, refs=refs, reply={}),
        dict(task_id=successor, role='data', state='returned', work_id=data_work, refs=refs,
            predecessor_task_id=old, reply=dict(observed='Only a contract fixture.', refs=refs, limits=[])),
        dict(task_id=method, role='method', state='returned', work_id=method_work, refs=refs,
            reply=dict(method_id=ASSOCIATION, delivery_change=dict(type='unchanged')))]
    evidence = dict(question=question, materials=dict(dataset=canonical({association.MATERIAL: dict(method_id=ASSOCIATION)})),
        first_reply=dict(minimum_delivery=question, assignments=[dict(task_id=old, refs=refs), dict(task_id=method, refs=refs)]),
        items=items)
    choice = dict(next_step='prepare_plan', plan_selection=dict(data_task_id=successor, data_work_id=data_work,
        method_task_id=method, method_work_id=method_work), items=[dict(task_id=item['task_id'], outcome='adopt',
            plan_readiness='ready', delivery=None) for item in items if item['state']=='returned'])
    return evidence, choice


def test_adapter_uses_selected_current_successor_scope_without_rewriting_first_reply():
    evidence, choice = packet()
    original = deepcopy(evidence['first_reply'])
    data, method = summary.selected_pair(evidence, choice)
    assert data['task_id'] == choice['plan_selection']['data_task_id']
    assert association.recommended(evidence, choice)
    assert evidence['first_reply'] == original


@pytest.mark.parametrize('wrong', ['scope', 'work'])
def test_adapter_does_not_inherit_scope_or_work_from_stopped_predecessor(wrong):
    evidence, choice = packet()
    if wrong == 'scope':
        evidence['items'][1]['refs'] = ['_question']
    else:
        choice['plan_selection']['data_work_id'] = '6' * 64
    with pytest.raises(ValueError, match='scope|submissions'):
        summary.selected_pair(evidence, choice)
