"""Stalled lead reviews derive from exact terminal families, preserving their history."""
from contextlib import closing
from copy import deepcopy
import importlib
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_primary_repair as primary, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_dispatch import sample_reply


def stalled():
    return importlib.import_module('app.research_lab.team_stalled_review')


def terminal(db, *, hold=False, finish_independent=True):
    question, materials = '银行与科技盘中联动：保留目录限制。', dict(catalog='Approved synthetic metadata.')
    first = compile_jobs(question, dict(initial_answer='核目录后核方法，独立留存。', minimum_delivery='口径、限制和留存意见。',
        assignments=[dict(task_ref=role, role=role, goal='核对当前已审范围。', completion_criteria='给出处和缺口。',
                          refs=['catalog'], depends_on=['data'] if role == 'method' else [])
                     for role in ('data', 'method', 'custodian')]), review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    tasks = {item['role']: item['task_id'] for item in first['assignments']}
    request = dispatch.dispatch(db, 'v', tasks['data'])
    bad = sample_reply('data')
    bad['limits'][0].update(refs=['LOCAL_BAD_STALLED_REF'], text='LOCAL_BAD_STALLED_TEXT')
    dispatch.collect(db, 'v', tasks['data'], binding=request['binding'], error='Known role contract rejection', rejected_reply=bad)
    base = primary.base(db, 'v', tasks['data'], project='fixture')
    rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=bad,
        errors=rejection.safe_primary_errors(base, bad, ValueError('unsafe')), producer=base['origin_producer'], origin=base)
    claim = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='fixture')
    raw = (dict(hold=True, reason='当前需要继续核对证据边界。', reopen_when='有可核的新证据或不同办法。') if hold else deepcopy(bad))
    if not hold:
        raw['limits'][0].update(refs=['ANOTHER_BAD_REF'], text='仅换措辞。')
    family = rejection.receive(db, 'v', 'primary', base['origin_ticket'], binding=claim['binding'], raw=raw,
        producer=dict(slot='repair_data', ticket=rejection.ticket('fixture', claim), wire_hash='b' * 64),
        status='hold' if hold else 'rejected', errors=None if hold else rejection.safe_primary_errors(base, raw, ValueError('unsafe')))
    independent = dispatch.dispatch(db, 'v', tasks['custodian'])
    if finish_independent:
        dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    source = dict(stage='primary', request_binding=base['origin_ticket'], terminal_result_binding=family['result']['binding'],
                  terminal_status=family['status'])
    return tasks, source, independent


def producer(packet):
    return dict(slot='review_stalled', ticket=stalled().ticket(packet), wire_hash='c' * 64)


def decision(tasks):
    return dict(action='stop_affected', reason='该引用补正未改变可核依据，先停受影响分支，保留独立成果与缺口。',
                affected_task_ids=[tasks['data'], tasks['method']])


def test_terminal_source_becomes_one_safe_claim_without_changing_original_family(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        before = rejection.replay(db, 'v', 'primary', source['request_binding'])
        module = stalled()
        assert module.pending_sources(db, 'v') == [source]
        packet = module.prepare(db, 'v', source, 'fixture')
        assert packet == module.prepare(db, 'v', source, 'fixture')
        assert packet['source'] == source and packet['origin_kind'] == 'stalled_rejection'
        assert packet['affected_task_ids'] == [tasks['data'], tasks['method']]
        assert {task['task_id']: task['state'] for task in packet['tasks']} == {
            tasks['data']: 'failed', tasks['method']: 'blocked', tasks['custodian']: 'returned'}
        assert all(task['source_scope'] is not None for task in packet['tasks'])
        assert 'LOCAL_BAD' not in json.dumps(packet) and 'ANOTHER_BAD_REF' not in json.dumps(packet)
        assert rejection.replay(db, 'v', 'primary', source['request_binding']) == before


def test_accepted_stop_preserves_independent_work_and_original_terminal(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        module = stalled()
        packet = module.prepare(db, 'v', source, 'fixture')
        before = dispatch.status(db, 'v')['tasks'][tasks['custodian']]['work_id']
        reply = decision(tasks)
        result = module.receive(db, 'v', source, binding=packet['binding'], raw=reply, producer=producer(packet))
        assert result['status'] == 'accepted' and result['application']['kind'] == 'stalled_stop'
        state = dispatch.status(db, 'v')
        assert state['tasks'][tasks['data']]['state'] == state['tasks'][tasks['method']]['state'] == 'stopped'
        assert state['tasks'][tasks['custodian']]['work_id'] == before
        assert rejection.replay(db, 'v', 'primary', source['request_binding'])['status'] == 'no_progress'
        assert module.pending_sources(db, 'v') == []
        assert module.receive(db, 'v', source, binding=packet['binding'], raw=reply, producer=producer(packet)) == result
        assert module.require_claim(db, 'v', packet, current=False) == packet


@pytest.mark.parametrize('fault', ['source', 'stage', 'status', 'terminal'])
def test_unknown_or_forged_terminal_cannot_create_a_review(tmp_path, fault):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, source, _ = terminal(db)
        altered = dict(source)
        key, value = {'source': ('request_binding', 'a' * 64), 'stage': ('stage', 'summary'),
                      'status': ('terminal_status', 'claimed'), 'terminal': ('terminal_result_binding', 'f' * 64)}[fault]
        altered[key] = value
        with pytest.raises(ValueError):
            stalled().prepare(db, 'v', altered, 'fixture')


def test_rejected_decision_keeps_original_raw_and_only_safe_errors(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        module = stalled()
        packet = module.prepare(db, 'v', source, 'fixture')
        before = dispatch.status(db, 'v')['head']
        raw = dict(action='stop_affected', reason='LOCAL_REJECTED_LEAD_PROSE', affected_task_ids=[tasks['custodian'], 'LOCAL_BAD_TASK'])
        state = module.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet))
        assert state['status'] == 'rejected' and state['raw'] == raw and state['application'] is None
        assert 'LOCAL_' not in json.dumps(state['safe_errors'])
        assert dispatch.status(db, 'v')['head'] == before and module.pending_sources(db, 'v') == []
        assert module.prepare(db, 'v', source, 'fixture') == packet


def test_independent_late_reply_does_not_invalidate_original_claim(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, independent = terminal(db, finish_independent=False)
        module = stalled()
        packet = module.prepare(db, 'v', source, 'fixture')
        dispatch.collect(db, 'v', tasks['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
        assert module.require_claim(db, 'v', packet, current=True) == packet
        assert module.require_claim(db, 'v', packet, current=False) == packet


def test_hold_is_a_real_terminal_source_with_safe_role_opinion(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db, hold=True)
        packet = stalled().prepare(db, 'v', source, 'fixture')
        task = next(item for item in packet['tasks'] if item['task_id'] == tasks['data'])
        assert task['hold_opinion']['reason'] == '当前需要继续核对证据边界。'
        assert task['hold_opinion']['reopen_when'] == '有可核的新证据或不同办法。'
        assert packet['source']['terminal_status'] == 'hold'
