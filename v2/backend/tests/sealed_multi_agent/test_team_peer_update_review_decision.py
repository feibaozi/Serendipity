"""A work-specific unseen peer update is reviewed without rewriting old submissions."""
from contextlib import closing
from copy import deepcopy
import importlib
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from test_team_dispatch import sample_reply


def module():
    return importlib.import_module('app.research_lab.team_peer_update_review')


def late_update(db):
    first = compile_jobs('银行与科技资料口径及覆盖限制。', dict(initial_answer='先核资料，独立留存。',
        minimum_delivery='有据口径与未决限制。', assignments=[dict(task_ref=role, role=role, goal='核资料边界。',
            completion_criteria='保留出处和缺口。', refs=['catalog'], depends_on=[]) for role in ('data', 'custodian')]),
        review_version='v', allowed_refs={'catalog': 'Approved synthetic catalogue.'})
    dispatch.start(db, 'v', question='银行与科技资料口径及覆盖限制。', materials={'catalog': 'Approved synthetic catalogue.'}, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    parent = dispatch.dispatch(db, 'v', tasks['data'])
    request = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录是否支持覆盖？',
        decision_use='决定应保留哪些覆盖限制。', refs=['catalog'], continuation=None))
    helper = dispatch.dispatch(db, 'v', request['task_id'])
    bad = dict(status='supported', finding='PRIVATE_REJECTED_PEER_TEXT', refs=['PRIVATE_BAD_REF'])
    dispatch.collect(db, 'v', request['task_id'], binding=helper['binding'], error='Known peer contract rejection', rejected_reply=bad)
    base = assistance.base(db, 'v', request['task_id'], project='fixture')
    rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad,
        errors=rejection.safe_assistance_errors(base, bad, ValueError('unsafe')), producer=base['origin_producer'], origin=base)
    repair = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
    parent = dispatch.dispatch(db, 'v', tasks['data'])
    dispatch.collect(db, 'v', tasks['data'], binding=parent['binding'], reply=sample_reply('data'))
    before = dispatch.status(db, 'v')
    old_work_id = before['tasks'][tasks['data']]['work_id']
    assistance.receive(db, 'v', request['task_id'], packet=repair,
        raw=dict(status='supported', finding='目录只说明口径，覆盖仍须可核依据。', refs=['catalog']),
        producer=dict(slot='repair_observer', ticket=rejection.ticket('fixture', repair), wire_hash='a' * 64))
    late = peer.view(db, 'v', request['request_id'])['answer']
    source = dict(task_id=tasks['data'], old_work_id=old_work_id, request_binding=parent['binding'],
                  updates=[dict(request_id=request['request_id'], message_id=late['message_id'])])
    return tasks, request, source


def test_actual_unseen_messages_form_one_work_bound_source_without_mutating_old_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source = late_update(db)
        assert module().pending_sources(db, 'v') == [source]
        before = deepcopy(module().work_record(db, 'v', source['task_id'], source['old_work_id'])['work'])
        packet = module().prepare(db, 'v', source, 'fixture')
        assert packet['phase'] == 'initial' and packet['new_work_id'] is None and packet['revision_binding'] is None
        assert packet['source'] == source and packet['old_work']['work_id'] == source['old_work_id']
        assert module().prepare(db, 'v', source, 'fixture') == packet
        assert module().work_record(db, 'v', source['task_id'], source['old_work_id'])['work'] == before


