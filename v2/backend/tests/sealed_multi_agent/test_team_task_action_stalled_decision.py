"""The rejection stage locates an action; the actual task kind determines authority."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_action_repair as action, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as review
from test_team_dispatch import sample_reply


def terminal(db, *, helper=False, hold=False):
    materials = dict(catalog='Approved synthetic catalogue.')
    first = compile_jobs('银行与科技资料口径及时点限制。', dict(initial_answer='先核已审口径，独立留存。',
        minimum_delivery='口径、时点限制与未决项。', assignments=[dict(task_ref=role, role=role, goal='核资料边界。',
            completion_criteria='保留出处和缺口。', refs=['catalog'], depends_on=[]) for role in ('data', 'custodian')]),
        review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question='银行与科技资料口径及时点限制。', materials=materials, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    sent = dispatch.dispatch(db, 'v', tasks['data'])
    request = None
    target = tasks['data']
    if helper:
        request = peer.submit_task(db, 'v', sent['binding'], dict(role='observer', question='目录能否证明覆盖？',
            decision_use='决定原覆盖限制怎样保留。', refs=['catalog'], continuation=None))
        target = request['task_id']
        sent = dispatch.dispatch(db, 'v', target)
    bad = dict(task_progress=dict(summary='PRIVATE_BAD_ACTION_TEXT', evidence_refs=['catalog'], unresolved='仍需核时点边界。',
        next_action='advance', approach='逐项核对原题与已审口径。', decision_use='决定当前可交付范围。', wait_for=None))
    dispatch.collect(db, 'v', target, binding=sent['binding'], error='Known progress action rejection', rejected_reply=bad)
    base = action.base(db, 'v', target, project='fixture')
    rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad,
        errors=rejection.safe_action_errors(base, bad, ValueError('unsafe')), producer=base['origin_producer'], origin=base)
    packet = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'], base_request=base, project='fixture')
    raw = dict(hold=True, reason='需要核对不同办法。', reopen_when='出现可核新办法或依据。') if hold else deepcopy(bad)
    if not hold:
        raw['task_progress'].update(summary='只换说明，仍无合法后继动作。', next_action='another-invalid-action')
    action.receive(db, 'v', target, packet=packet, raw=raw,
        producer=dict(slot='repair_' + base['role'], ticket=rejection.ticket('fixture', packet), wire_hash='a' * 64))
    family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
    source = dict(stage='task_action', request_binding=base['origin_ticket'], terminal_result_binding=family['result']['binding'], terminal_status=family['status'])
    return tasks, target, request, source, family


def replacement(role='data'):
    return dict(action='replace_task', reason='保留原问题，以不同办法核查当前可交付范围。',
        new_task=dict(role=role, goal='区分目录口径与时点限制。', completion_criteria='给出处、可答部分和未决项。',
            refs=['catalog'], depends_on=[], approach='分别对照已审字段说明和登记时点，不重发原非法进度动作。',
            decision_use='判断当前哪些范围能交付、哪些需待审后续设计。'), redirects=[])


def test_primary_action_terminal_is_discovered_under_its_real_stage(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, target, _, source, family = terminal(db)
        assert review.pending_sources(db, 'v') == [source]
        packet = review.prepare(db, 'v', source, 'fixture')
        assert packet['source']['stage'] == 'task_action' and packet['task_kind'] == 'primary'
        assert packet['action_kind'] == 'task_progress'
        assert packet['peer_context'] is None and packet['peer_share_scope'] is None
        assert packet['affected_task_ids'] == [target]
        assert rejection.replay(db, 'v', 'task_action', source['request_binding']) == family
        assert 'PRIVATE_' not in json.dumps(packet)


def test_primary_action_terminal_advertises_full_replacement_without_stop_only_restriction(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert review.require_decision(packet, replacement()) == replacement()
        assert set(packet['schema']['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        assert review.require_claim(db, 'v', packet, current=True) == packet


@pytest.mark.parametrize('field,value', [('task_kind', 'assistance'), ('action_kind', 'ask_role')])
def test_task_kind_and_action_kind_cannot_be_guessed_from_the_stage_or_bad_raw(tmp_path, field, value):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, family = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        altered = deepcopy(packet)
        altered[field] = value
        with pytest.raises(ValueError):
            review._require_frozen_facts(db, 'v', altered, family)
        with pytest.raises(ValueError):
            review.prepare(db, 'v', dict(source, stage='primary'), 'fixture')


def test_helper_action_uses_exact_published_failure_without_inventing_ordinary_repair_origin(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, target, request, source, family = terminal(db, helper=True)
        assert family['origin']['kind'] == 'assistance' and 'repair_of_failure' not in family['origin']
        packet = review.prepare(db, 'v', source, 'fixture')
        failure = peer.require_failure(db, 'v', request['request_id'], target, family['origin']['request_binding'])
        assert packet['task_kind'] == 'assistance' and packet['source']['stage'] == 'task_action'
        assert packet['action_kind'] == 'task_progress' and packet['affected_task_ids'] == [target]
        assert packet['peer_context']['helper_task_id'] == target and packet['peer_context']['parent_task_id'] == tasks['data']
        assert packet['peer_context']['failure_message_id'] == failure['message_id']
        assert packet['peer_context']['seen_failure_message_id'] is None
        assert review.require_decision(packet, replacement('challenge')) == replacement('challenge')
        assert review.require_claim(db, 'v', packet, current=False) == packet
        assert 'PRIVATE_' not in json.dumps(packet)


def test_action_hold_retains_typed_origin_and_valid_reopening_opinion(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, _ = terminal(db, hold=True)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert source['terminal_status'] == 'hold' and packet['task_kind'] == 'primary'
        item, = [item for item in packet['tasks'] if item['source_task']]
        assert item['hold_opinion'] == dict(reason='需要核对不同办法。', reopen_when='出现可核新办法或依据。')
        assert review.pending_sources(db, 'v') == [source]


def test_owner_repair_preserves_real_action_stage_and_actual_task_kind(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, original_family = terminal(db)
        original = review.prepare(db, 'v', source, 'fixture')
        bad = replacement()
        bad['new_task']['refs'] = ['PRIVATE_BAD_OWNER_REF']
        old_producer = dict(slot='review_stalled', ticket=review.ticket(original), wire_hash='b' * 64)
        record = review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=old_producer)
        assert record['status'] == 'rejected'
        base = review.repair_base(db, 'v', source)
        rejection.record(db, 'v', 'stalled_review', original['binding'], raw=bad,
            errors=rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe')), producer=old_producer)
        packet = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
        assert packet['evidence']['source'] == source
        assert packet['evidence']['task_kind'] == 'primary' and packet['evidence']['action_kind'] == 'task_progress'
        assert 'PRIVATE_' not in json.dumps(packet)
        family = rejection.receive(db, 'v', 'stalled_review', original['binding'], binding=packet['binding'], raw=replacement(),
            producer=dict(slot='repair_stalled_review', ticket=rejection.ticket('fixture', packet), wire_hash='c' * 64), status='accepted')
        assert family['status'] == 'accepted' and family['result']['raw'] == replacement()
        assert review.require_repair_base(db, 'v', base, current=False) == base
        assert rejection.replay(db, 'v', 'task_action', source['request_binding']) == original_family


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
def test_ordinary_terminal_adds_explicit_kind_and_null_action_without_changing_its_source(kind, tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        if kind == 'primary':
            from test_team_stalled_review import terminal as ordinary
            _, source, _ = ordinary(db)
        else:
            from test_team_assistance_stalled_decision import terminal as ordinary
            _, _, _, source, _, _ = ordinary(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert packet['task_kind'] == kind and packet['action_kind'] is None
        assert packet['source'] == source and source['stage'] == kind
        assert review.require_claim(db, 'v', packet, current=True) == packet
