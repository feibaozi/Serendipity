"""A lead-selected replacement is one real primary task, not a rewritten first order."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_stalled_review as stalled, team_workspace as workspace
from app.research_lab import team_rejection as rejection
from app.research_lab import team_primary_repair as primary
from app.research_lab.planning import seal
from test_team_dispatch import sample_reply
from test_team_stalled_review import terminal, producer


def replacement(tasks, *, role='data'):
    return dict(action='replace_task', reason='原引用补正停滞；改为仅核目录已声明的字段，保留实际覆盖未知。',
        new_task=dict(role=role, goal='仅核目录中已声明的字段', completion_criteria='给出目录支持和不能支持的边界。',
            refs=['catalog'], depends_on=[], approach='逐字段核对已审说明，不推断实际行情覆盖。',
            decision_use='据字段声明决定哪些方法条件仍须补证。'),
        redirects=[dict(task_id=tasks['method'], refs=['catalog'])])


@pytest.mark.parametrize('role', ['data', 'observer'])
def test_lead_replacement_has_its_own_identity_workspace_and_exact_redirect(tmp_path, role):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        before = dispatch.status(db, 'v')
        first = deepcopy(before['first_reply'])
        packet = stalled.prepare(db, 'v', source, 'fixture')
        raw, actual_producer = replacement(tasks, role=role), producer(packet)
        expected_id = dispatch.successor_identity('v', tasks['data'], packet['binding'], None, raw)
        review = stalled.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=actual_producer)
        assert review['status'] == 'accepted', review
        state = dispatch.status(db, 'v')
        old, new = state['tasks'][tasks['data']], state['tasks'][expected_id]
        assert old['state'] == 'stopped' and old['replaced_by'] == expected_id
        assert new['role'] == role and new['kind'] == 'primary' and new['predecessor_task_id'] == tasks['data']
        assert new['creator'] == dict(source=source, claim_binding=packet['binding'], repair_binding=None, producer=actual_producer)
        assert new['goal'] == raw['new_task']['goal'] and new['completion_criteria'] == raw['new_task']['completion_criteria']
        assert state['tasks'][tasks['method']]['depends_on'] == [expected_id]
        assert state['tasks'][tasks['custodian']] == before['tasks'][tasks['custodian']]
        assert state['first_reply'] == first and len(first['assignments']) == 3
        row = dispatch.require_successor(db, 'v', expected_id)
        assert row['event']['assignment']['task_id'] == expected_id
        assert review['application'] == dict(kind='task_replaced', binding=row['binding'])
        assert workspace.view(db, state['notebook'])['items']['task/' + expected_id]['text'] == raw['new_task']['goal']
        sent = dispatch.dispatch(db, 'v', expected_id)
        assignment = json.loads(dispatch._sent(dispatch._history(db, 'v'), expected_id)['task']['assignment'])
        assert assignment['predecessor_task_id'] == tasks['data'] and assignment['creator_application'] == row['binding']
        assert assignment['successor_spec'] == raw['new_task']
        assert raw['new_task']['approach'] in json.dumps(assignment, ensure_ascii=False)
        assert raw['new_task']['decision_use'] in json.dumps(assignment, ensure_ascii=False)
        dispatch.collect(db, 'v', expected_id, binding=sent['binding'], reply=sample_reply(role))
        following = dispatch.dispatch(db, 'v', tasks['method'])
        dispatch.collect(db, 'v', tasks['method'], binding=following['binding'], reply=sample_reply('method'))
        evidence = summary.preview(db, 'v')
        item = next(item for item in evidence['items'] if item['task_id'] == expected_id)
        assert item['refs'] == ['catalog'] and item['predecessor_task_id'] == tasks['data']
        assert item['creator'] == new['creator']
        assert next(item for item in evidence['items'] if item['task_id'] == tasks['data'])['replaced_by'] == expected_id
        head = dispatch.status(db, 'v')['head']
        assert dispatch.replace_stalled(db, 'v', packet, raw, actual_producer) == row['binding']
        assert dispatch.status(db, 'v')['head'] == head
        assert rejection.replay(db, 'v', 'primary', source['request_binding'])['status'] == 'no_progress'


@pytest.mark.parametrize('invalid', ['old_dependency', 'cycle', 'unregistered_ref', 'inflight_redirect', 'returned_redirect'])
def test_replacement_refuses_invalid_actual_graph_or_targets_without_mutation(tmp_path, invalid):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, independent = terminal(db, finish_independent=invalid != 'inflight_redirect')
        packet = stalled.prepare(db, 'v', source, 'fixture')
        raw = replacement(tasks)
        if invalid == 'old_dependency':
            raw['new_task']['depends_on'] = [tasks['data']]
        elif invalid == 'cycle':
            raw['new_task']['depends_on'] = [tasks['method']]
        elif invalid == 'unregistered_ref':
            raw['new_task']['refs'] = ['LOCAL_BAD_NEW_REF']
        else:
            raw['redirects'] = [dict(task_id=tasks['custodian'], refs=['catalog'])]
        before = dispatch.status(db, 'v')
        record = stalled.receive(db, 'v', source, binding=packet['binding'], raw=raw, producer=producer(packet))
        assert record['status'] == 'rejected' and record['application'] is None
        assert dispatch.status(db, 'v') == before
        assert not any(row['event']['op'] == 'task_replaced' for row in dispatch._history(db, 'v'))


def test_same_lineage_cannot_repeat_the_exact_task_by_changing_only_top_level_reason(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        decision = replacement(tasks)
        result = stalled.receive(db, 'v', source, binding=packet['binding'], raw=decision, producer=producer(packet))
        assert result['status'] == 'accepted'
        successor = dispatch.status(db, 'v')['tasks'][tasks['data']]['replaced_by']
        sent = dispatch.dispatch(db, 'v', successor)
        bad = sample_reply('data')
        bad['limits'][0]['refs'] = ['LOCAL_BAD_SUCCESSOR_REF']
        dispatch.collect(db, 'v', successor, binding=sent['binding'], error='Known successor contract failure', rejected_reply=bad)
        base = primary.base(db, 'v', successor, project='fixture')
        rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=bad, origin=base,
            producer=base['origin_producer'], errors=rejection.safe_primary_errors(base, bad, ValueError('refs')))
        claim = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='fixture')
        failure = rejection.receive(db, 'v', 'primary', base['origin_ticket'], binding=claim['binding'], raw=bad,
            producer=dict(slot='repair_data', ticket=rejection.ticket('fixture', claim), wire_hash=seal(claim)),
            status='rejected', errors=rejection.safe_primary_errors(base, bad, ValueError('refs')))
        second_source = dict(stage='primary', request_binding=base['origin_ticket'],
            terminal_result_binding=failure['result']['binding'], terminal_status='no_progress')
        second = stalled.prepare(db, 'v', second_source, 'fixture')
        repeated = dict(decision, reason='Changed top-level explanation only')
        record = stalled.receive(db, 'v', second_source, binding=second['binding'], raw=repeated, producer=producer(second))
        assert record['status'] == 'rejected' and record['application'] is None
        assert len([row for row in dispatch._history(db, 'v') if row['event']['op'] == 'task_replaced']) == 1


@pytest.mark.parametrize('boundary', ['workspace_item', 'application'])
def test_replacement_workspace_task_redirect_and_acceptance_rollback_together(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        before = dispatch.status(db, 'v')
        notebook = workspace.view(db, before['notebook'])
        add_item, replace = workspace.add_successor_item, dispatch.replace_stalled

        def interrupt_item(*args, **kwargs):
            result = add_item(*args, **kwargs)
            if boundary == 'workspace_item':
                raise RuntimeError('Controlled failure after actual successor workspace item')
            return result

        def interrupt_application(*args, **kwargs):
            result = replace(*args, **kwargs)
            if boundary == 'application':
                raise RuntimeError('Controlled failure after replacement before accepted application')
            return result

        monkeypatch.setattr(workspace, 'add_successor_item', interrupt_item)
        monkeypatch.setattr(dispatch, 'replace_stalled', interrupt_application)
        with pytest.raises(RuntimeError):
            stalled.receive(db, 'v', source, binding=packet['binding'], raw=replacement(tasks), producer=producer(packet))
        assert dispatch.status(db, 'v') == before
        assert workspace.view(db, before['notebook']) == notebook
        assert stalled.replay(db, 'v', source)['status'] == 'claimed'


def test_feedback_on_a_failed_successor_uses_current_assignment_and_keeps_creator(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        tasks, source, _ = terminal(db)
        packet = stalled.prepare(db, 'v', source, 'fixture')
        stalled.receive(db, 'v', source, binding=packet['binding'], raw=replacement(tasks), producer=producer(packet))
        successor = dispatch.status(db, 'v')['tasks'][tasks['data']]['replaced_by']
        sent = dispatch.dispatch(db, 'v', successor)
        dispatch.collect(db, 'v', successor, binding=sent['binding'], error='Known format rejection', rejected_reply={})
        before = dispatch.status(db, 'v')
        event = dispatch.feedback(db, 'v', successor, expected_head=before['head'], binding=sent['binding'],
                                  issue='one failed successor format', kind='format', note='Return the declared reply contract.')
        assert event['action'] == 'correct'
        state = dispatch.status(db, 'v')
        assert state['tasks'][successor]['creator'] == before['tasks'][successor]['creator']
        assert state['tasks'][successor]['creator_application'] == before['tasks'][successor]['creator_application']
        assert state['tasks'][successor]['predecessor_task_id'] == tasks['data']
        assert state['tasks'][successor]['successor_spec'] == replacement(tasks)['new_task']
        assert json.loads(event['assignment']['assignment'])['original'] == before['tasks'][successor]['assignment']


def test_successor_signature_uses_set_semantics_for_scopes_dependencies_and_redirects():
    decision = replacement({'method': 'method'})
    decision['new_task'].update(refs=['catalog', 'scope'], depends_on=['left', 'right'])
    decision['redirects'] = [dict(task_id='a', refs=['catalog', 'scope']), dict(task_id='b', refs=['scope', 'catalog'])]
    tasks = dict(left=dict(binding='l', work_id='wl'), right=dict(binding='r', work_id='wr'))
    sources = dict(catalog='c' * 64, scope='s' * 64)
    changed = deepcopy(decision)
    changed['reason'] = 'Changed explanatory wording'
    changed['new_task']['refs'].reverse()
    changed['new_task']['depends_on'].reverse()
    changed['redirects'].reverse()
    for redirect in changed['redirects']:
        redirect['refs'].reverse()
    assert dispatch._successor_signature(tasks, decision, sources) == dispatch._successor_signature(tasks, changed, sources)
    changed['new_task']['approach'] += ' A genuinely different exact instruction.'
    assert dispatch._successor_signature(tasks, decision, sources) != dispatch._successor_signature(tasks, changed, sources)
