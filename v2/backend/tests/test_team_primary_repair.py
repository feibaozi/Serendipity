"""Ordinary primary final repairs preserve task identity and use the real role parser."""
from contextlib import closing
from copy import deepcopy
from importlib import import_module
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply


def failed(db, role='data'):
    dispatch.start(db, 'v', question='核查已审目录边界。', materials={'catalog': 'A synthetic catalogue.'},
        first_reply=dict(initial_answer='先核目录。', minimum_delivery='有据的边界。', assignments=[assignment(role)]))
    request = dispatch.dispatch(db, 'v', role)
    bad = {'LOCAL_BAD_ROLE_FIELD': 'LOCAL_BAD_ROLE_VALUE_9234'}
    with pytest.raises(ValueError):
        dispatch.collect(db, 'v', role, binding=request['binding'], reply=bad)
    dispatch.collect(db, 'v', role, binding=request['binding'], error='Role final rejected by contract', rejected_reply=bad)
    return request, bad


def claim(db, role, request, bad):
    repair = import_module('app.research_lab.team_primary_repair')
    base = repair.base(db, 'v', role, project='fixture')
    try:
        dispatch.roles.read_role_result(base['reply_packet'], bad)
    except ValueError as exc:
        errors = rejection.safe_primary_errors(base, bad, exc)
    rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=bad, errors=errors,
        producer=dict(slot=role, ticket=base['origin_ticket'], wire_hash=seal(request['messages'])), origin=base)
    packet = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_' + role, ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return repair, base, packet, producer


@pytest.mark.parametrize('role', ['data', 'method', 'clarification', 'display', 'challenge', 'observer', 'custodian'])
def test_same_primary_task_repair_uses_original_parser_and_new_producing_ticket(tmp_path, role):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, bad = failed(db, role)
        repair, base, packet, producer = claim(db, role, request, bad)
        raw = sample_reply(role)
        before = dispatch.status(db, 'v')
        state = repair.receive(db, 'v', role, packet=packet, raw=raw, producer=producer)
        task = state['tasks'][role]
        assert task['state'] == 'returned' and task['binding'] == request['binding'] and task['error'] is None
        assert before['tasks'][role]['state'] == 'failed'
        assert task['repair_binding'] == packet['binding']
        notebook = workspace.view(db, state['notebook'])
        work, = notebook['work'].values()
        assert work['packet']['binding'] == base['reply_packet']['inputs'].get('question_version',
            base['reply_packet']['inputs'].get('task', {}).get('question_version'))
        assert work['raw']['question_version'] == work['packet']['binding']
        assert work['raw']['request_binding'] == work['raw']['repair_binding'] == packet['binding']
        assert work['raw']['origin_request_binding'] == request['binding']
        assert work['raw']['producer'] == producer and not notebook['decisions']
        assert work['raw']['receipt']['raw'] == raw
        original, = [row['event'] for row in dispatch._history(db, 'v') if row['event']['op'] == 'collect']
        assert original['rejected_reply'] == bad and original['work_id'] is None
        head = state['head']
        assert repair.receive(db, 'v', role, packet=packet, raw=raw, producer=producer)['head'] == head
        assert repair.require_base(db, 'v', base, current=False) == base
        with pytest.raises(ValueError):
            repair.require_base(db, 'v', base)
        item, = summary.preview(db, 'v')['items']
        assert item['producer'] == producer and item['request_binding'] == request['binding']
        assert item['repair_binding'] == packet['binding'] and item['work_id'] == work['id']


