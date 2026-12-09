from importlib import import_module
import json

import pytest


class Store:
    def __init__(self):
        self.rows = {}

    def declare(self, packet):
        key = json.dumps(packet, sort_keys=True)
        self.rows.setdefault(key, {'status': 'queued', 'output': None})
        return key

    def get(self, key):
        return self.rows[key]

    def claim(self, key):
        return None if self.rows[key]['status'] == 'success' else key

    def finish(self, key, owner, answer=None, *, error=None):
        if answer is not None and answer not in ({'decision': 'include'}, {'decision': 'exclude'}):
            raise ValueError('invalid_answer')
        self.rows[key] = {'status': 'success' if answer else 'failed', 'output': answer}


def inputs(edges, events=1, terminal=()):
    ids = sorted({oid for _, a, b, _ in edges for oid in (a, b)})
    graph = {'profiles': [{'id': oid, 'terminal': oid in terminal} for oid in ids],
             'edges': [{'id': key, 'source': a, 'target': b, 'kind': kind,
                        'mechanism': key, 'condition': 'If applicable'} for key, a, b, kind in edges]}
    profiles = {oid: {'object_id': oid, 'identity': {'name': oid}, 'claims': []} for oid in ids}
    source = {'news_id': 'fixture', 'published_at': '2026-09-01T09:00:00+08:00',
              'text_level': 'summary', 'spans': {'s0': 'A retained event.'}}
    parsed = [{'event_id': f'e{i}', 'claim': 'A retained event.', 'evidence_ids': ['s0']}
              for i in range(events)]
    return graph, profiles, source, parsed


def network(data):
    return import_module('app.news_policy.traversal').Network(*data)


def test_diamond_feedback_converges_without_repeating_edges_or_reading_jobs():
    data = inputs([('ab','a','b','horizontal'), ('ac','a','c','horizontal'),
                   ('bd','b','d','horizontal'), ('cd','c','d','horizontal'),
                   ('da','d','a','horizontal'), ('de','d','e','horizontal')])
    net, store, calls = network(data), Store(), []
    result = net.run(['a'], store, lambda p: calls.append(p) or {'decision': 'include'})
    assert result['status'] == 'complete' and len(calls) == 7
    assert len(result['reading_jobs']) == 5
    assert len({j['reading_key'] for j in result['reading_jobs']}) == 5
    assert net.run(['a'], store, lambda p: pytest.fail('Repeated successful task')) == result
    d = next(j for j in result['reading_jobs'] if j['object_id'] == 'd')
    assert {'bd','cd'} <= {e['edge']['id'] for e in d['event_evidence'][0]['edges']}


def test_horizontal_closure_precedes_vertical_and_terminal_stops():
    net = network(inputs([('ab','a','b','horizontal'), ('bc','b','c','vertical'),
                          ('cd','c','d','horizontal'), ('ds','d','s','company')], terminal={'s'}))
    order = []
    result = net.run(['a'], Store(), lambda p: order.append(p.get('edge', {}).get('id', 'entry')) or {'decision':'include'})
    assert result['status'] == 'complete' and order == ['entry','ab','bc','cd','ds']


def test_failure_is_pending_and_resume_does_not_repeat_success():
    net = network(inputs([('ab','a','b','horizontal'), ('av','a','v','vertical')]))
    store, calls = Store(), []
    def fail(p):
        key = p.get('edge', {}).get('id', 'entry')
        calls.append(key)
        if key == 'ab':
            raise RuntimeError('Transport fixture')
        return {'decision': 'include'}
    first = net.run(['a'], store, fail)
    assert first['status'] == 'pending' and not first['reading_jobs']
    assert calls == ['entry', 'ab']
    second = net.run(['a'], store, lambda p: calls.append(p.get('edge', {}).get('id', 'entry')) or {'decision':'include'})
    assert second['status'] == 'complete' and calls == ['entry','ab','ab','av']


def test_empty_recall_is_not_model_negative_and_does_not_create_work():
    net = network(inputs([('ab','a','b','horizontal')]))
    store = Store()
    result = net.run([], store)
    assert result['status'] == 'no_entry' and not result['task_keys']
    assert not result['reading_jobs'] and not store.rows


def test_two_events_and_independent_mechanisms_remain_separate():
    net = network(inputs([('ab1','a','b','horizontal'), ('ab2','a','b','horizontal')], events=2))
    calls = []
    result = net.run(['a'], Store(), lambda p: calls.append(p) or {'decision':'include'})
    assert len(calls) == 6 and len(result['reading_jobs']) == 2
    assert len(result['reading_jobs'][0]['event_evidence']) == 2


def test_packet_is_not_changed_by_unrelated_graph_edges_or_prior_path():
    first = network(inputs([('ab','a','b','horizontal')]))
    second = network(inputs([('ab','a','b','horizontal'), ('bc','b','c','horizontal')]))
    assert first.packet(first.events[0], 'edge', 'b', 'ab') == second.packet(second.events[0], 'edge', 'b', 'ab')


@pytest.mark.parametrize('bad', ['cycle', 'terminal_outgoing', 'unknown_reference', 'missing_terminal'])
def test_invalid_snapshots_are_rejected(bad):
    data = inputs([('ab','a','b','vertical')])
    if bad == 'cycle':
        data[0]['edges'].append({'id':'ba','source':'b','target':'a','kind':'vertical','mechanism':'x','condition':'y'})
    elif bad == 'terminal_outgoing':
        data[0]['profiles'][0]['terminal'] = True
    elif bad == 'unknown_reference':
        data[3][0]['evidence_ids'] = ['missing']
    else:
        del data[0]['profiles'][0]['terminal']
    with pytest.raises(ValueError):
        network(data)


def test_rejected_entry_can_still_be_reached_by_valid_other_edge():
    net = network(inputs([('ab','a','b','horizontal')]))
    result = net.run(['a','b'], Store(), lambda p: {
        'decision': 'exclude' if p['operation'] == 'entry' and p['target_id'] == 'b' else 'include'})
    assert result['candidates'] == ['a','b']


def test_mutating_snapshot_after_construction_is_rejected():
    data = inputs([('ab','a','b','horizontal')])
    net = network(data)
    data[3][0]['claim'] = 'Caller mutation'
    assert net.events[0]['claim'] == 'A retained event.'
    net.events[0]['claim'] = 'Internal mutation'
    with pytest.raises(ValueError, match='fixed_snapshot_changed'):
        net.run(['a'], Store())
