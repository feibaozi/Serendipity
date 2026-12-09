"""Rejected lead replies remain local while repair claims use only safe current inputs."""
from contextlib import closing
from copy import deepcopy
from importlib import import_module
import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.research_lab import specialist_rounds, team_dispatch_summary as summary
from app.research_lab.planning import seal


def base_request():
    evidence = dict(binding='evidence-binding', question='核对目录边界', materials=dict(catalog='Approved synthetic metadata'),
                    first_reply=dict(minimum_delivery='已核事实与未知'), items=[dict(task_id='data-task', role='data',
                    work_id='data-work', state='returned', proposal='目录字段已核', reply=dict(observed='目录字段已核',
                    refs=['catalog'], limits=[]))])
    return dict(evidence=evidence, instruction='Review current evidence and preserve limitations.',
                schema=summary.Summary.model_json_schema())


def answer(*, invalid=False, marker='PRIVATE_BAD_REPLY'):
    return dict(items=[dict(task_id='data-task', role='data', work_id=marker if invalid else 'data-work',
                           outcome='adopt', reason=marker if invalid else '已核可见证据', basis='Current work')],
                next_step='wait_material', reason=marker if invalid else '负责人保留未知，等待具体材料')


def partially_corrected_answer():
    raw = answer()
    raw['items'][0]['role'] = 'method'
    return raw


def module():
    return import_module('app.research_lab.team_rejection')


def producer(slot='summary', ticket='a' * 64):
    return dict(slot=slot, ticket=ticket, wire_hash='b' * 64)


def initialize(db):
    specialist_rounds.initialize(db)
    raw = answer(invalid=True)
    errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_EXCEPTION'))
    state = module().record(db, 'v', 'summary', 'evidence-binding', raw=raw, errors=errors, producer=producer())
    return state, raw, errors


def prepare(db):
    return module().prepare(db, 'v', 'summary', 'evidence-binding', base_request=base_request(), project='p')


def receive(db, claim, raw, status, errors=None, ticket=None):
    return module().receive(db, 'v', 'summary', 'evidence-binding', binding=claim['binding'], raw=raw,
                            producer=producer('repair_summary', ticket or module().ticket('p', claim)),
                            status=status, errors=errors)


def test_safe_errors_identify_current_task_work_without_echoing_bad_values_or_exception():
    raw = answer(invalid=True)
    errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_EXCEPTION'))
    assert dict(path=['items', 0, 'work_id'], rule='work_identity') in errors['issues']
    assert errors['allowed_task_work'] == [dict(task_id='data-task', role='data', work_id='data-work')]
    assert 'PRIVATE' not in json.dumps(errors)


def test_pydantic_error_input_and_arbitrary_field_names_are_not_released():
    raw = answer() | {'PRIVATE_FIELD': 'PRIVATE_VALUE'}
    with pytest.raises(ValidationError) as error:
        summary.Summary.model_validate(raw)
    errors = module().safe_errors(base_request()['evidence'], raw, error.value)
    assert 'PRIVATE' not in json.dumps(errors)
    assert dict(path=['unknown_field'], rule='schema_validation') in errors['issues']


def test_malformed_hold_uses_safe_contract_field_path_in_the_next_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        claim = prepare(db)
        raw = dict(hold=True, reason='负责人暂留核对', reopen_when=None)
        with pytest.raises(ValidationError) as failed:
            module().Hold.model_validate(raw)
        errors = module().safe_errors(base_request()['evidence'], raw, failed.value)
        expected = dict(path=['reopen_when'], rule='schema_validation')
        assert expected in errors['issues']
        state = receive(db, claim, raw, 'rejected', errors)
        assert state['status'] == 'rejected'
        next_claim = prepare(db)
        assert expected in next_claim['safe_errors']['issues']
        assert 'unknown_field' not in json.dumps(next_claim['safe_errors'])


