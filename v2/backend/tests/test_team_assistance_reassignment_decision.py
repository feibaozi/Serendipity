"""Explicit helper reassignment keeps the same peer request and a provable shared input."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_assistance_repair as assistance, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_stalled_review as review
from test_team_assistance_stalled_decision import terminal
from test_team_dispatch import sample_reply


def replacement():
    return dict(action='replace_task', reason='原helper未纠正引用合同，改派独立复核职责核对具体边界。',
        new_task=dict(role='challenge', goal='核对原求助中的覆盖声明是否有出处。',
            completion_criteria='按协助合同给有出处的意见及未知，不生成观测。', refs=['catalog'], depends_on=[],
            approach='独立检查声明与材料之间是否存在可定位的证据差距。',
            decision_use='有足够依据就交回父任务，无依据就明确限制与再审条件。'), redirects=[])


def wider_owner_terminal(db):
    materials = dict(catalog='Approved shared synthetic catalogue.', restricted='Approved lead-only synthetic metadata.')
    first = compile_jobs('核资料口径与覆盖限制。', dict(initial_answer='分别核资料与独立留存。', minimum_delivery='出处和未决项。',
        assignments=[dict(task_ref=role, role=role, goal='核已审材料。', completion_criteria='给出处和限制。',
            refs=['catalog'] if role == 'data' else ['restricted'], depends_on=[]) for role in ('data', 'custodian')]),
        review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question='核资料口径与覆盖限制。', materials=materials, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian', 'restricted'))
    parent = dispatch.dispatch(db, 'v', tasks['data'])
    request = peer.submit_task(db, 'v', parent['binding'], dict(role='observer', question='目录能否证明覆盖？',
        decision_use='决定哪些覆盖限制要保留。', refs=['catalog'], continuation=None))
    sent = dispatch.dispatch(db, 'v', request['task_id'])
    bad = dict(status='supported', finding='PRIVATE_BAD_HELPER_TEXT', refs=['PRIVATE_BAD_REF'])
    dispatch.collect(db, 'v', request['task_id'], binding=sent['binding'], error='Known rejection', rejected_reply=bad)
    base = assistance.base(db, 'v', request['task_id'], project='fixture')
    errors = rejection.safe_assistance_errors(base, bad, ValueError('unsafe'))
    rejection.record(db, 'v', 'assistance', base['origin_ticket'], raw=bad, errors=errors, producer=base['origin_producer'], origin=base)
    repair = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
    assistance.receive(db, 'v', request['task_id'], packet=repair, raw=bad,
        producer=dict(slot='repair_observer', ticket=rejection.ticket('fixture', repair), wire_hash='a' * 64))
    family = rejection.replay(db, 'v', 'assistance', base['origin_ticket'])
    source = dict(stage='assistance', request_binding=base['origin_ticket'], terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
    return tasks, request, source


def test_helper_replacement_is_advertised_and_parsed_without_primary_redirect_authority(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, helper, _, source, _, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = replacement()
        assert review.require_decision(packet, raw) == raw
        assert set(packet['schema']['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        options = review.decision_options(packet)
        assert 'challenge' in options['allowed_roles'] and options['allowed_redirect_task_ids'] == []
        wrong = deepcopy(raw)
        wrong['redirects'] = [dict(task_id=helper, refs=['catalog'])]
        with pytest.raises(ValueError):
            review.require_decision(packet, wrong)


def test_helper_replacement_scope_is_frozen_against_the_actual_request_and_parent_input(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, request, source, _, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert packet['peer_share_scope']['materials']['catalog'] == 'Approved synthetic catalogue.'
        assert set(packet['peer_share_scope']['materials']) == set(packet['peer_share_scope']['source_versions'])
        assert packet['peer_context']['request_id'] == request['request_id']
        assert review.decision_options(packet)['allowed_refs'] == sorted(packet['peer_share_scope']['materials'])


def test_complete_wider_owner_text_cannot_be_laundered_by_narrow_new_helper_refs(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, request, source = wider_owner_terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        assert 'restricted' in packet['materials'] and 'restricted' not in packet['peer_share_scope']['materials']
        assert 'restricted' not in review.decision_options(packet)['allowed_refs']
        raw = replacement()  # Its refs are lawful but cannot carry the wider author's complete input.
        before = dispatch.status(db, 'v')
        with pytest.raises(ValueError, match='complete owner input'):
            review.require_decision(packet, raw)
        received = review.receive(db, 'v', source, binding=packet['binding'], raw=raw,
            producer=dict(slot='review_stalled', ticket=review.ticket(packet), wire_hash='b' * 64))
        assert received['status'] == 'rejected' and received['raw'] == raw and received['application'] is None
        assert dict(path=['new_task', 'refs'], rule='material_scope') in received['safe_errors']['issues']
        assert dispatch.status(db, 'v') == before
        assert peer.view(db, 'v', request['request_id'])['active_task_id'] == request['task_id']
        assert packet['materials'].keys() - packet['peer_share_scope']['materials'].keys() == {'restricted'}


def test_owner_repair_retains_the_lower_assistance_source_and_typed_reassignment(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, _, _ = terminal(db)
        original = review.prepare(db, 'v', source, 'fixture')
        bad = replacement()
        bad['new_task']['refs'] = ['PRIVATE_UNAPPROVED_REF']
        old_producer = dict(slot='review_stalled', ticket=review.ticket(original), wire_hash='b' * 64)
        assert review.receive(db, 'v', source, binding=original['binding'], raw=bad, producer=old_producer)['status'] == 'rejected'
        base = review.repair_base(db, 'v', source)
        rejection.record(db, 'v', 'stalled_review', original['binding'], raw=bad,
            errors=rejection.safe_stalled_review_errors(base, bad, ValueError('unsafe')), producer=old_producer)
        packet = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
        assert packet['evidence']['source'] == source and packet['evidence']['peer_share_scope'] == original['peer_share_scope']
        assert set(packet['schema']['oneOf'][0]['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        assert 'PRIVATE_' not in json.dumps(packet)
        family = rejection.receive(db, 'v', 'stalled_review', original['binding'], binding=packet['binding'], raw=replacement(),
            producer=dict(slot='repair_stalled_review', ticket=rejection.ticket('fixture', packet), wire_hash='c' * 64), status='accepted')
        assert family['status'] == 'accepted' and family['result']['raw'] == replacement()
        assert review.require_repair_base(db, 'v', base, current=False) == base
        assert review.replay(db, 'v', source)['status'] == 'rejected'  # Parsing alone does not apply a new assignee.


def test_no_progress_ignores_prose_but_preserves_real_role_scope_and_prerequisite_choices(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, _, source, _, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = replacement()
        raw['new_task']['refs'] = ['PRIVATE_BAD_REF']
        errors = rejection.safe_stalled_review_errors(packet, raw, ValueError('unsafe'))
        signature = rejection._signature(raw, errors, stage='stalled_review')
        same = deepcopy(raw)
        same['reason'] = 'Only new wording'
        same['new_task'].update(goal='Another goal wording', approach='Another approach wording', decision_use='Another use wording', refs=['ANOTHER_PRIVATE_BAD_REF'])
        assert rejection._signature(same, rejection.safe_stalled_review_errors(packet, same, ValueError('unsafe')), stage='stalled_review') == signature
        different = deepcopy(raw)
        different['new_task']['role'] = 'observer'
        assert rejection._signature(different, rejection.safe_stalled_review_errors(packet, different, ValueError('unsafe')), stage='stalled_review') != signature
        lawful = replacement()
        lawful['new_task']['depends_on'] = [tasks['custodian']]
        assert review.require_decision(packet, lawful) == lawful


def test_forged_shared_scope_cannot_expand_the_saved_request_or_known_proof(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, _, _, source, _, family = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        altered = deepcopy(packet)
        altered['peer_share_scope']['materials']['forged'] = 'Unapproved material'
        altered['peer_share_scope']['source_versions']['forged'] = 'f' * 64
        with pytest.raises(ValueError):
            review._require_frozen_facts(db, 'v', altered, family)


def test_actual_reassignment_registers_new_assignee_and_real_peer_answer_without_rewriting_old_helper(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, old_helper, request, source, _, old_family = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        independent_work = dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id']
        raw = replacement()
        result = review.receive(db, 'v', source, binding=packet['binding'], raw=raw,
            producer=dict(slot='review_stalled', ticket=review.ticket(packet), wire_hash='b' * 64))
        assert result['status'] == 'accepted' and result['application']['kind'] == 'assistance_replaced'
        state = dispatch.status(db, 'v')
        new_id = state['tasks'][old_helper]['replaced_by']
        new_helper = state['tasks'][new_id]
        assert new_helper['role'] == 'challenge' and new_helper['kind'] == 'assistance'
        assert new_helper['request_id'] == request['request_id'] and new_helper['parent_task_id'] == tasks['data']
        assert new_helper['predecessor_task_id'] == old_helper
        original_assignee = peer.require_assignee(db, 'v', request['request_id'], old_helper, current=False)
        assert original_assignee['origin_kind'] == 'request'
        with pytest.raises(ValueError):
            peer.require_assignee(db, 'v', request['request_id'], old_helper, current=True)
        active = peer.require_assignee(db, 'v', request['request_id'], new_id, current=True)
        assert active['origin_kind'] == 'owner_reassignment' and active['application_binding'] == result['application']['binding']
        sent = dispatch.dispatch(db, 'v', new_id)
        visible = json.dumps(sent, ensure_ascii=False)
        assert raw['new_task']['approach'] in visible and raw['new_task']['decision_use'] in visible
        reply = dict(status='unknown', finding='目录仅支持口径说明，实际覆盖仍待可核依据。', refs=['catalog'])
        dispatch.collect(db, 'v', new_id, binding=sent['binding'], reply=reply)
        answered = peer.view(db, 'v', request['request_id'])
        assert answered['task_id'] == old_helper and answered['active_task_id'] == new_id
        assert [message['op'] for message in answered['messages']] == ['failure', 'reassignment', 'answer']
        assert answered['answer']['task_id'] == new_id and answered['answer']['reply'] == reply
        assert dispatch.wake_ready(db, 'v')
        parent = dispatch.dispatch(db, 'v', tasks['data'])
        data_reply = sample_reply('data')
        data_reply['limits'][0].update(refs=['peer:' + request['request_id']], text=reply['finding'])
        dispatch.collect(db, 'v', tasks['data'], binding=parent['binding'], reply=data_reply)
        assert review.require_claim(db, 'v', packet, current=False) == packet
        assert dispatch.require_assistance_successor(db, 'v', new_id)['binding'] == result['application']['binding']
        assert rejection.replay(db, 'v', 'assistance', source['request_binding']) == old_family
        assert dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id'] == independent_work
