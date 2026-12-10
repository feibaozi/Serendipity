"""An owner's exact paid known rejection, rather than a local status, authorizes correction."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.api.research_team_round import RoleReceiptPending
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_coordination_transport import scenario
from test_team_coordination_repair_transport import repair_scenario
from test_team_owner_work_transport import owner_scenario, receive


def replies():
    valid = dict(summary='已核相关真实成果，继续处理原协调案的证据边界。', evidence_refs=['intraday_catalogue'],
        unresolved='本案是否仍需要独立核对目录覆盖限制？', next_action='continue', wait_for=None,
        approach='先核现有成果和必要协助的用途，再决定依赖。', decision_use='决定后续协助与解释采用的边界。')
    invalid = dict(valid, summary='LOCAL_BAD_OWNER_STEP_RAW', next_action='LOCAL_INVALID_ADVANCE')
    return dict(task_progress=invalid), dict(task_progress=valid)


def reject(s, packet, raw):
    producer = dict(slot='owner_work', ticket=transport.owner_work_ticket(s['project'], s['version'], packet),
                    wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['owner'].receive(db, s['version'], s['owner_work_id'], step_binding=packet['binding'], raw=raw, producer=producer)
        known = s['owner'].require_known_result(db, s['version'], s['owner_work_id'], packet['binding'])
        assert set(known) == {'packet', 'status', 'raw', 'producer', 'result_binding', 'safe_errors'}
        assert known['status'] == 'rejected' and known['raw'] == raw
        with pytest.raises(ValueError):
            s['owner'].require_result(db, s['version'], s['owner_work_id'], packet['binding'])
        child = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    return known, child


def test_actual_paid_owner_rejection_returns_to_same_owner_with_safe_context(owner_scenario):
    s = owner_scenario()
    bad, good = replies()
    s['owner_outputs'][:] = [bad, good]
    first = s['owner_packet']
    first_ticket = transport.owner_work_ticket(s['project'], s['version'], first)
    raw = s['provider'].owner_work(first, first_ticket)
    known, child = reject(s, first, raw)
    assert child['owner_work_id'] == first['owner_work_id'] and child['stage_origin'] == first['stage_origin']
    assert child['parent_step_binding'] == known['result_binding']
    assert child['repair_context'] == {key: known[key] for key in ('result_binding', 'safe_errors')} | dict(step_binding=first['binding'])
    assert dict(kind='owner_rejection', owner_work_id=s['owner_work_id'], step_binding=first['binding'],
                result_binding=known['result_binding']) in child['input_origins']
    assert dict(path=['task_progress', 'next_action'], rule='schema_validation') in child['repair_context']['safe_errors']['issues']
    assert all(child['materials'][ref] == value and child['source_versions'][ref] == first['source_versions'][ref]
               for ref, value in first['materials'].items())
    assert 'LOCAL_BAD_OWNER_STEP_RAW' not in json.dumps(child)
    assert 'LOCAL_INVALID_ADVANCE' not in json.dumps(child)
    assert s['provider'].known_owner_work(first, first_ticket) == bad
    child_ticket = transport.owner_work_ticket(s['project'], s['version'], child)
    assert child_ticket != first_ticket and s['provider'].known_owner_work(child, child_ticket) is None
    corrected = s['provider'].owner_work(child, child_ticket)
    assert corrected == good
    receipt = receive(s, child, corrected)
    assert set(receipt) == {'owner_work_id', 'step_binding', 'context_binding', 'producer', 'result_binding', 'output_kind', 'value', 'application'}
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        preserved = s['owner'].require_known_result(db, s['version'], s['owner_work_id'], first['binding'])
        assert preserved == known
        accepted = s['owner'].require_known_result(db, s['version'], s['owner_work_id'], child['binding'])
        assert accepted['status'] == 'accepted' and accepted['safe_errors'] is None
        assert accepted['result_binding'] == receipt['result_binding']
    assert s['provider'].known_owner_work(child, child_ticket) == good
    assert s['calls'].count('owner_work') == 2


@pytest.mark.parametrize('origin', ['local', 'changed_raw'])
def test_local_or_altered_owner_rejection_does_not_authorize_a_paid_correction(owner_scenario, origin):
    s = owner_scenario()
    bad, good = replies()
    s['owner_outputs'][:] = [bad, good]
    first = s['owner_packet']
    raw = deepcopy(bad) if origin == 'local' else s['provider'].owner_work(
        first, transport.owner_work_ticket(s['project'], s['version'], first))
    if origin == 'changed_raw':
        raw['task_progress']['summary'] = 'LOCAL_CHANGED_TEXT_ABSENT_FROM_THE_PAID_REPLY'
    _, child = reject(s, first, raw)
    before = list(s['calls'])
    with pytest.raises(ValueError, match='paid'):
        s['provider'].owner_work(child, transport.owner_work_ticket(s['project'], s['version'], child))
    assert s['calls'] == before


def test_unknown_correction_keeps_its_original_claim_without_a_third_step(owner_scenario):
    s = owner_scenario()
    bad, good = replies()
    s['owner_outputs'][:] = [bad, good]
    first = s['owner_packet']
    raw = s['provider'].owner_work(first, transport.owner_work_ticket(s['project'], s['version'], first))
    _, child = reject(s, first, raw)
    s['owner_unknown'] = True
    ticket = transport.owner_work_ticket(s['project'], s['version'], child)
    with pytest.raises(RoleReceiptPending):
        s['provider'].owner_work(child, ticket)
    assert s['provider'].known_owner_work(child, ticket) is None
    with closing(sqlite3.connect(s['path'])) as db, db:
        assert s['owner'].prepare(db, s['version'], s['owner_work_id']) == child
        with pytest.raises(ValueError):
            s['owner'].require_known_result(db, s['version'], s['owner_work_id'], child['binding'])
        assert len(s['owner'].replay(db, s['version'], s['owner_work_id'])['steps']) == 2
    with pytest.raises(RoleReceiptPending):
        s['provider'].owner_work(child, ticket)
    assert s['calls'].count('owner_work') == 2


def test_correction_cannot_change_its_immediate_result_parent_or_repair_context(owner_scenario):
    s = owner_scenario()
    bad, good = replies()
    s['owner_outputs'][:] = [bad, good]
    first = s['owner_packet']
    raw = s['provider'].owner_work(first, transport.owner_work_ticket(s['project'], s['version'], first))
    _, child = reject(s, first, raw)
    before = list(s['calls'])
    for field in ('parent_step_binding', 'repair_context', 'input_origins'):
        changed = deepcopy(child)
        if field == 'parent_step_binding':
            changed[field] = 'f' * 64
        elif field == 'repair_context':
            changed[field]['result_binding'] = 'f' * 64
        else:
            source, = [item for item in changed[field] if item['kind'] == 'owner_rejection']
            source['owner_work_id'] = 'f' * 64
        changed['binding'] = seal({key: value for key, value in changed.items() if key != 'binding'})
        with pytest.raises(ValueError):
            s['provider'].owner_work(changed, transport.owner_work_ticket(s['project'], s['version'], changed))
        assert s['calls'] == before


def test_same_objective_rejection_is_known_but_does_not_create_another_correction(owner_scenario):
    s = owner_scenario()
    bad, _ = replies()
    second_bad = deepcopy(bad)
    second_bad['task_progress'].update(summary='Only wording changed.', approach='Still the same objective invalid action.',
                                      next_action='ANOTHER_INVALID_RANDOM_ACTION')
    s['owner_outputs'][:] = [bad, second_bad]
    first = s['owner_packet']
    raw = s['provider'].owner_work(first, transport.owner_work_ticket(s['project'], s['version'], first))
    _, child = reject(s, first, raw)
    ticket = transport.owner_work_ticket(s['project'], s['version'], child)
    repeated = s['provider'].owner_work(child, ticket)
    producer = dict(slot='owner_work', ticket=ticket, wire_hash=seal(s['provider']._messages(child)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        s['owner'].receive(db, s['version'], s['owner_work_id'], step_binding=child['binding'], raw=repeated, producer=producer)
        known = s['owner'].require_known_result(db, s['version'], s['owner_work_id'], child['binding'])
        assert known['status'] == 'no_progress' and known['raw'] == repeated
        with pytest.raises(ValueError):
            s['owner'].prepare(db, s['version'], s['owner_work_id'])
        assert len(s['owner'].replay(db, s['version'], s['owner_work_id'])['steps']) == 2
    assert s['provider'].known_owner_work(child, ticket) == repeated
    assert s['calls'].count('owner_work') == 2