def test_initial_packet_exposes_safe_current_work_and_new_message_with_three_real_actions(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, source = late_update(db)
        packet = module().prepare(db, 'v', source, 'fixture')
        assert set(packet['schema']['discriminator']['mapping']) == {'maintain', 'request_revision', 'hold'}
        assert packet['new_work'] is None and len(packet['selected_updates']) == 1
        update = packet['selected_updates'][0]
        assert update['request_id'] == request['request_id'] and update['message_id'] == source['updates'][0]['message_id']
        assert update['message']['reply']['finding'] == '目录只说明口径，覆盖仍须可核依据。'
        assert update['source_scope']['materials']['catalog'] == 'Approved synthetic catalogue.'
        assert 'PRIVATE_' not in json.dumps(packet) and 'rejected_reply' not in packet


def producer(packet):
    return dict(slot='review_peer_update', ticket=module().ticket(packet), wire_hash='b' * 64)


def test_request_actual_revision_then_independent_targeted_acceptance_keeps_old_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, request, source = late_update(db)
        review = module()
        packet = review.prepare(db, 'v', source, 'fixture')
        original = deepcopy(review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'])
        independent = dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id']
        decision = dict(action='request_revision', reason='真实回信晚于原提交，需本人核对原覆盖限制。',
            focus='对照新回信和旧工作，判断可维持部分以及仍需保留的限制。',
            decision_use='决定旧范围是否仍可交付，或应如何收窄。', refs=sorted(packet['materials']))
        initial = review.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer(packet))
        assert initial['status'] == 'accepted' and initial['application']['kind'] == 'peer_revision_requested'
        assert review.pending_sources(db, 'v') == []
        state = dispatch.status(db, 'v')
        assert state['tasks'][tasks['data']]['peer_revision']['binding'] == initial['application']['binding']
        new_request = dispatch.dispatch(db, 'v', tasks['data'])
        raw = sample_reply('data')
        raw['limits'][0].update(refs=['peer:' + request['request_id']], text='已结合新回信复核，覆盖仍待可核依据。')
        dispatch.collect(db, 'v', tasks['data'], binding=new_request['binding'], reply=raw)
        new_work_id = dispatch.status(db, 'v')['tasks'][tasks['data']]['work_id']
        assert new_work_id != source['old_work_id'] and review.pending_sources(db, 'v') == [source]
        targeted = review.prepare(db, 'v', source, 'fixture', phase='targeted', new_work_id=new_work_id)
        assert targeted['revision_binding'] == initial['application']['binding']
        assert review.ticket(targeted) != review.ticket(packet)
        assert set(targeted['schema']['discriminator']['mapping']) == {'accept_revision', 'request_revision', 'hold'}
        assert review.require_claim(db, 'v', packet, current=False) == packet
        accepted = review.receive(db, 'v', source, binding=targeted['binding'],
            raw=dict(action='accept_revision', reason='原角色实际重审已保留覆盖限制，可据此继续汇总。'), producer=producer(targeted))
        assert accepted['status'] == 'accepted' and accepted['application']['kind'] == 'peer_revision_accepted'
        assert review.pending_sources(db, 'v') == []
        assert review.require_result(db, 'v', source, packet['binding'])['decision'] == decision
        assert review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'] == original
        assert dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id'] == independent
        from app.research_lab import team_dispatch_summary as summary
        evidence = summary.preview(db, 'v')
        assert next(item for item in evidence['items'] if item['task_id'] == tasks['data'])['work_id'] == new_work_id


@pytest.mark.parametrize('action_name', ['maintain', 'hold'])
def test_maintain_acknowledges_only_real_updates_while_hold_preserves_the_gap(tmp_path, action_name):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, source = late_update(db)
        review = module()
        packet = review.prepare(db, 'v', source, 'fixture')
        before = deepcopy(review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'])
        raw = dict(action=action_name, reason='负责人核对具体新回信与原限制。')
        if action_name == 'hold':
            raw['reopen_when'] = '出现能区分原交付是否仍成立的可核依据。'
        result = review.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet))
        assert result['status'] == ('hold' if action_name == 'hold' else 'accepted')
        assert review.work_record(db, 'v', tasks['data'], source['old_work_id'])['work'] == before
        if action_name == 'maintain':
            assert result['application']['kind'] == 'peer_updates_maintained'
            assert dispatch.pending_peer_updates(db, 'v') == []
        else:
            assert result['application'] is None and dispatch.pending_peer_updates(db, 'v') == [source]
            assert review.pending_sources(db, 'v') == []  # Hold is not an automatic new-ticket loop.
            assert review.prepare(db, 'v', source, 'fixture') == packet
        assert review.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet)) == result


