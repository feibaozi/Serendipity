"""Lead-owned coordination changes only explicit, editable task branches."""
from contextlib import closing
from copy import deepcopy
from importlib import import_module
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import specialist_advice, specialist_pilot, team_dispatch as dispatch
from app.research_lab.planning import seal


def coordination():
    return import_module('app.research_lab.team_coordination')


def setup(db, *, wide=False, order=('a', 'b', 'c')):
    materials = dict(catalog='Approved synthetic directory', extra='Independent scope')
    assignments = [dict(task_ref=key, role='data', goal='Check ' + key, completion_criteria='Cite known scope',
                        refs=['catalog', 'extra'] if wide and key == 'b' else ['catalog'], depends_on=[])
                   for key in order]
    question = '核对目录边界并保留未知。'
    first = compile_jobs(question, dict(initial_answer='先独立核查，再统筹依赖', minimum_delivery='可核事实与缺口',
                                       assignments=assignments), review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    ids = {item['task_ref']: item['task_id'] for item in first['assignments']}
    return ids, dispatch.dispatch(db, 'v', ids['a'])


def ask(ids, *, related=('b',), kind='dependency'):
    return dict(kind=kind, requirement='请统筹核查依赖', impact='当前步骤需先接对方结果',
                related_task_ids=[ids[key] for key in related], refs=['catalog'])


def decide(action='revise_dependencies', *, dependencies=(), order=(), stopped=()):
    return dict(action=action, reason='按当前证据范围重新安排相关工作', dependencies=list(dependencies),
                task_order=list(order), stopped_task_ids=list(stopped))


def open_case(db, ids, packet, **kwargs):
    module = coordination()
    request = ask(ids, **kwargs)
    case = module.submit(db, 'v', ids['a'], binding=packet['binding'], request=request)
    return case, module.prepare(db, 'v', case['case_id'])


@pytest.mark.parametrize('role', ['data', 'method', 'clarification', 'challenge', 'display', 'observer', 'custodian'])
@pytest.mark.parametrize('assistance', [False, True])
def test_each_role_schema_has_independent_coordination_request(role, assistance):
    inputs = dict(question_version='x', question='原题', minimum_delivery='交付', materials=dict(catalog='safe'))
    if assistance:
        packet = specialist_pilot.peer_packet(role, inputs)
    elif role == 'method':
        packet = specialist_pilot.packet(role, dict(task=inputs, data=dict(observed=None, refs=[], limits=[]),
            data_binding=None, methods=[], method_scope=[]))
    elif role == 'data':
        packet = specialist_pilot.packet(role, inputs)
    else:
        packet = specialist_advice.prepare(role, inputs)
    assert any('coordination_request' in option.get('properties', {}) for option in packet['schema']['oneOf'])


def test_request_replay_freezes_origin_and_does_not_stop_independent_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db)
        module = coordination()
        case, claim = open_case(db, ids, packet)
        state = dispatch.status(db, 'v')
        assert state['tasks'][ids['a']]['state'] == 'awaiting_coordination'
        assert dispatch._sent(dispatch._history(db, 'v'), ids['a']) is None
        assert state['tasks'][ids['c']]['state'] == 'ready'
        assert state['task_order'] == [ids[key] for key in ('a', 'b', 'c')]
        assert module.submit(db, 'v', ids['a'], binding=packet['binding'], request=ask(ids)) == case
        assert module.prepare(db, 'v', case['case_id']) == claim
        record = module.replay(db, 'v', case['case_id'])
        assert claim['origin_request_binding'] == record['request_binding']
        assert claim['requester']['binding'] == packet['binding']
        assert set(claim['materials']) == {'catalog', 'extra', '_question'}
        assert set(record['request']['materials']) == {'catalog', '_question'}
        assert 'raw' not in json.dumps(claim['tasks'])