@pytest.mark.parametrize('outcome', ['hold', 'no_progress', 'malformed_hold', 'intent_observation'])
def test_primary_repair_wait_and_rejection_never_create_work(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, bad = failed(db)
        repair, base, packet, producer = claim(db, 'data', request, bad)
        raw = (dict(hold=True, reason='Need evidence', reopen_when='Approved evidence arrives') if outcome == 'hold'
               else dict(hold=True, reason='Missing reopen condition') if outcome == 'malformed_hold'
               else dict(observed='Intent is not an observation', refs=['_question'], limits=[])
               if outcome == 'intent_observation' else deepcopy(bad))
        state = repair.receive(db, 'v', 'data', packet=packet, raw=raw, producer=producer)
        assert state['tasks']['data']['state'] == 'failed'
        assert not workspace.view(db, state['notebook'])['work']
        family = rejection.replay(db, 'v', 'primary', base['origin_ticket'])
        assert family['status'] == (outcome if outcome in ('hold', 'no_progress') else 'rejected')
        if outcome == 'malformed_hold':
            assert dict(path=['reopen_when'], rule='schema_validation') in family['rejections'][-1]['errors']['issues']


def test_primary_work_and_accepted_result_roll_back_with_dispatch_append(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        request, bad = failed(db)
        repair, base, packet, producer = claim(db, 'data', request, bad)
        append = dispatch._append

        def interrupt(db, version, rows, event):
            if event['op'] == 'repair_success':
                raise RuntimeError('Fixed failure after work and accepted result, before dispatch append')
            return append(db, version, rows, event)

        monkeypatch.setattr(dispatch, '_append', interrupt)
        with pytest.raises(RuntimeError):
            repair.receive(db, 'v', 'data', packet=packet, raw=sample_reply('data'), producer=producer)
        state = dispatch.status(db, 'v')
        assert state['tasks']['data']['state'] == 'failed'
        assert not workspace.view(db, state['notebook'])['work']
        assert rejection.replay(db, 'v', 'primary', base['origin_ticket'])['status'] == 'claimed'


def test_frozen_primary_base_survives_independent_work_before_and_after_repair(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        dispatch.start(db, 'v', question='核查已审目录边界。', materials={'catalog': 'A synthetic catalogue.'},
            first_reply=dict(initial_answer='独立核查。', minimum_delivery='有据的边界。',
                assignments=[assignment('data'), assignment('observer')]))
        request = dispatch.dispatch(db, 'v', 'data')
        bad = {'LOCAL_BAD_ROLE_FIELD': 'LOCAL_BAD_ROLE_VALUE_9234'}
        dispatch.collect(db, 'v', 'data', binding=request['binding'], error='Invalid final', rejected_reply=bad)
        repair, base, packet, producer = claim(db, 'data', request, bad)
        independent = dispatch.dispatch(db, 'v', 'observer')
        dispatch.collect(db, 'v', 'observer', binding=independent['binding'], reply=sample_reply('observer'))
        assert repair.base(db, 'v', 'data', project='fixture') == base
        assert repair.require_base(db, 'v', base) == base
        repair.receive(db, 'v', 'data', packet=packet, raw=sample_reply('data'), producer=producer)
        assert repair.require_base(db, 'v', base, current=False) == base
        assert len(summary.preview(db, 'v')['items']) == 2


def test_consumed_tool_sources_require_a_retained_actual_producer(tmp_path, monkeypatch):
    from app.api import research_team_tools

    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        failed(db)
        repair = import_module('app.research_lab.team_primary_repair')
        # Domain boundary only: actual tool producer/recovery has its own acceptance suite.
        monkeypatch.setattr(research_team_tools, 'consumed_sources', lambda *args: {'tool:fixed': {}})
        with pytest.raises(ValueError, match='retained actual producer'):
            repair.base(db, 'v', 'data', project='fixture')


def test_primary_entry_explicitly_excludes_failed_assistance_task(tmp_path):
    from app.research_lab import team_consultation as consultation

    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        dispatch.start(db, 'v', question='核查目录。', materials={'catalog': 'A synthetic catalogue.'},
            first_reply=dict(initial_answer='先核来源。', minimum_delivery='边界。', assignments=[assignment('data')]))
        request = dispatch.dispatch(db, 'v', 'data')
        peer = consultation.submit_task(db, 'v', request['binding'], dict(role='observer', question='目录说明是否足够？',
            decision_use='决定交付边界。', refs=['catalog'], continuation=None))
        helper = dispatch.dispatch(db, 'v', peer['task_id'])
        dispatch.collect(db, 'v', peer['task_id'], binding=helper['binding'], error='Invalid peer final',
            rejected_reply={'bad_peer_field': 'fixture'})
        repair = import_module('app.research_lab.team_primary_repair')
        with pytest.raises(ValueError, match='exact primary dispatch'):
            repair.base(db, 'v', peer['task_id'], project='fixture')
