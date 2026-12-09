"""A helper terminal has its own lead source, never the parent's primary identity."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as review
from test_team_dispatch import sample_reply


def terminal(db, *, hold=False, parent_mode='waiting'):
    materials = dict(catalog='Approved synthetic catalogue.')
    first = compile_jobs('银行与科技资料口径及覆盖限制。', dict(initial_answer='先核口径并独立留存。',
        minimum_delivery='来源、覆盖限制与未决项。', assignments=[dict(task_ref=role, role=role, goal='核当前已审范围。',
            completion_criteria='提交出处与缺口。', refs=['catalog'], depends_on=[]) for role in ('data', 'custodian')]),
        review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question='银行与科技资料口径及覆盖限制。', materials=materials, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    parent = dispatch.dispatch(db, 'v', tasks['data'])
    request = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录能否证明实际覆盖？',
        decision_use='据此保留覆盖限制并选择下一步。', refs=['catalog'], continuation=None))
    helper = request['task_id']
    sent = dispatch.dispatch(db, 'v', helper)
    bad = dict(status='supported', finding='LOCAL_BAD_HELPER_TEXT', refs=['LOCAL_BAD_HELPER_REF'])
    dispatch.collect(db, 'v', helper, binding=sent['binding'], error='Known peer contract rejection', rejected_reply=bad)
    base = assistance.base(db, 'v', helper, project='fixture')
    rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad,
        errors=rejection.safe_assistance_errors(base, bad, ValueError('unsafe')), producer=base['origin_producer'], origin=base)
    packet = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
    repaired = dict(hold=True, reason='需要另一个有据办法。', reopen_when='出现新的可核依据或不同方案。') if hold else dict(bad, finding='仅换说明。', refs=['ANOTHER_BAD_HELPER_REF'])
    assistance.receive(db, 'v', helper, packet=packet, raw=repaired,
        producer=dict(slot='repair_observer', ticket=rejection.ticket('fixture', packet), wire_hash='a' * 64))
    family = rejection.replay(db, 'v', 'assistance', base['origin_ticket'])
    second = dispatch.dispatch(db, 'v', tasks['data'])
    if parent_mode == 'waiting':
        dispatch.checkpoint(db, 'v', tasks['data'], binding=second['binding'], progress=dict(summary='已见协助失败。',
            evidence_refs=['catalog'], unresolved='等这份原协助的新消息。', next_action='wait',
            approach='不重发原失败，等待有出处处置。', decision_use='处置后自行判断下一步。',
            wait_for=dict(kind='peer', request_id=request['request_id'])))
    source = dict(stage='assistance', request_binding=base['origin_ticket'], terminal_result_binding=family['result']['binding'], terminal_status=family['status'])
    return tasks, helper, request, source, second, family


def test_helper_no_progress_is_a_pending_source_and_retains_its_real_peer_origin(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, helper, request, source, parent, family = terminal(db)
        assert review.pending_sources(db, 'v') == [source]
        packet = review.prepare(db, 'v', source, 'fixture')
        assert packet['affected_task_ids'] == [helper]
        assert packet['peer_context'] == dict(request_id=request['request_id'], parent_task_id=tasks['data'], helper_task_id=helper,
            question='目录能否证明实际覆盖？', decision_use='据此保留覆盖限制并选择下一步。',
            failure_message_id=family['origin']['repair_of_failure'], parent_state='waiting_input',
            parent_request_binding=parent['binding'], seen_failure_message_id=family['origin']['repair_of_failure'])
        assert 'LOCAL_BAD_' not in json.dumps(packet) and 'ANOTHER_BAD_HELPER_REF' not in json.dumps(packet)
        assert rejection.replay(db, 'v', 'assistance', source['request_binding']) == family


def test_assistance_schema_keeps_exact_helper_stop_and_explicit_shared_reassignment(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, helper, _, source, _, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert set(packet['schema']['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        assert packet['schema']['$defs']['StopDecision']['properties']['affected_task_ids']['items']['enum'] == [helper]
        assert packet['schema']['$defs']['ReplaceDecision']['properties']['redirects']['maxItems'] == 0
        options = review.decision_options(packet)
        assert options['allowed_roles'] == sorted(dispatch.TARGET)
        assert set(options['allowed_dependency_task_ids']) == set(tasks.values())
        assert options['allowed_redirect_task_ids'] == []
        assert options['allowed_refs'] == sorted(packet['peer_share_scope']['materials'])
        assert review.require_decision(packet, dict(action='stop_affected', reason='停止确切helper，父任务保留。', affected_task_ids=[helper]))
        with pytest.raises(ValueError):
            review.require_decision(packet, dict(action='stop_affected', reason='错误扩大到父任务。', affected_task_ids=[helper, tasks['data']]))


def test_parent_independent_progress_never_invalidates_the_frozen_helper_source(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, _, source, parent, _ = terminal(db, parent_mode='inflight')
        packet = review.prepare(db, 'v', source, 'fixture')
        frozen_context = deepcopy(packet['peer_context'])
        assert frozen_context['parent_state'] == 'dispatched' and frozen_context['parent_request_binding'] == parent['binding']
        dispatch.checkpoint(db, 'v', tasks['data'], binding=parent['binding'], progress=dict(summary='独立核对已审口径。',
            evidence_refs=['catalog'], unresolved='仍待原协助的有据处置。', next_action='continue',
            approach='先整理已得资料限制。', decision_use='明确可交部分。', wait_for=None))
        next_parent = dispatch.dispatch(db, 'v', tasks['data'])
        assert next_parent['binding'] != parent['binding']
        assert review.require_claim(db, 'v', packet, current=True) == packet
        assert review.require_claim(db, 'v', packet, current=False) == packet
        assert review.prepare(db, 'v', source, 'fixture') == packet and packet['peer_context'] == frozen_context


@pytest.mark.parametrize('field', ['request_id', 'failure_message_id', 'seen_failure_message_id', 'parent_request_binding'])
def test_peer_context_must_match_the_exact_consultation_and_dispatch_prefix(tmp_path, field):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, _, family = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        altered = deepcopy(packet)
        altered['peer_context'][field] = 'f' * 64
        with pytest.raises(ValueError, match='actual question and safe source'):
            review._require_frozen_facts(db, 'v', altered, family)


def test_assistance_source_cannot_be_relabelled_primary_and_hold_has_the_same_origin_proof(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, helper, _, source, _, family = terminal(db, hold=True)
        assert source['terminal_status'] == 'hold'
        assert review.pending_sources(db, 'v') == [source]
        packet = review.prepare(db, 'v', source, 'fixture')
        item, = [item for item in packet['tasks'] if item['source_task']]
        assert item['task_id'] == helper and item['kind'] == 'assistance' and item['hold_opinion']['reopen_when']
        assert packet['peer_context']['failure_message_id'] == family['origin']['repair_of_failure']
        with pytest.raises(ValueError):
            review.prepare(db, 'v', dict(source, stage='primary'), 'fixture')


def test_owner_repair_preserves_assistance_source_and_cannot_redirect_primary_tasks(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, helper, _, source, _, _ = terminal(db)
        original = review.prepare(db, 'v', source, 'fixture')
        bad = dict(action='stop_affected', reason='PRIVATE_REJECTED_OWNER_TEXT', affected_task_ids=[tasks['data']])
        old_producer = dict(slot='review_stalled', ticket=review.ticket(original), wire_hash='b' * 64)
        record = review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=old_producer)
        assert record['status'] == 'rejected' and record['raw'] == bad
        base = review.repair_base(db, 'v', source)
        rejection.record(db, 'v', 'stalled_review', original['binding'], raw=bad,
            errors=rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe')), producer=old_producer)
        packet = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
        assert packet['evidence']['source'] == source and packet['evidence']['peer_context'] == original['peer_context']
        assert set(packet['safe_errors']) == {'issues', 'allowed_task_ids', 'allowed_task_facts', 'allowed_roles', 'allowed_refs',
                                              'allowed_dependency_task_ids', 'allowed_redirect_task_ids'}
        assert packet['safe_errors']['allowed_roles'] == sorted(dispatch.TARGET)
        assert set(packet['safe_errors']['allowed_dependency_task_ids']) == set(tasks.values())
        assert packet['safe_errors']['allowed_redirect_task_ids'] == []
        assert set(packet['schema']['oneOf'][0]['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        assert 'PRIVATE_' not in json.dumps(packet)
        repair_producer = dict(slot='repair_stalled_review', ticket=rejection.ticket('fixture', packet), wire_hash='c' * 64)
        illegal = dict(action='replace_task', reason='Cannot borrow another source stage.', new_task=dict(role='observer',
            goal='A different task', completion_criteria='Cite sources', refs=['catalog'], depends_on=[],
            approach='A different approach', decision_use='A different next decision'),
            redirects=[dict(task_id=tasks['data'], refs=['catalog'])])
        with pytest.raises(ValueError):
            rejection.receive(db, 'v', 'stalled_review', original['binding'], binding=packet['binding'], raw=illegal,
                              producer=repair_producer, status='accepted')
        valid = dict(action='stop_affected', reason='仅停止原helper，父任务保留自主接回。', affected_task_ids=[helper])
        family = rejection.receive(db, 'v', 'stalled_review', original['binding'], binding=packet['binding'], raw=valid,
                                   producer=repair_producer, status='accepted')
        assert family['status'] == 'accepted' and family['result']['raw'] == valid
        assert review.require_repair_base(db, 'v', base, current=False) == base
        assert dispatch.status(db, 'v')['tasks'][tasks['data']]['state'] == 'waiting_input'
        assert dispatch.status(db, 'v')['tasks'][helper]['state'] == 'failed'  # Parsing alone cannot apply a stop.
