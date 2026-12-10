"""Corrected lead dispositions keep their original rejected answer and actual new producer."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_rejection as rejection
from app.research_lab import team_primary_repair as primary, team_stalled_review as stalled
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab.planning import seal
from test_team_dispatch import sample_reply


def repair_claim(db):
    question, materials = '核查目录与比较方法边界。', {'catalog': 'Synthetic catalogue'}
    lead = dict(initial_answer='依赖方法与独立留存并行。', minimum_delivery='依据与未决条件。', assignments=[
        dict(task_ref=role, role=role, goal='Check ' + role, completion_criteria='Keep evidence and limits.', refs=['catalog'],
             depends_on=['data'] if role == 'method' else ['method'] if role == 'display' else [])
        for role in ('data', 'method', 'display', 'custodian', 'challenge')])
    first = compile_jobs(question, lead, review_version='v', allowed_refs=materials)
    ids = {item['role']: item['task_id'] for item in first['assignments']}
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    sent = dispatch.dispatch(db, 'v', ids['data'])
    independent = dispatch.dispatch(db, 'v', ids['custodian'])
    in_flight = dispatch.dispatch(db, 'v', ids['challenge'])
    dispatch.collect(db, 'v', ids['custodian'], binding=independent['binding'], reply=sample_reply('custodian'))
    bad = dict(observed=None, refs=[], limits=[dict(kind='missing', refs=['LOCAL_BAD_REF'], text='LOCAL_BAD_TEXT', recheck='Check scope')])
    dispatch.collect(db, 'v', ids['data'], binding=sent['binding'], error='Primary contract failed', rejected_reply=bad)
    origin = primary.base(db, 'v', ids['data'], project='fixture')
    rejection.record(db, 'v', 'primary', origin['origin_ticket'], raw=bad, origin=origin,
        producer={key: origin['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')},
        errors=rejection.safe_primary_errors(origin, bad, ValueError('contract')))
    corrected = rejection.prepare(db, 'v', 'primary', origin['origin_ticket'], base_request=origin, project='fixture')
    another_bad = deepcopy(bad)
    another_bad['limits'][0].update(refs=['ANOTHER_BAD_REF'], text='Only new wording')
    primary.receive(db, 'v', ids['data'], packet=corrected, raw=another_bad,
        producer=dict(slot='repair_data', ticket=rejection.ticket('fixture', corrected), wire_hash=seal(corrected)))
    primary_family = rejection.replay(db, 'v', 'primary', origin['origin_ticket'])
    assert primary_family['status'] == 'no_progress'
    source = dict(stage='primary', request_binding=origin['origin_ticket'],
                  terminal_result_binding=primary_family['result']['binding'], terminal_status='no_progress')
    original = stalled.prepare(db, 'v', source, 'fixture')
    origin_producer = dict(slot='review_stalled', ticket=stalled.ticket(original), wire_hash=seal(original))
    decision = dict(action='stop_affected', reason='Stop unresolved branches and keep independent evidence.',
                    affected_task_ids=[ids[role] for role in ('data', 'method', 'display')])
    wrong = dict(action='stop_affected', reason='LOCAL_REJECTED_LEAD_REASON', affected_task_ids=[ids['data'], 'LOCAL_BAD_LEAD_TARGET'])
    record = stalled.receive(db, 'v', source, binding=original['binding'], raw=wrong, producer=origin_producer)
    assert record['status'] == 'rejected' and record['application'] is None
    base = stalled.repair_base(db, 'v', source)
    rejection.record(db, 'v', 'stalled_review', original['binding'], raw=wrong, producer=origin_producer,
                     errors=rejection.safe_stalled_review_errors(base, wrong, ValueError('affected scope')))
    claim = rejection.prepare(db, 'v', 'stalled_review', original['binding'], base_request=base, project='fixture')
    producer = dict(slot='repair_stalled_review', ticket=rejection.ticket('fixture', claim),
                    wire_hash=seal(['actual fixed repair response', claim['binding']]))
    return stalled, source, original, origin_producer, decision, in_flight, primary_family, wrong, claim, producer, ids


def test_repaired_stalled_decision_uses_new_receipt_and_keeps_original_raw_in_local_history(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, original, origin_producer, decision, in_flight, primary_family, wrong, claim, producer, ids = repair_claim(db)
        state_before = dispatch.status(db, 'v')
        review = stalled.receive_repair(db, 'v', source, packet=claim, raw=decision, producer=producer)
        assert review['status'] == 'accepted', review
        assert review['raw'] == wrong and review['producer'] == origin_producer
        assert review['effective_raw'] == review['decision'] == decision and review['effective_producer'] == producer
        assert review['claim'] == original and review['repair_binding'] == claim['binding']
        state = dispatch.status(db, 'v')
        assert all(state['tasks'][key]['state'] == 'stopped' for key in decision['affected_task_ids'])
        assert state['tasks'][ids['custodian']] == state_before['tasks'][ids['custodian']]
        assert state['tasks'][ids['challenge']] == state_before['tasks'][ids['challenge']]
        assert rejection.replay(db, 'v', 'primary', source['request_binding']) == primary_family
        applied, = [row for row in dispatch._history(db, 'v') if row['event']['op'] == 'stalled_stop']
        assert applied['event']['claim_binding'] == original['binding']
        assert applied['event']['repair_binding'] == claim['binding'] and applied['event']['producer'] == producer
        assert review['application'] == dict(kind='stalled_stop', binding=applied['binding'])
        assert dispatch.stop_stalled(db, 'v', original, decision, producer) == applied['binding']
        assert stalled.receive_repair(db, 'v', source, packet=claim, raw=decision, producer=producer)['application'] == review['application']
        assert dispatch.status(db, 'v')['head'] == state['head']
        with pytest.raises(ValueError, match='accepted|effective'):
            dispatch.stop_stalled(db, 'v', original, decision, origin_producer)
        dispatch.collect(db, 'v', ids['challenge'], binding=in_flight['binding'], reply=sample_reply('challenge', quote='Synthetic catalogue'))
        evidence = summary.preview(db, 'v')
        assert evidence['stalled_reviews'] == [dict(source=source, claim_binding=original['binding'], repair_binding=claim['binding'],
            decision=decision, producer=producer, application=review['application'])]
        assert 'LOCAL_BAD_LEAD_TARGET' not in str(evidence) and 'LOCAL_REJECTED_LEAD_REASON' not in str(evidence)


def test_repaired_stop_accepted_effective_decision_and_application_rollback_together(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, original, origin_producer, decision, _, _, wrong, claim, producer, _ = repair_claim(db)
        before = dispatch.status(db, 'v')
        saved_stop = dispatch.stop_stalled

        def interrupt(*args, **kwargs):
            saved_stop(*args, **kwargs)
            raise RuntimeError('Controlled interruption after actual repaired stalled_stop before application')

        monkeypatch.setattr(dispatch, 'stop_stalled', interrupt)
        with pytest.raises(RuntimeError):
            stalled.receive_repair(db, 'v', source, packet=claim, raw=decision, producer=producer)
        assert dispatch.status(db, 'v') == before
        record = stalled.replay(db, 'v', source)
        assert record['status'] == 'rejected' and record['raw'] == wrong and record['producer'] == origin_producer
        assert record['repair_binding'] is None and record['application'] is None
        assert rejection.replay(db, 'v', 'stalled_review', original['binding'])['status'] == 'claimed'


@pytest.mark.parametrize('changed', ['repair_binding', 'effective_producer', 'effective_raw', 'application'])
def test_summary_requires_exact_repaired_producer_claim_and_actual_stop_application(tmp_path, monkeypatch, changed):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        stalled, source, original, origin_producer, decision, in_flight, _, _, claim, producer, ids = repair_claim(db)
        stalled.receive_repair(db, 'v', source, packet=claim, raw=decision, producer=producer)
        dispatch.collect(db, 'v', ids['challenge'], binding=in_flight['binding'], reply=sample_reply('challenge', quote='Synthetic catalogue'))
        saved_replay = stalled.replay

        def tampered(*args, **kwargs):
            record = deepcopy(saved_replay(*args, **kwargs))
            if changed == 'repair_binding':
                record[changed] = original['binding']
            elif changed == 'effective_producer':
                record[changed] = origin_producer
            elif changed == 'effective_raw':
                record[changed] = dict(decision, reason='Not the actual accepted new receipt')
            else:
                record[changed] = dict(kind='stalled_stop', binding='f' * 64)
            return record

        monkeypatch.setattr(stalled, 'replay', tampered)
        with pytest.raises(ValueError, match='stalled'):
            summary.preview(db, 'v')
