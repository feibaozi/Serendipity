"""The lead supplies a complete replacement; the platform supplies its identity."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_stalled_review as review
from app.research_lab import team_primary_repair as primary
from test_team_dispatch import sample_reply
from test_team_stalled_review import terminal, producer, decision
from test_team_stalled_review_repair import rejected, claim, repair_producer


def replacement(tasks):
    return dict(action='replace_task', reason='原任务未能形成可核交付，换办法核对同一最低交付。',
        new_task=dict(role='data', goal='把目录限制与可支持结论分开核对。', completion_criteria='给确切出处及仍待核实的边界。',
                      refs=['catalog'], depends_on=[tasks['custodian']], approach='按可核字段逐项列出证据与反例。',
                      decision_use='能支持则供方法角色设计，不能支持则保留限制。'),
        redirects=[dict(task_id=tasks['method'], refs=['catalog'])])


def wider_terminal(db):
    """The approved question scope is wider than the original data assignment."""
    materials = dict(catalog='Approved synthetic metadata.', supplement='Another approved synthetic summary.')
    question = '银行与科技盘中联动：核口径与资料限制。'
    first = compile_jobs(question, dict(initial_answer='先核目录限制。', minimum_delivery='可核依据与仍缺证据。',
        assignments=[dict(task_ref=role, role=role, goal='核当前已分派范围。', completion_criteria='交出处和限制。',
                          refs=['catalog'], depends_on=['data'] if role == 'method' else [])
                     for role in ('data', 'method', 'custodian')]), review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    sent = dispatch.dispatch(db, 'v', tasks['data'])
    bad = sample_reply('data')
    bad['limits'][0]['refs'] = ['PRIVATE_BAD_REF']
    dispatch.collect(db, 'v', tasks['data'], binding=sent['binding'], error='Known contract error', rejected_reply=bad)
    base = primary.base(db, 'v', tasks['data'], project='fixture')
    errors = rejection.safe_primary_errors(base, bad, ValueError('unsafe'))
    rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=bad, errors=errors,
                     producer=base['origin_producer'], origin=base)
    packet = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='fixture')
    family = rejection.receive(db, 'v', 'primary', base['origin_ticket'], binding=packet['binding'], raw=bad,
        producer=dict(slot='repair_data', ticket=rejection.ticket('fixture', packet), wire_hash='a' * 64),
        status='rejected', errors=errors)
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    source = dict(stage='primary', request_binding=base['origin_ticket'], terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
    return tasks, source


def test_replacement_is_a_flat_typed_branch_without_any_caller_chosen_new_identity(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        raw = replacement(tasks)
        parsed = review.Decision.model_validate(raw).model_dump()
        assert parsed == raw and 'root' not in parsed and 'task_id' not in parsed['new_task']
        mixed = dict(raw, affected_task_ids=[tasks['data']])
        with pytest.raises(ValidationError):
            review.Decision.model_validate(mixed)
        extra_id = deepcopy(raw)
        extra_id['new_task']['task_id'] = 'f' * 64
        with pytest.raises(ValidationError):
            review.Decision.model_validate(extra_id)


def test_one_schema_helper_advertises_both_decisions_using_the_actual_lead_scope(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        schema = review.decision_schema(packet)
        assert packet['schema'] == schema
        assert schema['discriminator']['propertyName'] == 'action'
        mapping = schema['discriminator']['mapping']
        assert set(mapping) == {'stop_affected', 'replace_task'}
        defs = schema['$defs']
        stop = defs[mapping['stop_affected'].rsplit('/', 1)[1]]
        replace = defs[mapping['replace_task'].rsplit('/', 1)[1]]
        new_task = defs[replace['properties']['new_task']['$ref'].rsplit('/', 1)[1]]
        redirect = defs[replace['properties']['redirects']['items']['$ref'].rsplit('/', 1)[1]]
        assert set(new_task['required']) == {'role', 'goal', 'completion_criteria', 'refs', 'depends_on', 'approach', 'decision_use'}
        assert new_task['properties']['refs']['items']['enum'] == sorted(packet['materials'])
        assert tasks['data'] not in new_task['properties']['depends_on']['items']['enum']
        assert redirect['properties']['task_id']['enum'] == [tasks['method']]
        assert stop['properties']['affected_task_ids']['items']['enum'] == packet['affected_task_ids']


@pytest.mark.parametrize('field', ['approach', 'decision_use'])
def test_explicit_different_approach_and_use_cannot_be_missing_or_whitespace(tmp_path, field):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, _, _ = terminal(db)
        raw = replacement(tasks)
        raw['new_task'][field] = '  '
        with pytest.raises(ValidationError):
            review.Decision.model_validate(raw)


def test_lead_reviewed_scope_not_predecessor_scope_is_the_new_assignment_limit(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        # Scope validator consumes the trusted lead packet; its origin proof is a separate guard.
        lead_scope = deepcopy(packet)
        lead_scope['materials']['supplement'] = 'Another approved synthetic metadata summary.'
        raw = replacement(tasks)
        raw['new_task']['refs'].append('supplement')
        raw['redirects'][0]['refs'].append('supplement')
        assert next(item for item in lead_scope['tasks'] if item['source_task'])['refs'] == ['catalog']
        assert review.require_decision(lead_scope, raw) == raw
        raw['new_task']['refs'].append('PRIVATE_UNAPPROVED_SOURCE')
        with pytest.raises(ValueError):
            review.require_decision(lead_scope, raw)
        errors = rejection.safe_stalled_review_errors(lead_scope, raw, ValueError('PRIVATE_EXCEPTION'))
        assert dict(path=['new_task', 'refs'], rule='material_references') in errors['issues']
        assert 'PRIVATE_' not in json.dumps(errors)


def test_union_schema_error_keeps_safe_nested_field_path_without_rejected_values(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = replacement(tasks)
        raw['new_task']['refs'] = 'PRIVATE_BAD_VALUE'
        with pytest.raises(ValidationError) as raised:
            review.Decision.model_validate(raw)
        errors = rejection.safe_stalled_review_errors(packet, raw, raised.value)
        assert dict(path=['new_task', 'refs'], rule='schema_validation') in errors['issues']
        assert set(errors) == {'issues', 'allowed_task_ids', 'allowed_task_facts', 'allowed_roles', 'allowed_refs',
                               'allowed_dependency_task_ids', 'allowed_redirect_task_ids'}
        assert 'PRIVATE_' not in json.dumps(errors)


def test_replacement_reason_or_unknown_ids_do_not_manufacture_progress_but_new_plan_is_preserved(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = replacement(tasks)
        raw['new_task']['refs'] = ['PRIVATE_BAD_REF']
        errors = rejection.safe_stalled_review_errors(packet, raw, ValueError('unsafe'))
        first = rejection._signature(raw, errors, stage='stalled_review')
        same = deepcopy(raw)
        same.update(reason='Only another explanation')
        same['new_task']['refs'] = ['ANOTHER_PRIVATE_BAD_REF']
        assert first == rejection._signature(same, rejection.safe_stalled_review_errors(packet, same, ValueError('unsafe')), stage='stalled_review')
        changed = deepcopy(raw)
        changed['new_task']['role'] = 'observer'
        assert first != rejection._signature(changed, rejection.safe_stalled_review_errors(packet, changed, ValueError('unsafe')), stage='stalled_review')
        changed = deepcopy(raw)
        changed['new_task']['approach'] = '先检查题意与资料限制是否一致，再组织可设计的验证步骤。'
        changed['new_task']['decision_use'] = '先把可执行与暂不可执行分开交回方法角色。'
        assert first == rejection._signature(changed, rejection.safe_stalled_review_errors(packet, changed, ValueError('unsafe')), stage='stalled_review')
        changed['new_task']['refs'] = ['catalog']
        assert review.require_decision(packet, changed) == changed  # Different lawful work needs no new data.


def test_repair_schema_reuses_the_exact_discriminated_decision_and_hold(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, _ = rejected(db)
        base, packet = claim(db, source, original, bad)
        assert base['schema'] == review.decision_schema(base)
        assert packet['schema']['oneOf'][0]['discriminator']['propertyName'] == 'action'
        assert set(packet['schema']['oneOf'][0]['discriminator']['mapping']) == {'stop_affected', 'replace_task'}
        assert packet['schema']['$defs'] == base['schema']['$defs']
        raw = replacement(tasks)
        # The family accepts the author's typed choice; only the application domain can make a successor.
        family = rejection.receive(db, 'v', 'stalled_review', original['binding'], binding=packet['binding'], raw=raw,
            producer=repair_producer(packet), status='accepted')
        assert family['status'] == 'accepted'
        assert dispatch.status(db, 'v')['tasks'][tasks['data']]['state'] == 'failed'
        assert review.replay(db, 'v', source)['status'] == 'rejected'


def test_real_wider_redirect_preserves_frozen_review_and_passes_different_approach_to_successor(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source = wider_terminal(db)
        packet = review.prepare(db, 'v', source, 'fixture')
        raw = replacement(tasks)
        raw['new_task']['refs'] = ['catalog', 'supplement']
        raw['redirects'][0]['refs'] = ['catalog', 'supplement']
        original_prefix = packet['dispatch_binding']
        result = review.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet))
        assert result['status'] == 'accepted' and result['application']['kind'] == 'task_replaced'
        state = dispatch.status(db, 'v')
        new_id = state['tasks'][tasks['data']]['replaced_by']
        assert state['tasks'][tasks['method']]['refs'] == ['catalog', 'supplement']
        assert state['tasks'][tasks['method']]['depends_on'] == [new_id]
        assert review.require_claim(db, 'v', packet, current=False) == packet
        assert dispatch.require_successor(db, 'v', new_id)['binding'] == result['application']['binding']
        assert packet['dispatch_binding'] == original_prefix != state['head']
        request = dispatch.dispatch(db, 'v', new_id)
        wire_packet = json.dumps(request, ensure_ascii=False)
        assert raw['new_task']['approach'] in wire_packet and raw['new_task']['decision_use'] in wire_packet
        assert dispatch.status(db, 'v')['tasks'][new_id]['creator']['claim_binding'] == packet['binding']


def test_repair_replacement_cycle_is_saved_for_owner_without_half_accepted_family_or_item(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _, original, bad, _ = rejected(db)
        _, packet = claim(db, source, original, bad)
        raw = replacement(tasks)
        raw['new_task']['depends_on'] = [tasks['method']]  # redirect makes this an actual cycle.
        before = dispatch.status(db, 'v')
        result = review.receive_repair(db, 'v', source, packet=packet, raw=raw, producer=repair_producer(packet))
        family = rejection.replay(db, 'v', 'stalled_review', original['binding'])
        assert family['status'] == 'rejected' and family['result']['raw'] == raw
        assert dict(path=['new_task', 'depends_on'], rule='dependency_cycle') in family['result']['errors']['issues']
        assert result['status'] == 'rejected' and result['raw'] == bad and result['repair_binding'] is None
        assert dispatch.status(db, 'v') == before