def test_dependency_decision_can_wait_for_inflight_target_and_release_after_its_real_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db)
        target = dispatch.dispatch(db, 'v', ids['b'])
        case, claim = open_case(db, ids, packet)
        raw = decide(dependencies=[dict(task_id=ids['a'], depends_on=[ids['b']])])
        state = coordination().receive(db, 'v', case['case_id'], binding=claim['binding'], raw=raw)
        assert state['tasks'][ids['a']]['state'] == 'waiting'
        assert state['tasks'][ids['b']]['state'] == 'dispatched'
        assert dispatch._sent(dispatch._history(db, 'v'), ids['b'])['request'] == target
        assert state['tasks'][ids['c']]['state'] == 'ready'
        dispatch.collect(db, 'v', ids['b'], binding=target['binding'],
                         reply=dict(observed='目录单位已核', refs=['catalog'], limits=[]))
        resumed = dispatch.dispatch(db, 'v', ids['a'])
        brief = json.loads(json.loads(resumed['messages'][1]['content'])['minimum_delivery'])
        assignment = json.loads(brief['assignment'])
        pending = assignment['pending_team_replies']
        assert pending[ids['b']]['reply']['observed'] == '目录单位已核'
        assert pending[ids['b']]['work_id']
        decision, = assignment['coordination_decisions']
        assert decision['case_id'] == case['case_id'] and decision['claim_binding'] == claim['binding']
        assert decision['reason'] == raw['reason'] and decision['depends_on'] == [ids['b']]
        assert set(decision) == {'case_id', 'claim_binding', 'action', 'reason', 'depends_on', 'priority'}


@pytest.mark.parametrize('failure', ['cycle', 'inflight_edit', 'foreign_scope'])
def test_invalid_decision_is_recorded_once_without_changing_tasks_or_reissuing_claim(tmp_path, failure):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db, wide=failure == 'foreign_scope')
        if failure == 'inflight_edit':
            dispatch.dispatch(db, 'v', ids['b'])
        case, claim = open_case(db, ids, packet)
        changes = [dict(task_id=ids['a'], depends_on=[ids['b']])]
        if failure in ('cycle', 'inflight_edit'):
            changes.append(dict(task_id=ids['b'], depends_on=[ids['a']]))
        raw = decide(dependencies=changes)
        module = coordination()
        state = module.receive(db, 'v', case['case_id'], binding=claim['binding'], raw=raw)
        assert state['tasks'][ids['a']]['state'] == 'awaiting_coordination'
        assert state['tasks'][ids['a']]['depends_on'] == []
        assert case['case_id'] not in module.pending(db, 'v')
        record = module.replay(db, 'v', case['case_id'])
        assert record['status'] == 'rejected' and record['raw'] == raw and record['reason']
        head = state['head']
        assert module.receive(db, 'v', case['case_id'], binding=claim['binding'], raw=raw)['head'] == head


def test_priority_is_real_order_and_stopping_is_local_business_state(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db)
        case, claim = open_case(db, ids, packet, related=('b', 'c'), kind='priority')
        module = coordination()
        order = [ids[key] for key in ('c', 'b', 'a')]
        state = module.receive(db, 'v', case['case_id'], binding=claim['binding'],
                               raw=decide('set_order', order=order))
        assert state['task_order'] == order and state['tasks'][ids['a']]['state'] == 'ready'
        next_packet = dispatch.dispatch(db, 'v', ids['a'])
        second, second_claim = open_case(db, ids, next_packet, related=('b',), kind='no_progress')
        state = module.receive(db, 'v', second['case_id'], binding=second_claim['binding'],
                               raw=decide('stop_affected', stopped=[ids['a'], ids['b']]))
        assert state['tasks'][ids['a']]['state'] == state['tasks'][ids['b']]['state'] == 'stopped'
        assert state['tasks'][ids['c']]['state'] == 'ready'
        assert not state['authorized_to_execute']