@pytest.mark.parametrize('field', ['reason', 'reopen_when'])
def test_whitespace_only_hold_fields_produce_safe_localized_validation_errors(field):
    raw = dict(hold=True, reason='负责人暂留处理', reopen_when='出现新的可核证据')
    raw[field] = ' \t\r\n '
    original = deepcopy(raw)
    with pytest.raises(ValidationError) as failed:
        module().Hold.model_validate(raw)
    assert [error['loc'] for error in failed.value.errors(include_input=False)] == [(field,)]
    errors = module().safe_errors(base_request()['evidence'], raw, failed.value)
    assert dict(path=[field], rule='schema_validation') in errors['issues']
    assert raw == original


def test_original_rejection_and_outstanding_claim_are_idempotent_and_keep_raw_local(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        state, raw, errors = initialize(db)
        duplicate = module().record(db, 'v', 'summary', 'evidence-binding', raw=raw, errors=errors, producer=producer())
        assert state == duplicate
        claim = prepare(db)
        assert prepare(db) == claim
        replay = module().replay(db, 'v', 'summary', 'evidence-binding')
        assert replay['status'] == 'claimed' and len(replay['claims']) == 1
        assert replay['rejections'][0]['raw'] == raw
        assert replay['claim_ticket'] == module().ticket('p', claim)
        assert 'PRIVATE' not in json.dumps(claim)
        assert claim['evidence'] == base_request()['evidence']
        assert module().require_current_claim(db, 'v', 'summary', 'evidence-binding', claim,
                                               base_request=base_request()) == claim


def test_distinct_rejected_revision_can_continue_and_accept_without_a_round_limit(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        specialist_rounds.initialize(db)
        base = base_request()
        source, = base['evidence']['items']
        base['evidence']['items'] = [dict(source, task_id='task-' + str(index), work_id='work-' + str(index))
                                     for index in range(6)]
        raw = answer()
        choice, = raw['items']
        raw['items'] = [dict(choice, task_id=item['task_id'], work_id='UNBOUND_WORK') for item in base['evidence']['items']]
        errors = module().safe_errors(base['evidence'], raw, ValueError('Wrong current work bindings'))
        module().record(db, 'v', 'summary', 'evidence-binding', raw=raw, errors=errors, producer=producer())
        seen = []
        for index in range(6):
            claim = module().prepare(db, 'v', 'summary', 'evidence-binding', base_request=base, project='p')
            seen.append(module().ticket('p', claim))
            raw['items'][index]['work_id'] = base['evidence']['items'][index]['work_id']
            if index < 5:
                errors = module().safe_errors(base['evidence'], raw, ValueError('Remaining current work bindings'))
                assert len(errors['issues']) == 5 - index
                state = receive(db, claim, raw, 'rejected', errors)
                assert state['status'] == 'rejected'
            else:
                state = receive(db, claim, raw, 'accepted')
        assert state['status'] == 'accepted' and state['result']['raw'] == raw
        assert len(state['claims']) == 6 and len(set(seen)) == 6
        assert prepare(db) is None


def test_unchanged_rejected_revision_records_no_progress_without_a_new_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, raw, errors = initialize(db)
        claim = prepare(db)
        state = receive(db, claim, raw, 'rejected', errors)
        assert state['status'] == 'no_progress'
        assert prepare(db) is None
        assert len(state['claims']) == 1 and len(state['rejections']) == 2
        assert receive(db, claim, raw, 'rejected', errors) == state


@pytest.mark.parametrize('change', ['reason', 'basis', 'illegal_work_id', 'all_text_and_illegal_id'])
def test_explanatory_rewording_and_another_invalid_identifier_are_not_repair_progress(tmp_path, change):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, original, _ = initialize(db)
        claim = prepare(db)
        raw = deepcopy(original)
        if change in ('reason', 'all_text_and_illegal_id'):
            raw['reason'] = 'Different explanation without correcting any contract field'
            raw['items'][0]['reason'] = 'Another explanation of the same failed choice'
        if change in ('basis', 'all_text_and_illegal_id'):
            raw['items'][0]['basis'] = 'Reworded basis with the same task and failure'
        if change in ('illegal_work_id', 'all_text_and_illegal_id'):
            raw['items'][0]['work_id'] = 'ANOTHER_UNKNOWN_WORK_ID'
        errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_ERROR'))
        state = receive(db, claim, raw, 'rejected', errors)
        assert state['status'] == 'no_progress'
        assert prepare(db) is None and len(state['claims']) == 1


def test_reordering_the_same_task_choices_does_not_hide_the_same_failure(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        specialist_rounds.initialize(db)
        base = base_request()
        base['evidence']['items'].append(dict(base['evidence']['items'][0], task_id='other-task', work_id='other-work'))
        raw = answer(invalid=True)
        raw['items'].append(dict(answer()['items'][0], task_id='other-task', work_id='other-work'))
        errors = module().safe_errors(base['evidence'], raw, ValueError('Wrong work binding'))
        module().record(db, 'v', 'summary', 'evidence-binding', raw=raw, errors=errors, producer=producer())
        claim = module().prepare(db, 'v', 'summary', 'evidence-binding', base_request=base, project='p')
        raw['items'].reverse()
        errors = module().safe_errors(base['evidence'], raw, ValueError('Same wrong work binding'))
        assert receive(db, claim, raw, 'rejected', errors)['status'] == 'no_progress'


@pytest.mark.parametrize('field', ['next_step', 'limit_index', 'reuse_result_ref'])
def test_objective_structural_alternatives_are_preserved_without_judging_their_research_value(tmp_path, field):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        specialist_rounds.initialize(db)
        base = base_request()
        raw = answer(invalid=True)
        if field != 'next_step':
            base['evidence']['items'][0]['reply']['limits'] = [dict(kind='missing', text=text, refs=['catalog'], recheck=None)
                                                              for text in ('第一项待核范围', '第二项待核范围')]
            read_refs = [seal(dict(window=label)) for label in ('first', 'second')]
            base['evidence']['method_reuse_windows'] = {ref: dict(op='fixed_scope', label=label)
                                                       for ref, label in zip(read_refs, ('first', 'second'))}
            raw['next_step'] = 'check_internal'
            raw['internal_check'] = dict(source_task_id='data-task', source_work_id='data-work', data_task_id='data-task',
                data_work_id='data-work', operation='lookup_industry_index', limit_index=0, reuse_result_ref=read_refs[0])
        errors = module().safe_errors(base['evidence'], raw, ValueError('Current work reference mismatch'))
        module().record(db, 'v', 'summary', 'evidence-binding', raw=raw, errors=errors, producer=producer())
        claim = module().prepare(db, 'v', 'summary', 'evidence-binding', base_request=base, project='p')
        if field == 'next_step':
            raw['next_step'] = 'stop_round'
        elif field == 'limit_index':
            raw['internal_check']['limit_index'] = 1
        else:
            raw['internal_check']['reuse_result_ref'] = read_refs[1]
        errors = module().safe_errors(base['evidence'], raw, ValueError('Current work reference still mismatched'))
        state = receive(db, claim, raw, 'rejected', errors)
        assert state['status'] == 'rejected'
        assert module().prepare(db, 'v', 'summary', 'evidence-binding', base_request=base, project='p') is not None


def test_exit_alternatives_text_is_a_method_cross_reference_rather_than_free_explanation():
    packet = base_request()['evidence']
    method = dict(task_id='method-task', role='method', work_id='method-work', state='returned',
                  reply=dict(disposition='stop', reason='受控范围内替代办法不足以补齐必需证据'))
    packet['items'].append(method)
    before = answer(invalid=True)
    before['items'].append(dict(task_id='method-task', role='method', work_id='method-work', outcome='adopt',
                                reason='采纳方法的停止建议', basis='当前方法回件'))
    before.update(next_step='stop_round', exit_request=dict(data_task_id='data-task', data_work_id='data-work',
        method_task_id='method-task', method_work_id='method-work', limit_index=0,
        alternatives_insufficient='尚未与方法原句对齐的说明'))
    after = deepcopy(before)
    after['exit_request']['alternatives_insufficient'] = method['reply']['reason']
    errors = module().safe_errors(packet, before, ValueError('Current work reference remains wrong'))
    assert after['exit_request']['alternatives_insufficient'] == packet['items'][1]['reply']['reason']
    assert module()._signature(before, errors) != module()._signature(after, errors)


def test_duplicate_rejected_result_does_not_turn_a_valid_distinct_attempt_into_no_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        claim = prepare(db)
        raw = partially_corrected_answer()
        errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_ERROR'))
        state = receive(db, claim, raw, 'rejected', errors)
        assert state['status'] == 'rejected'
        assert receive(db, claim, raw, 'rejected', errors) == state
        next_claim = prepare(db)
        assert next_claim['parent_claim_binding'] == claim['binding']
        assert next_claim['binding'] != claim['binding']


def test_late_duplicate_of_old_claim_preserves_the_current_outstanding_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        old = prepare(db)
        raw = partially_corrected_answer()
        errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_ERROR'))
        receive(db, old, raw, 'rejected', errors)
        current = prepare(db)
        state = module().replay(db, 'v', 'summary', 'evidence-binding')
        assert receive(db, old, raw, 'rejected', errors) == state
        assert state['claim'] == current and state['status'] == 'claimed'


def test_late_old_claim_duplicates_preserve_accepted_state_but_new_conflicting_results_are_rejected(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        old = prepare(db)
        raw = partially_corrected_answer()
        errors = module().safe_errors(base_request()['evidence'], raw, ValueError('PRIVATE_ERROR'))
        receive(db, old, raw, 'rejected', errors)
        current = prepare(db)
        state = receive(db, current, answer(), 'accepted')
        assert receive(db, old, raw, 'rejected', errors) == state
        for modified_raw, modified_status, modified_errors, modified_producer in (
            (answer(invalid=True, marker='CONFLICT_LOCAL_REPLY'), 'rejected', errors, producer('repair_summary', module().ticket('p', old))),
            (raw, 'accepted', None, producer('repair_summary', module().ticket('p', old))),
            (raw, 'rejected', dict(errors, issues=[dict(path=[], rule='contract_rule')]), producer('repair_summary', module().ticket('p', old))),
            (raw, 'rejected', errors, dict(producer('repair_summary', module().ticket('p', old)), wire_hash='c' * 64))):
            with pytest.raises(ValueError, match='conflicting'):
                module().receive(db, 'v', 'summary', 'evidence-binding', binding=old['binding'], raw=modified_raw,
                    producer=modified_producer, status=modified_status, errors=modified_errors)
        assert module().replay(db, 'v', 'summary', 'evidence-binding') == state


def test_hold_is_a_lead_business_state_and_preserves_reopening_conditions(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        claim = prepare(db)
        raw = dict(hold=True, reason='当前证据仍需负责人补充核对', reopen_when='有新的可核证据或不同办法')
        state = receive(db, claim, raw, 'hold')
        assert state['status'] == 'hold' and state['result']['raw'] == raw
        assert not state['authorized_to_execute'] and prepare(db) is None


def test_wrong_producer_and_changed_base_do_not_consume_or_replace_original_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        initialize(db)
        claim = prepare(db)
        with pytest.raises(ValueError, match='producer'):
            receive(db, claim, answer(), 'accepted', ticket='c' * 64)
        altered = deepcopy(base_request())
        altered['evidence']['question'] = 'Different question'
        with pytest.raises(ValueError, match='base'):
            module().require_current_claim(db, 'v', 'summary', 'evidence-binding', claim, base_request=altered)
        assert module().replay(db, 'v', 'summary', 'evidence-binding')['status'] == 'claimed'
        assert prepare(db) == claim


def test_unimplemented_rejection_stage_is_not_opened(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        specialist_rounds.initialize(db)
        with pytest.raises(ValueError, match='stage'):
            module().record(db, 'v', 'task', 'binding', raw=answer(), errors={}, producer=producer())
