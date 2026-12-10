"""Stalled lead reviews stop exact failed branches and preserve other task evidence."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_primary_repair as primary
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply


def failed_branch(db):
    dispatch.start(db, 'v', question='核查目录与比较方法边界。', materials={'catalog': 'Synthetic catalogue'},
        first_reply=dict(initial_answer='按依赖核查，独立分支并行。', minimum_delivery='依据与未决条件。',
            assignments=[assignment('data'), assignment('method', 'data'), assignment('display', 'method'),
                         assignment('custodian'), assignment('challenge')]))
    sent = dispatch.dispatch(db, 'v', 'data')
    independent = dispatch.dispatch(db, 'v', 'custodian')
    in_flight = dispatch.dispatch(db, 'v', 'challenge')
    dispatch.collect(db, 'v', 'custodian', binding=independent['binding'], reply=sample_reply('custodian'))
    bad = dict(observed=None, refs=[], limits=[dict(kind='missing', refs=['LOCAL_BAD_REF'], text='LOCAL_BAD_TEXT', recheck='Check scope')])
    dispatch.collect(db, 'v', 'data', binding=sent['binding'], error='Primary contract failed', rejected_reply=bad)
    return sent, independent, in_flight, bad


def test_stalled_targets_follow_actual_dependencies_and_exclude_returned_or_inflight(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        failed_branch(db)
        targets = dispatch.stalled_targets(db, 'v', 'data')
        assert targets == ['data', 'method', 'display']
        state = dispatch.status(db, 'v')
        assert state['tasks']['custodian']['state'] == 'returned'
        assert state['tasks']['challenge']['state'] == 'dispatched'
        assert state['tasks']['method']['state'] == state['tasks']['display']['state'] == 'blocked'


@pytest.mark.parametrize('task_id', ['custodian', 'challenge', 'method', 'missing'])
def test_stalled_targets_require_the_actual_failed_origin(tmp_path, task_id):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        failed_branch(db)
        with pytest.raises(ValueError, match='failed'):
            dispatch.stalled_targets(db, 'v', task_id)


def test_shared_blocked_descendant_does_not_stop_another_failed_task_of_the_same_role(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        another = dict(assignment('data'), task_id='other_data', task_ref='other_data')
        dispatch.start(db, 'v', question='核对独立口径与共享依赖。', materials={'catalog': 'Synthetic catalogue'},
            first_reply=dict(initial_answer='两项数据任务独立。', minimum_delivery='保留各自依据。', assignments=[
                assignment('data'), another, assignment('method', 'data', 'other_data')]))
        for task_id in ('data', 'other_data'):
            sent = dispatch.dispatch(db, 'v', task_id)
            dispatch.collect(db, 'v', task_id, binding=sent['binding'], error='Independent rejected task', rejected_reply={})
        assert dispatch.stalled_targets(db, 'v', 'data') == ['data', 'method']
        state = dispatch.status(db, 'v')
        assert state['tasks']['other_data']['state'] == 'failed'
        assert state['tasks']['method']['state'] == 'blocked'


def reviewed_branch(db):
    from app.research_lab import team_stalled_review as stalled

    sent, independent, in_flight, bad = failed_branch(db)
    base = primary.base(db, 'v', 'data', project='fixture')
    rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=bad, origin=base,
        producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')},
        errors=rejection.safe_primary_errors(base, bad, ValueError('contract')))
    repair = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='fixture')
    invalid = deepcopy(bad)
    invalid['limits'][0].update(refs=['ANOTHER_UNKNOWN_REF'], text='Only changed wording')
    primary.receive(db, 'v', 'data', packet=repair, raw=invalid,
        producer=dict(slot='repair_data', ticket=rejection.ticket('fixture', repair), wire_hash=seal(['fixed repair', repair['binding']])))
    family = rejection.replay(db, 'v', 'primary', base['origin_ticket'])
    assert family['status'] == 'no_progress'
    source = dict(stage='primary', request_binding=base['origin_ticket'],
                  terminal_result_binding=family['result']['binding'], terminal_status='no_progress')
    packet = stalled.prepare(db, 'v', source, 'fixture')
    producer = dict(slot='review_stalled', ticket=stalled.ticket(packet), wire_hash=seal(['fixed lead review', packet['binding']]))
    decision = dict(action='stop_affected', reason='The source corrections have not progressed; preserve independent evidence.',
                    affected_task_ids=['data', 'method', 'display'])
    return stalled, source, packet, producer, decision, sent, in_flight, family


def test_accepted_stalled_stop_preserves_original_failures_paid_identity_and_independent_work(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, packet, producer, decision, sent, in_flight, original_family = reviewed_branch(db)
        before = dispatch.status(db, 'v')
        independent_work = before['tasks']['custodian']['work_id']
        review = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert review['status'] == 'accepted' and review['decision'] == decision
        state = dispatch.status(db, 'v')
        assert [state['tasks'][key]['state'] for key in decision['affected_task_ids']] == ['stopped'] * 3
        assert state['tasks']['custodian']['work_id'] == independent_work
        assert state['tasks']['challenge']['state'] == 'dispatched' and state['tasks']['challenge']['binding'] == in_flight['binding']
        assert state['tasks']['data']['binding'] == sent['binding'] and state['tasks']['data']['error'] == before['tasks']['data']['error']
        assert rejection.replay(db, 'v', 'primary', source['request_binding']) == original_family
        applied, = [row for row in dispatch._history(db, 'v') if row['event']['op'] == 'stalled_stop']
        assert review['application'] == dict(kind='stalled_stop', binding=applied['binding'])
        assert applied['event']['source'] == source and applied['event']['producer'] == producer
        assert applied['event']['claim_binding'] == packet['binding'] and applied['event']['affected_task_ids'] == decision['affected_task_ids']
        head = state['head']
        assert dispatch.stop_stalled(db, 'v', packet, decision, producer) == applied['binding']
        assert stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)['application'] == review['application']
        assert dispatch.status(db, 'v')['head'] == head
        dispatch.collect(db, 'v', 'challenge', binding=in_flight['binding'],
                         reply=sample_reply('challenge', quote='Synthetic catalogue'))
        evidence = summary.preview(db, 'v')
        assert evidence['stalled_reviews'] == [dict(source=source, task_kind='primary', claim_binding=packet['binding'], decision=decision,
                                                   repair_binding=None, producer=producer, application=review['application'])]
        assert {item['task_id']: item['state'] for item in evidence['items']}['data'] == 'stopped'
        assert workspace.view(db, state['notebook'])['work'][independent_work]
        assert evidence['first_reply']['minimum_delivery'] == '依据与未决条件。'


@pytest.mark.parametrize('target', ['custodian', 'challenge', 'unregistered_task'])
def test_stalled_stop_refuses_returned_inflight_or_unrelated_ids_without_touching_tasks(tmp_path, target):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, packet, producer, decision, _, _, _ = reviewed_branch(db)
        decision['affected_task_ids'].append(target)
        before = dispatch.status(db, 'v')
        review = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert review['status'] == 'rejected' and review['application'] is None
        assert dispatch.status(db, 'v') == before


def test_stop_requires_real_accepted_review_and_application_is_atomic(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, packet, producer, decision, _, _, _ = reviewed_branch(db)
        with pytest.raises(ValueError, match='accepted'):
            dispatch.stop_stalled(db, 'v', packet, decision, producer)
        before = dispatch.status(db, 'v')
        original = dispatch.stop_stalled

        def interrupt(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError('Controlled interruption after actual stalled_stop before review application')

        monkeypatch.setattr(dispatch, 'stop_stalled', interrupt)
        with pytest.raises(RuntimeError):
            stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        assert dispatch.status(db, 'v') == before
        assert stalled.replay(db, 'v', source)['status'] == 'claimed'
        assert stalled.replay(db, 'v', source)['application'] is None


def test_summary_refuses_application_fingerprint_without_its_actual_dispatch_record(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, packet, producer, decision, _, in_flight, _ = reviewed_branch(db)
        review = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer)
        dispatch.collect(db, 'v', 'challenge', binding=in_flight['binding'], reply=sample_reply('challenge', quote='Synthetic catalogue'))
        original = stalled.replay

        def wrong_application(*args, **kwargs):
            record = original(*args, **kwargs)
            record['application'] = dict(kind='stalled_stop', binding='f' * 64)
            return record

        monkeypatch.setattr(stalled, 'replay', wrong_application)
        with pytest.raises(ValueError, match='stalled'):
            summary.preview(db, 'v')
