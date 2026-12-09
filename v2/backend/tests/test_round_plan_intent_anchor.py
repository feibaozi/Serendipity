"""Fixed paid role review: formal plans preserve the confirmed intent anchor.

Engineering fixture explicitly selects an already admitted association method;
this does not demonstrate autonomous method design or any research computation.
"""
from contextlib import closing
from copy import deepcopy
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
sys.path.append(str(Path(__file__).resolve().parents[3] / '_deepagents_acceptance_deps'))

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import intent_alignment, dialogue, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner, team_summary_work
from app.research_lab.admission import ASSOCIATION
from test_research_lab_data_registration import e
from test_team_association_handoff import topic, confirmed
from test_team_lead_owner_transport import initial_owner
from test_team_lead_start_transport import lead_start as original_lead_start
from test_research_lab_flow_v2 import ask
from test_research_lab_understanding_v2 import fixture
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def lead_start(e, topic, monkeypatch):
    dataset, form = topic
    create = e.f.create
    def create_confirmed(question, *_):
        project = create(question, dataset)
        # Explicit fixture permission for synthetic metadata-only understanding.
        source = e.f._source(dataset)
        e.f.register_dataset(source.model_copy(update={'external_allowed': True}))
        with e.ws.connection(readonly=True) as db:
            import json
            facts = json.loads(db.execute('SELECT document FROM flow_v2_facts WHERE dataset_id=?', (dataset,)).fetchone()[0])
        e.f.register_data_facts(facts)
        proposal = fixture()[0]
        proposal['original_text'] = question
        proposal['population']['value'] = ['000001']
        proof = [dict(turn_id='t0', quote=question)]
        for name in ('population','signal','outcome','decision_time'):
            proposal[name]['evidence'] = proof
        proposal['narrative']['evidence'] = {key: proof for key in ('purpose','requested_mode')}
        _, result = ask(e.f, project, proposal)
        assert result['status'] == 'returned'
        e.f.register_dataset(source)
        e.f.register_data_facts(facts)
        alignment = intent_alignment.read(e.ws.root, project)
        intent_alignment.confirm(e.f, project, expected_epoch=0, **alignment['proposal'], minimum_delivery=question)
        confirmed(e.ws.root, project, form)
        return project
    monkeypatch.setattr(e.f, 'create', create_confirmed)
    return original_lead_start.__wrapped__(SimpleNamespace(ws=e.ws, f=e.f, d=dict(dataset_id=dataset)), monkeypatch)


@pytest.mark.parametrize('invalidate',['answers','source_deleted'])
def test_confirmed_intent_and_paid_role_plan_have_separate_pointers(initial_owner, e, invalidate):
    s = initial_owner
    alignment = intent_alignment.read(s['root'], s['project'])
    raw = dict(business_decision=dict(initial_answer='Check admitted scope.', minimum_delivery=s['question'], assignments=[
        dict(task_ref=role, role=role, goal='Check admitted scope.', completion_criteria='State limits.',
             refs=sorted(s['materials']), depends_on=[]) for role in ('data','method')]))
    s['outputs'].append(raw)
    actual = s['provider'].owner_work(s['packet'], transport.owner_work_ticket(s['project'],s['version'],s['packet']))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_owner_work(db,s['root'],s['project'],s['version'],s['packet'],actual)
    for role in ('data','method'):
        with closing(sqlite3.connect(s['path'])) as db, db:
            task = next(t for t in dispatch.status(db,s['version'])['tasks'].values() if t['role']==role)
            packet = dispatch.dispatch(db,s['version'],task['task_id'])
        raw = sample_reply(role,'dataset')
        if role == 'data':
            raw.update(observed='Registered footer fields support metadata admission; valid pairs have not been computed.',refs=['dataset'])
        if role == 'method':
            raw.update(disposition='design',method_id=ASSOCIATION,pilot=dict(uncertainty='Pairs uncomputed',unit='Stock day',stop='No pairs'))
        producer = None
        if role == 'method':
            import json
            s['outputs'].append(dict(content=json.dumps(raw),tool_calls=[]))
            actual, producer = rounds._run_method_sdk(s['root'],s['project'],s['version'],s['provider'],packet)
        else:
            s['outputs'].append(raw)
            actual = s['provider'].role(role,packet)
        with closing(sqlite3.connect(s['path'])) as db:
            rounds._receive_project_role(db,s['root'],s['project'],s['version'],role,packet,actual,producer=producer)
    with closing(sqlite3.connect(s['path'])) as db, db:
        db.execute('BEGIN IMMEDIATE')
        evidence = summary.preview(db,s['version'])
        episode = team_summary_work.select_episode(db,s['version'],s['project'])
        wid = owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet = owner.prepare(db,s['version'],wid)
    summary_reply = answer(evidence,'prepare_plan')
    summary.normalize(evidence,summary_reply)
    s['outputs'].append(dict(business_decision=summary_reply))
    actual = s['provider'].owner_work(packet,transport.owner_work_ticket(s['project'],s['version'],packet))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_owner_work(db,s['root'],s['project'],s['version'],packet,actual)
        db.execute('BEGIN')
        saved = summary.status(db,s['version'])
        assert saved['state']=='summarized', owner.replay(db,s['version'],wid)
    from app.research_lab import team_association_handoff as handoff
    plan = handoff.prepare_from_round(e.f,s['project'],expected_version=s['version'],expected_summary=saved['receipt'])
    assert plan['proposal_id'] != alignment['proposal']['proposal_id']
    assert plan['intent_proposal_id'] == alignment['proposal']['proposal_id']
    assert intent_alignment.read(s['root'],s['project']) == alignment
    assert rounds.context(s['root'],s['project'])[2] == s['version']
    assert dialogue.read_plan(s['root'],s['project'])['current']
    assert e.f._current_plan(s['project'])[1] == plan
    assert not plan['approved'] and not plan['execution_started']
    with e.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
    assert handoff.prepare_from_round(e.f,s['project'],expected_version=s['version'],expected_summary=saved['receipt']) == plan
    if invalidate == 'source_deleted':
        with e.ws.connection() as db:
            db.execute('DELETE FROM flow_sources WHERE dataset_id=?',(plan['dataset_id'],))
        missing = dialogue.read_plan(s['root'],s['project'])
        assert not missing['current'] and missing['reasons']==['source_missing']
        with pytest.raises((ValueError,KeyError)):
            e.f.confirm_plan(s['project'],plan['plan_hash'],expected_epoch=0)
        return
    e.f.answer(s['project'],'Use another population.',expected_epoch=0,targets=['population'])
    assert not intent_alignment.read(s['root'],s['project'])['confirmed']
    with pytest.raises(ValueError):
        e.f._current_plan(s['project'])
