"""Stage scope findings are deliverables, without granting plan readiness."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner, team_rejection
from test_team_dispatch_summary import complete, answer
from test_team_summary_owner_work import paid


def limitation(packet):
    data = next(i for i in packet['items'] if i['role'] == 'data')
    data['reply'].update(observed=None, refs=[], limits=[dict(kind='missing',
        text='The approved catalogue has no matching candidate.', refs=['catalog'], recheck='An authorized candidate.')])
    raw = answer(packet, 'stop_round')
    item = next(i for i in raw['items'] if i['role'] == 'data')
    item.update(delivery=dict(scope='required', status='satisfied', work_id=data['work_id']), plan_readiness='blocked')
    return raw


def test_stage_limitation_can_be_satisfied_without_an_observation(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        complete(db, roles=('data', 'method'))
        packet = summary.preview(db, 'p')
        raw = limitation(packet)
        result = summary.normalize(packet, raw)
        assert result['items'][0]['delivery']['status'] == 'satisfied'
        assert result['items'][0]['plan_readiness'] == 'blocked'
        errors = team_rejection.safe_errors(packet, raw, ValueError())
        assert not any(e['rule'] == 'delivery_requires_supporting_work' for e in errors['issues'])
        plan = answer(packet, 'prepare_plan')
        with pytest.raises(ValueError, match='requires cited data'):
            summary.normalize(packet, plan)
        for change, message in [({'outcome':'maintain'}, 'adopted supporting'),
                                ({'work_id':'wrong'}, 'exact task')]:
            bad = deepcopy(raw)
            bad['items'][0].update(change)
            with pytest.raises(ValueError, match=message):
                summary.normalize(packet, bad)


def rejected_delivery(db, monkeypatch):
    import test_team_dispatch_summary as fixture
    from app.research_lab import team_dispatch as dispatch, team_research_rounds as rounds, team_summary_work
    actual = fixture.sample_reply
    def reply(role):
        value = actual(role)
        if role == 'data':
            value.update(observed=None, refs=[], limits=[dict(kind='missing', text='No authorized matching candidate.',
                refs=['catalog'], recheck='An authorized candidate.')])
        return value
    with monkeypatch.context() as patch:
        patch.setattr(fixture, 'sample_reply', reply)
        complete(db, roles=('data',))
    publication = dispatch.require_primary_publication(db, 'p')
    current = rounds.publish(db, 'p', 'local-domain-fixture', publication['binding'])
    for row in dispatch._history(db, 'p'):
        if row['event']['op'] == 'collect':
            rounds.collect(db, 'p', 'local-domain-fixture', current['round_id'], row['event']['task_id'], row['binding'])
    selected = team_summary_work.select_episode(db, 'p', 'local-domain-fixture')
    work = owner.ensure(db, 'p', 'local-domain-fixture', selected['stage_origin'], selected['activation'])
    packet = owner.prepare(db, 'p', work)
    # Reproduce the historical platform mistake, then remove that mistake.
    raw = dict(business_decision=limitation(deepcopy(packet['current_business_request']['evidence'])))
    original = summary._checked_delivery
    def historical(*args):
        raise ValueError('satisfied delivery needs adopted supporting work')
    with monkeypatch.context() as patch:
        patch.setattr(summary, '_checked_delivery', historical)
        patch.setattr(owner, '_safe_errors', lambda *a: dict(issues=[dict(
            path=['business_decision','items',0,'delivery','status'], rule='delivery_requires_supporting_work')]))
        result = owner.receive(db, 'p', work, step_binding=packet['binding'], raw=raw, producer=paid(packet))
    assert result['state'] == 'rejected'
    monkeypatch.setattr(summary, '_checked_delivery', original)
    return work, packet, raw


def test_engineering_revalidation_preserves_paid_raw_and_retires_only_unused_successor(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        work, packet, raw = rejected_delivery(db, monkeypatch)
        successor = owner.prepare(db, 'p', work)
        before = deepcopy(owner.history(db, 'p', work))
        step = owner.revalidatable_delivery(db, 'p', owner.replay(db, 'p', work))
        assert step['packet'] == packet
        owner.revalidate_delivery(db, 'p', work, step_binding=packet['binding'], verified_raw=raw,
            unused_claim_binding=successor['binding'])
        state = owner.replay(db, 'p', work)
        assert state['state'] == 'completed'
        assert state['steps'][-1]['status'] == 'superseded'
        assert state['steps'][-2]['raw'] == raw
        assert owner.history(db, 'p', work)[:len(before)] == before
        events = [r['event'] for r in owner.history(db, 'p', work)[len(before):]]
        assert [e['op'] for e in events] == ['revalidation_claim_retired','revalidated_result','application']
        assert events[1]['engineering_rule'] == 'stage_delivery_assessment_v1'
        assert summary._saved(db, 'p')['event']['summary']['items'][0]['plan_readiness'] == 'blocked'


def test_revalidation_requires_exact_original_reply_and_current_review(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        work, packet, raw = rejected_delivery(db, monkeypatch)
        before = deepcopy(owner.history(db, 'p', work))
        with pytest.raises(ValueError, match='exact verified'):
            owner.revalidate_delivery(db, 'p', work, step_binding=packet['binding'], verified_raw={})
        assert owner.history(db, 'p', work) == before
        monkeypatch.setattr(summary, 'require_issued', lambda *a, **kw: (_ for _ in ()).throw(ValueError('stale')))
        assert owner.revalidatable_delivery(db, 'p', owner.replay(db, 'p', work)) is None


@pytest.mark.parametrize('failure', ['no_paid_reply','changed_raw','reserved_successor','wrong_producer','revoked_chain'])
def test_worker_correction_does_not_apply_without_exact_paid_current_authority(tmp_path, monkeypatch, failure):
    from app.api import research_team_worker as worker, research_role_transport as transport
    from app.research_lab import project_closure, team_transport_state
    path = tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db, db:
        work, packet, raw = rejected_delivery(db, monkeypatch)
        successor = owner.prepare(db, 'p', work)
        before = deepcopy(owner.history(db, 'p', work))
    with sqlite3.connect(tmp_path/'metadata.sqlite') as db:
        db.execute('CREATE TABLE model_grants(document TEXT)')
    row = dict(project_id='local-domain-fixture',review_version='p')
    chain = dict(chain_id='chain',owner='fixture-owner')
    monkeypatch.setattr(worker.review, 'context', lambda *a: (None,None,'p',path))
    def binding(*a):
        if failure == 'revoked_chain':
            raise ValueError('revoked')
        return chain
    monkeypatch.setattr(worker, '_binding', binding)
    class Reader:
        def __init__(self,*a): pass
        def known_owner_work(self,*a):
            return None if failure == 'no_paid_reply' else {} if failure == 'changed_raw' else raw
    monkeypatch.setattr(worker, '_Provider', Reader)
    monkeypatch.setattr(project_closure, 'require_open', lambda *a: None)
    monkeypatch.setattr(transport, '_owner_work_projection', lambda db,root,project,version,chain,packet,ticket,**kw: packet)
    monkeypatch.setattr(transport._Provider, '_messages', staticmethod(lambda p: p if failure != 'wrong_producer' else {}))
    monkeypatch.setattr(transport, '_role_ticket_unreserved', lambda *a: True)
    def classify(db,project,ticket,**kw):
        return dict(state=('known_reply' if ticket == owner.ticket(packet) else
                           'known_reply' if failure == 'reserved_successor' else 'unreserved'))
    monkeypatch.setattr(team_transport_state, 'classify', classify)
    with pytest.raises(ValueError):
        worker._recover_delivery_assessment(tmp_path,row,chain)
    with closing(sqlite3.connect(path)) as db:
        assert owner.history(db, 'p', work) == before
        assert owner.replay(db, 'p', work)['claim']['binding'] == successor['binding']