def test_lead_receives_saved_stage_evidence_in_full_reviewed_scope_without_round_head_churn(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db, wide=True)
        target = dispatch.dispatch(db, 'v', ids['b'])
        progress = dict(summary='已核独立材料口径', evidence_refs=['extra'], unresolved='尚需复核说明',
                        next_action='continue', approach='对照登记说明', decision_use='决定可报告的边界', wait_for=None)
        dispatch.checkpoint(db, 'v', ids['b'], binding=target['binding'], progress=progress)
        target = dispatch.dispatch(db, 'v', ids['b'])
        dispatch.collect(db, 'v', ids['b'], binding=target['binding'],
                         reply=dict(observed='额外登记来源的单位已核', refs=['extra'], limits=[]))
        case, claim = open_case(db, ids, packet)
        target_projection = next(item for item in claim['tasks'] if item['task_id'] == ids['b'])
        assert target_projection['evidence_visibility'] == 'visible'
        assert target_projection['progress']['summary'] == progress['summary']
        assert target_projection['progress']['approach'] == progress['approach']
        assert target_projection['progress']['progress_binding']
        assert target_projection['returned']['proposal'] == '额外登记来源的单位已核'
        assert target_projection['returned']['work_id']
        assert target_projection['returned']['evidence_refs'] == ['extra']
        assert 'extra' in target_projection['source_scope']
        assert 'extra' in claim['materials'] and 'extra' not in coordination().replay(db, 'v', case['case_id'])['request']['materials']
        independent = dispatch.dispatch(db, 'v', ids['c'])
        dispatch.collect(db, 'v', ids['c'], binding=independent['binding'],
                         reply=dict(observed='独立分支已完成', refs=['catalog'], limits=[]))
        assert coordination().require_current_claim(db, 'v', claim) == claim
        state = coordination().receive(db, 'v', case['case_id'], binding=claim['binding'],
                                       raw=decide('set_order', order=[ids['a']]))
        assert state['tasks'][ids['a']]['state'] == 'ready'
        assert state['tasks'][ids['b']]['refs'] == ['catalog', 'extra']
        assert state['tasks'][ids['a']]['refs'] == ['catalog']


@pytest.mark.parametrize('order', [('a', 'b', 'c'), ('a', 'c', 'b')], ids=['wide_then_narrow', 'narrow_then_wide'])
@pytest.mark.parametrize('wrong_scope', [False, True], ids=['valid', 'wrong_scope'])
def test_stage_scope_is_rebuilt_for_each_task_without_order_dependent_carryover(tmp_path, monkeypatch, order, wrong_scope):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        ids, packet = setup(db, wide=True, order=order)
        wide = dispatch.dispatch(db, 'v', ids['b'])
        progress = dict(summary='宽范围阶段记录', evidence_refs=['extra'], unresolved='等负责人协调',
                        next_action='continue', approach='核实已审来源', decision_use='明确后续安排', wait_for=None)
        dispatch.checkpoint(db, 'v', ids['b'], binding=wide['binding'], progress=progress)
        narrow = dispatch.dispatch(db, 'v', ids['c'])
        dispatch.collect(db, 'v', ids['c'], binding=narrow['binding'],
                         reply=dict(observed='窄范围资料已核', refs=['catalog'], limits=[]))
        case, claim = open_case(db, ids, packet, related=('b', 'c'))
        module = coordination()
        if wrong_scope:
            # Bypass only the already-tested claim equality gate. All scope values,
            # versions and historical work/progress still come from the real journal.
            record = module.replay(db, 'v', case['case_id'])
            claim = deepcopy(claim)
            wide_item = next(item for item in claim['tasks'] if item['task_id'] == ids['b'])
            narrow_item = next(item for item in claim['tasks'] if item['task_id'] == ids['c'])
            narrow_item['source_scope']['extra'] = wide_item['source_scope']['extra']
            claim['binding'] = seal({key: value for key, value in claim.items() if key != 'binding'})
            monkeypatch.setattr(module, 'replay', lambda *_: dict(record, claim=claim))
            with pytest.raises(ValueError, match='stage scope differs'):
                module.require_current_claim(db, 'v', claim)
        else:
            assert module.require_current_claim(db, 'v', claim) == claim
