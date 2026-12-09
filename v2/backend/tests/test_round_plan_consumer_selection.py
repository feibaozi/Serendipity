"""Plan consumers use the exact old assessment alongside the current choice."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_association_handoff as association, team_description_plan as description
from app.research_lab import team_design_handoff as design_handoff, team_dispatch as dispatch, team_dispatch_summary as summaries
from app.research_lab.planning import canonical, seal


def selection(previous='data'):
    material = dict(spec=dict(dataset_id='registered'), binding='fixed-spec')
    materials = dict(dataset=canonical(dict(dataset_id='registered', role_design=True,
        confirmed_association=dict(method_id=association.ASSOCIATION))), description_spec=canonical(material))
    scope = dict(materials=materials, source_versions={key: seal(value) for key, value in materials.items()})
    data = dict(task_id='data', work_id='wd', role='data', state='returned', refs=list(materials),
        material_scope=deepcopy(scope), reply=dict(observed='Registered source properties.', refs=['dataset'], limits=[]))
    design = dict(evidence_refs=['dataset'], steps=['Check the question.'], output='A description.',
        stop='Stop on incomplete scope.', execution=None)
    method = dict(task_id='method', work_id='wm', role='method', state='returned', refs=list(materials),
        material_scope=deepcopy(scope), reply=dict(method_id=association.ASSOCIATION,
            delivery_change=dict(type='unchanged'), research_design=design))
    items = [data, method]
    choices = [dict(task_id=i['task_id'], work_id=i['work_id'], role=i['role'], outcome='adopt',
        plan_readiness='ready', delivery=None) for i in items]
    prior = next(i for i in items if i['role'] == previous)
    prior['review'] = dict(owner_work_id='owner', step_binding='step', result_binding='original-result',
        application=dict(kind='review_work'), choice=next(c for c in choices if c['role'] == previous))
    current = next(i for i in items if i is not prior)
    packet = dict(question='Question.', first_reply=dict(minimum_delivery='Question.'), pending_peer_updates=[],
        items=[current], history_items=[prior], materials=materials,
        review_scope=dict(protocol='published_round_review_v1', round_id='round', publication_binding='dispatch',
                          task_ids=[current['task_id']]))
    summary = dict(next_step='prepare_plan', items=[c for c in choices if c['role'] != previous],
        plan_selection=dict(data_task_id='data', data_work_id='wd', method_task_id='method', method_work_id='wm'))
    return packet, summary, data, method, material


@pytest.mark.parametrize('previous', ['data', 'method'])
def test_plan_selection_requires_explicit_prior_adoption_and_readiness(previous):
    packet, summary, data, method, _ = selection(previous)
    assert association.recommended(packet, summary)
    assert design_handoff.adopted(packet, summary) == method['reply']['research_design']
    old = packet['history_items'][0]
    old['review']['choice']['plan_readiness'] = 'unknown'
    assert not association.recommended(packet, summary)
    old['review']['choice']['outcome'] = 'maintain'
    if previous == 'method':
        assert design_handoff.adopted(packet, summary) is None
    del old['review']
    assert not association.recommended(packet, summary)
    if previous == 'method':
        assert design_handoff.adopted(packet, summary) is None
    summary['plan_selection']['data_work_id'] = 'superseded'
    with pytest.raises(ValueError):
        association.recommended(packet, summary)


def test_fixed_description_separates_registered_data_from_shared_design(tmp_path):
    packet, summary, data, method, material = selection()
    method['reply']['method_id'] = description.DESCRIPTION
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        dispatch.bootstrap(db, 'v', project='fixture', question=packet['question'], materials=packet['materials'],
            lead_request_binding=seal('lead'), authorization_binding=seal('authority'))
        def reviewed():
            pair = summaries.selected_pair(packet, summary)
            return description._reviewed_spec(db, 'v', packet, summary, pair, material)
        assert reviewed()
        data['reply']['refs'] = ['dataset', description.SOURCE]
        assert not reviewed()
        data['reply']['refs'] = [description.SOURCE]
        assert not reviewed()
        data['reply']['refs'] = ['dataset']
        method['material_scope']['source_versions'][description.SOURCE] = 'changed'
        assert not reviewed()
        method['material_scope']['source_versions'][description.SOURCE] = data['material_scope']['source_versions'][description.SOURCE]
        data['review']['choice']['plan_readiness'] = 'blocked'
        assert not reviewed()
        # A frozen pre-round selection retains its original plan contract.
        packet.pop('review_scope')
        packet.pop('history_items')
        packet['items'].append(data)
        summary['items'].append(data.pop('review')['choice'])
        data['reply']['refs'] = [description.SOURCE]
        assert reviewed()
