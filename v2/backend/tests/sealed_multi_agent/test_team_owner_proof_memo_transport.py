"""Count real paid receipt verification in one owner proof, without a research-call cap."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.model_access import ModelAccess
from test_research_lab_dialogue_u2 import env
from test_team_coordination_transport import scenario
from test_team_coordination_repair_transport import repair_scenario
from test_team_owner_work_transport import owner_scenario, receive


def test_seven_paid_owner_steps_require_one_actual_lookup_each(owner_scenario, monkeypatch):
    s = owner_scenario()
    # Fixed engineering iterations measure proof work only, not autonomous research progress.
    s['owner_outputs'][:] = [dict(task_progress=dict(
        summary='Fixed engineering progress '+str(index), evidence_refs=['intraday_catalogue'],
        unresolved='Which scoped limitation still needs review?', next_action='continue', wait_for=None,
        approach='Inspect the already approved assertion in engineering iteration '+str(index),
        decision_use='Retain the original question and its unverified coverage limitation.')) for index in range(1, 8)]
    packet = s['owner_packet']
    for index in range(7):
        ticket = transport.owner_work_ticket(s['project'], s['version'], packet)
        raw = s['provider'].owner_work(packet, ticket)
        receipt = receive(s, packet, raw)
        print('OWNER_PROOF_SETUP_STEP '+json.dumps(dict(step=index+1, ticket=ticket[:12]), ensure_ascii=False), flush=True)
        if index < 6:
            with closing(sqlite3.connect(s['path'])) as db, db:
                packet = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    assert s['calls'].count('owner_work') == 7
    lookups = []
    original = transport._known_reply

    def counted(root, project, slot, ticket, chain=None, *, expected_wire_hash=None):
        lookups.append((slot, ticket))
        return original(root, project, slot, ticket, chain, expected_wire_hash=expected_wire_hash)

    monkeypatch.setattr(transport, '_known_reply', counted)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    owner_lookups = [ticket for slot, ticket in lookups if slot == 'owner_work']
    unique = set(owner_lookups)
    print('OWNER_PAID_PROOF_COUNTS '+json.dumps(dict(owner_work=s['owner_work_id'],
        owner_lookups=len(owner_lookups), unique_steps=len(unique), all_lookups=len(lookups),
        slots=dict(Counter(slot for slot, _ in lookups)),
        owner_ticket_counts={ticket[:12]: count for ticket, count in Counter(owner_lookups).items()})), flush=True)
    assert len(unique) == 7
    assert len(owner_lookups) <= 7


def paid_step(owner_scenario):
    s = owner_scenario()
    progress = dict(summary='Fixed engineering progress for one original paid proof.', evidence_refs=['intraday_catalogue'],
        unresolved='Which approved limitation remains?', next_action='continue', wait_for=None,
        approach='Inspect the reviewed catalogue boundary.', decision_use='Keep the original question and unknowns.')
    s['owner_outputs'][:] = [dict(task_progress=progress), dict(task_progress=dict(progress, summary='Next fixed engineering progress.'))]
    packet = s['owner_packet']
    ticket = transport.owner_work_ticket(s['project'], s['version'], packet)
    raw = s['provider'].owner_work(packet, ticket)
    receipt = receive(s, packet, raw)
    return s, packet, ticket, receipt


def correct_source(s):
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook = dispatch.status(db, s['version'])['notebook']
        state = dispatch.ws.view(db, notebook)
        material = json.loads(state['sources']['intraday_catalogue'])
        material['engineering_changed_source'] = True
        dispatch.ws.correct_source(db, notebook, parent=state['head'], ref='intraday_catalogue',
            value=json.dumps(material), reason='Isolated engineering current-source change.')


def test_same_snapshot_memo_preserves_exact_packet_path_cycle_and_current_admission(owner_scenario, monkeypatch):
    s, packet, _, _ = paid_step(owner_scenario)
    lookups = []
    original = transport._known_reply
    def counted(root, project, slot, ticket, chain=None, *, expected_wire_hash=None):
        if slot == 'owner_work':
            lookups.append(ticket)
        return original(root, project, slot, ticket, chain, expected_wire_hash=expected_wire_hash)
    monkeypatch.setattr(transport, '_known_reply', counted)
    with closing(sqlite3.connect(s['path'].as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        owner_memo, scope_memo = {}, {}
        def prove(**kwargs):
            return transport._owner_known_step_paid(db, s['root'], s['project'], s['version'], s['chain'],
                s['owner_work_id'], packet['binding'], owner_memo=owner_memo, scope_memo=scope_memo, **kwargs)
        known = prove()
        preserved = deepcopy(known)
        known['packet']['materials']['_question'] = 'LOCAL_CALLER_MUTATION'
        known['raw']['task_progress']['evidence_refs'].append('LOCAL_CALLER_MUTATION')
        assert prove() == preserved and len(lookups) == 1
        with pytest.raises(ValueError, match='cyclic'):
            prove(visiting=frozenset({('owner_step', s['owner_work_id'], packet['binding'])}))
        for field in ('materials', 'repair_context'):
            changed = deepcopy(packet)
            if field == 'materials':
                changed[field]['_question'] = 'LOCAL_SAME_BINDING_CHANGED_INPUT'
            else:
                changed[field] = dict(step_binding='f'*64, result_binding='f'*64, safe_errors=dict(issues=[]))
            with pytest.raises(ValueError):
                transport._owner_work_projection(db, s['root'], s['project'], s['version'], s['chain'], changed,
                    transport.owner_work_ticket(s['project'], s['version'], changed), for_send=False,
                    owner_memo=owner_memo, scope_memo=scope_memo)
        assert prove() == preserved and len(lookups) == 1
        # Accepted history is provable, while the same step is no longer a fresh send target.
        with pytest.raises(ValueError, match='outstanding|applying'):
            transport._owner_work_projection(db, s['root'], s['project'], s['version'], s['chain'], packet,
                transport.owner_work_ticket(s['project'], s['version'], packet), for_send=True,
                owner_memo=owner_memo, scope_memo=scope_memo)


def test_failed_paid_lookup_is_not_cached_in_the_same_snapshot(owner_scenario, monkeypatch):
    s, packet, _, _ = paid_step(owner_scenario)
    original = transport._known_reply
    attempted = []
    def once_wrong(root, project, slot, ticket, chain=None, *, expected_wire_hash=None):
        actual = original(root, project, slot, ticket, chain, expected_wire_hash=expected_wire_hash)
        if slot == 'owner_work':
            attempted.append(ticket)
            if len(attempted) == 1:
                return dict(task_progress=dict(actual['task_progress'], summary='LOCAL_WRONG_PAID_REPLY'))
        return actual
    monkeypatch.setattr(transport, '_known_reply', once_wrong)
    with closing(sqlite3.connect(s['path'].as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        owner_memo, scope_memo = {}, {}
        def prove():
            return transport._owner_known_step_paid(db, s['root'], s['project'], s['version'], s['chain'],
                s['owner_work_id'], packet['binding'], owner_memo=owner_memo, scope_memo=scope_memo)
        with pytest.raises(ValueError, match='paid'):
            prove()
        assert not owner_memo
        assert prove()['packet'] == packet and len(attempted) == 2 and len(owner_memo) == 1


@pytest.mark.parametrize('change', ['source', 'known_raw', 'permission'])
def test_new_proof_or_send_rechecks_changes_after_a_successful_proof(owner_scenario, change):
    s, _, ticket, receipt = paid_step(owner_scenario)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    before = list(s['calls'])
    if change == 'source':
        correct_source(s)
    elif change == 'known_raw':
        with s['workspace'].connection() as db:
            result = json.loads(db.execute('SELECT result FROM model_receipts WHERE request_key=?', (ticket,)).fetchone()[0])
            result['understanding']['task_progress']['summary'] = 'ISOLATED_CHANGED_KNOWN_RAW'
            result['content'] = json.dumps(result['understanding'])
            db.execute('UPDATE model_receipts SET result=? WHERE request_key=?', (json.dumps(result), ticket))
    else:
        with closing(sqlite3.connect(s['path'])) as db, db:
            next_packet = s['owner'].prepare(db, s['version'], s['owner_work_id'])
        ResearchChain(s['workspace']).stop(s['chain'], 'user_stop', 'Isolated engineering permission withdrawal.')
    with pytest.raises(ValueError):
        if change == 'permission':
            # Reading immutable paid history is distinct from permission for another send.
            s['provider'].owner_work(next_packet, transport.owner_work_ticket(s['project'], s['version'], next_packet))
        else:
            transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], receipt)
    assert s['calls'] == before


@pytest.mark.parametrize('change', ['source', 'grant'])
def test_before_send_uses_fresh_proof_after_preflight_and_sends_nothing_on_change(owner_scenario, monkeypatch, change):
    s, _, _, _ = paid_step(owner_scenario)
    with closing(sqlite3.connect(s['path'])) as db, db:
        packet = s['owner'].prepare(db, s['version'], s['owner_work_id'])
    proof_maps = []
    project = transport._owner_work_projection
    def observe(*args, **kwargs):
        if kwargs['for_send']:
            proof_maps.append((kwargs['owner_memo'], kwargs['scope_memo']))
        return project(*args, **kwargs)
    monkeypatch.setattr(transport, '_owner_work_projection', observe)
    before_send = ModelAccess._before_send
    entered = []
    def change_at_transport(access, grant):
        if grant['purpose'] == 'precompute_team:owner_work':
            entered.append(grant['grant_id'])
            assert len(proof_maps) >= 3  # preflight, initial guard, locked reservation guard
            if change == 'source':
                correct_source(s)
            else:
                access.revoke(grant['grant_id'])
        return before_send(access, grant)
    monkeypatch.setattr(ModelAccess, '_before_send', change_at_transport)
    before = list(s['calls'])
    with pytest.raises((ValueError, transport.research_team_round.RoleReceiptPending)):
        s['provider'].owner_work(packet, transport.owner_work_ticket(s['project'], s['version'], packet))
    assert len(entered) == 1 and len(proof_maps) >= 4
    assert len({id(item[0]) for item in proof_maps}) == len(proof_maps)
    assert len({id(item[1]) for item in proof_maps}) == len(proof_maps)
    assert s['calls'] == before