def test_targeted_owner_can_request_another_actual_revision_with_a_distinct_paid_identity(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, request, source = late_update(db)
        review = module()
        packet = review.prepare(db, 'v', source, 'fixture')
        packets, works = [packet], []
        for step in range(2):
            decision = dict(action='request_revision', reason='还需原角色核对该阶段明确边界。',
                focus='先核新回信中的出处。' if step == 0 else '再核原限制是否准确区分目录与覆盖。',
                decision_use='明确这一步怎样改变可交付范围。', refs=sorted(packet['materials']))
            requested = review.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer(packet))
            assert requested['application']['kind'] == 'peer_revision_requested'
            sent = dispatch.dispatch(db, 'v', tasks['data'])
            raw = sample_reply('data')
            raw['limits'][0].update(refs=['peer:' + request['request_id']], text='已核回信出处。' if step == 0 else '已再核目录与实际覆盖的边界，仍保留限制。')
            dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], reply=raw)
            new_work_id = dispatch.status(db, 'v')['tasks'][tasks['data']]['work_id']
            works.append(new_work_id)
            packet = review.prepare(db, 'v', source, 'fixture', phase='targeted', new_work_id=new_work_id)
            assert packet['revision_binding'] == requested['application']['binding']
            packets.append(packet)
        assert len({review.ticket(packet) for packet in packets}) == 3 and len(set(works)) == 2
        accepted = review.receive(db, 'v', source, binding=packet['binding'],
            raw=dict(action='accept_revision', reason='确切新工作已经逐项回应两次局部要求。'), producer=producer(packet))
        assert accepted['application']['kind'] == 'peer_revision_accepted'
        assert review.require_result(db, 'v', source, packets[0]['binding'])['decision']['focus'] == '先核新回信中的出处。'
        assert review.require_claim(db, 'v', packets[0], current=False) == packets[0]


