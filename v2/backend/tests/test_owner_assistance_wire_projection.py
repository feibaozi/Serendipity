"""New lead wires carry helper opinions without replaying full source packets."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import owner_assistance_wire_projection as outbound
from app.research_lab import team_owner_work as owner, team_dispatch as dispatch
from app.research_lab.planning import canonical
from test_team_lead_owner_work import prepared, paid


def following_helper(db):
    wid, _, _, _ = prepared(db)
    first = owner.prepare(db, 'v', wid)
    raw = dict(ask_role=dict(role='observer', question='Which limits remain?',
        decision_use='Review the original scope.', refs=['catalog']))
    accepted = owner.receive(db, 'v', wid, step_binding=first['binding'], raw=raw, producer=paid(first))
    assert accepted['state'] == 'waiting'
    helper, = dispatch.status(db, 'v')['tasks'].values()
    request = dispatch.dispatch(db, 'v', helper['task_id'])
    reply = dict(status='supported', finding='Only the declared scope is known.', refs=['catalog'])
    dispatch.collect(db, 'v', helper['task_id'], binding=request['binding'], reply=reply)
    packet = owner.prepare(db, 'v', wid)
    return packet, reply


def objects(value):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)
    elif isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return
        if isinstance(parsed, (dict, list)):
            yield from objects(parsed)


def test_normal_lead_helper_projection_retains_opinion_refs_and_immutable_local_original(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        packet, reply = following_helper(db)
        packet['owner_assistance_wire_protocol'] = outbound.VERSION
        original = deepcopy(packet)
        view = outbound.project(packet)
        assert packet == original
        assert view['stage_origin']['stage'] == 'lead'
        assert view['schema'] == packet['schema']
        assert view['source_owner_packet_binding'] == packet['binding']
        assert reply['finding'] in canonical(view)
        peer_ref, = [ref for ref in packet['materials'] if ref.startswith('peer:')]
        assert peer_ref in view['material_directory']
        assert reply not in list(objects(view))
        assert 'source_scope' not in canonical(view)
        assert 'material_scope' not in canonical(view)
        assert packet['peer_messages'][0]['message']['reply'] == reply


@pytest.mark.parametrize('stage', sorted(outbound.STAGES))
def test_all_current_non_summary_stages_keep_explicit_business_scope(stage):
    packet = dict(owner_assistance_wire_protocol=outbound.VERSION, stage_origin=dict(stage=stage),
        binding='source-packet', instruction='Review the bounded task.', schema={'type': 'object'},
        question='What can be concluded?', current_business_request=dict(stage=stage, question='Original question.',
            materials={'catalog': 'LOCAL_ONLY_CASE_RENDERING'}, tasks=[dict(task_id='task', role='data', state='returned',
                refs=['catalog'], returned=dict(work_id='work', proposal='LOCAL_ONLY_FULL_RENDERING',
                    limits=[dict(kind='missing', text='Coverage remains unknown.', refs=['catalog'])], evidence_refs=['catalog']))]),
        materials={'catalog': 'LOCAL_ONLY_CASE_RENDERING'})
    view = outbound.project(packet)
    text = canonical(view)
    assert view['current_business_request']['stage'] == stage
    assert 'Coverage remains unknown.' in text and 'catalog' in text
    assert 'LOCAL_ONLY_CASE_RENDERING' not in text and 'LOCAL_ONLY_FULL_RENDERING' not in text


@pytest.mark.parametrize('mutation', ['protocol', 'stage', 'packet_container', 'business_container', 'nested_work'])
def test_unknown_non_summary_wire_shapes_fail_closed(mutation):
    packet = dict(owner_assistance_wire_protocol=outbound.VERSION, stage_origin=dict(stage='lead'), binding='frozen',
        instruction='Review.', schema={'type': 'object'}, current_business_request=dict(stage='lead'))
    if mutation == 'protocol':
        packet.pop('owner_assistance_wire_protocol')
    elif mutation == 'stage':
        packet['stage_origin']['stage'] = 'future_stage'
    elif mutation == 'packet_container':
        packet['new_archive'] = {'raw': 'PRIVATE_OLD_REPLY'}
    elif mutation == 'business_container':
        packet['current_business_request']['new_archive'] = {'raw': 'PRIVATE_OLD_REPLY'}
    else:
        packet['current_business_request']['old_work'] = dict(work_id='w', role='data', proposal='Rendered full reply only')
    with pytest.raises(ValueError):
        outbound.project(packet)


def test_local_path_inside_helper_opinion_is_rejected():
    packet = dict(owner_assistance_wire_protocol=outbound.VERSION, stage_origin=dict(stage='lead'), binding='frozen',
        instruction='Review.', schema={'type': 'object'}, current_business_request=dict(stage='lead'),
        peer_messages=[dict(message=dict(op='answer', reply=dict(status='supported',
            finding='See C:/private/observations.parquet', refs=['catalog'])))])
    with pytest.raises(ValueError):
        outbound.project(packet)


def test_actual_peer_update_business_keeps_typed_old_work_without_full_submissions(tmp_path):
    from test_team_peer_owner_work import source
    from app.research_lab import team_peer_update_work as adapter
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, actual = source(db)
        selected = adapter.select_episode(db, 'v', 'fixture', actual)
        wid = owner.ensure(db, 'v', 'fixture', selected['stage_origin'], selected['activation'])
        packet = owner.prepare(db, 'v', wid)
        packet['owner_assistance_wire_protocol'] = outbound.VERSION
        original = deepcopy(packet)
        view = outbound.project(packet)
        assert packet == original
        assert view['current_business_request']['old_work']['work_id'] == packet['current_business_request']['old_work']['work_id']
        assert view['current_business_request']['old_work']['review_opinion']
        assert 'source_scope' not in canonical(view)
        assert 'rendered_text' not in canonical(view)