def test_later_same_request_message_does_not_expand_a_claim_or_get_cleared_by_its_ack(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        from test_team_assistance_stalled_decision import terminal
        from test_team_assistance_reassignment_decision import replacement
        from app.research_lab import team_stalled_review as stalled
        tasks, old_helper, request, terminal_source, parent_sent, _ = terminal(db, parent_mode='inflight')
        dispatch.collect(db, 'v', tasks['data'], binding=parent_sent['binding'], reply=sample_reply('data'))
        owner = stalled.prepare(db, 'v', terminal_source, 'fixture')
        stalled.receive(db, 'v', terminal_source, binding=owner['binding'], raw=replacement(),
            producer=dict(slot='review_stalled', ticket=stalled.ticket(owner), wire_hash='c' * 64))
        review = module()
        source, = review.pending_sources(db, 'v')
        packet = review.prepare(db, 'v', source, 'fixture')
        assert packet['selected_updates'][0]['message']['op'] == 'peer_reassignment'
        new_helper = dispatch.status(db, 'v')['tasks'][old_helper]['replaced_by']
        sent = dispatch.dispatch(db, 'v', new_helper)
        dispatch.collect(db, 'v', new_helper, binding=sent['binding'],
            reply=dict(status='supported', finding='实际新回信仍保留覆盖未知。', refs=['catalog']))
        newer = peer.view(db, 'v', request['request_id'])['answer']['message_id']
        assert review.pending_sources(db, 'v') == [source]
        assert review.require_claim(db, 'v', packet, current=True) == packet
        expanded = dict(source, updates=[*source['updates'], dict(request_id=request['request_id'], message_id=newer)])
        with pytest.raises(ValueError):
            review.prepare(db, 'v', expanded, 'fixture')
        maintained = review.receive(db, 'v', source, binding=packet['binding'],
            raw=dict(action='maintain', reason='仅就本批改派消息维持原限制，新的真实答复另审。'), producer=producer(packet))
        assert maintained['status'] == 'accepted'
        following, = review.pending_sources(db, 'v')
        assert following['old_work_id'] == source['old_work_id']
        assert following['updates'] == [dict(request_id=request['request_id'], message_id=newer)]
        assert dispatch.pending_peer_updates(db, 'v') == [following]


def test_rejected_owner_raw_stays_local_and_does_not_apply_or_blindly_reclaim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source = late_update(db)
        review = module()
        packet = review.prepare(db, 'v', source, 'fixture')
        before = dispatch.status(db, 'v')['head']
        bad = dict(action='request_revision', reason='PRIVATE_BAD_OWNER_REASON', focus='PRIVATE_BAD_FOCUS',
                   decision_use='PRIVATE_BAD_USE', refs=['PRIVATE_UNAPPROVED_REF'])
        result = review.receive(db, 'v', source, binding=packet['binding'], raw=bad, producer=producer(packet))
        assert result['status'] == 'rejected' and result['raw'] == bad and result['application'] is None
        assert 'PRIVATE_' not in json.dumps(result['safe_errors'])
        assert result['safe_errors']['issues'][0]['rule'] == 'revision_material_scope'
        assert dispatch.status(db, 'v')['head'] == before and review.pending_sources(db, 'v') == []
        assert review.prepare(db, 'v', source, 'fixture') == packet


def test_already_published_helper_answer_returns_a_specific_safe_revision_conflict(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        first = compile_jobs('核资料口径。', dict(initial_answer='需要同事核对。', minimum_delivery='出处与限制。', assignments=[
            dict(task_ref='scope', role='data', goal='核目录口径。', completion_criteria='保留出处。', refs=['catalog'], depends_on=[])]),
            review_version='v', allowed_refs={'catalog': 'Approved synthetic catalogue.'})
        dispatch.start(db, 'v', question='核资料口径。', materials={'catalog': 'Approved synthetic catalogue.'}, first_reply=first)
        parent = dispatch.dispatch(db, 'v', first['assignments'][0]['task_id'])
        outer = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录能否证明覆盖？',
            decision_use='保留覆盖限制。', refs=['catalog'], continuation=None))
        observer = dispatch.dispatch(db, 'v', outer['task_id'])
        nested = peer.submit_task(db, 'v', observer['binding'], dict(role='challenge', question='能否独立核对这条目录限制？',
            decision_use='核对将给父任务的依据。', refs=['catalog'], continuation=None))
        helper = dispatch.dispatch(db, 'v', nested['task_id'])
        bad = dict(status='supported', finding='PRIVATE_BAD_HELPER_TEXT', refs=['PRIVATE_BAD_REF'])
        dispatch.collect(db, 'v', nested['task_id'], binding=helper['binding'], error='Known rejection', rejected_reply=bad)
        base = assistance.base(db, 'v', nested['task_id'], project='fixture')
        rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad,
            errors=rejection.safe_assistance_errors(base, bad, ValueError('unsafe')), producer=base['origin_producer'], origin=base)
        repair = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
        observer = dispatch.dispatch(db, 'v', outer['task_id'])
        old_reply = dict(status='unknown', finding='当前尚无独立覆盖依据。', refs=['catalog'])
        dispatch.collect(db, 'v', outer['task_id'], binding=observer['binding'], reply=old_reply)
        old_answer = deepcopy(peer.view(db, 'v', outer['request_id'])['answer'])
        assistance.receive(db, 'v', nested['task_id'], packet=repair,
            raw=dict(status='supported', finding='目录只说明口径，实际覆盖仍未知。', refs=['catalog']),
            producer=dict(slot='repair_challenge', ticket=rejection.ticket('fixture', repair), wire_hash='a' * 64))
        review = module()
        source, = review.pending_sources(db, 'v')
        assert source['task_id'] == outer['task_id']
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = dict(action='request_revision', reason='新回信需原helper审阅。', focus='复核覆盖限制。',
                   decision_use='决定是否改变已发布答复。', refs=sorted(packet['materials']))
        result = review.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet))
        assert result['status'] == 'rejected' and result['raw'] == raw and result['application'] is None
        issue, = result['safe_errors']['issues']
        assert issue['rule'] == 'published_peer_answer_revision_unsupported' and '原答复与原件保留' in issue['message']
        assert peer.view(db, 'v', outer['request_id'])['answer'] == old_answer


def test_technical_failure_after_actual_revision_request_rolls_back_result_and_dispatch(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, source = late_update(db)
        review = module()
        packet = review.prepare(db, 'v', source, 'fixture')
        before, old_state = review.replay(db, 'v', source), dispatch.status(db, 'v')
        actual = dispatch.request_peer_revision

        def apply_then_crash(*args):
            actual(*args)
            raise RuntimeError('Engineering crash before application publication')

        monkeypatch.setattr(dispatch, 'request_peer_revision', apply_then_crash)
        with pytest.raises(RuntimeError):
            review.receive(db, 'v', source, binding=packet['binding'],
                raw=dict(action='request_revision', reason='需核晚到依据。', focus='核限制是否仍成立。',
                         decision_use='决定能否交付。', refs=sorted(packet['materials'])), producer=producer(packet))
        assert review.replay(db, 'v', source) == before and dispatch.status(db, 'v') == old_state
