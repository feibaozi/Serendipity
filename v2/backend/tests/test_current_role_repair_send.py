"""Current repair sends use current facts and exact rejected receipts."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_dispatch as team, team_primary_repair as primary, team_rejection as rejection
from app.research_lab import specialist_rounds, team_workspace as ws
from app.research_lab import team_research_rounds, team_summary_work, team_owner_work, team_dispatch_summary
from app.research_lab.planning import seal, canonical
from test_library_metadata_tools import initial_owner, env, lead_start
from test_team_role_receipt_boundaries import prepare_data
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_native_repair_current_projection import native_repair


@pytest.fixture
def current_repair(initial_owner):
    s=initial_owner
    task,packet=prepare_data(s)
    bad=dict(unexpected='Original fixed invalid role response.')
    s['outputs'].append(bad)
    assert s['provider'].role('data',packet)==bad
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db,s['root'],s['project'],s['version'],'data',packet,bad)
        base=primary.base(db,s['version'],task['task_id'],project=s['project'])
        claim=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
    s.update(data_task=task,data_packet=packet,data_claim=claim)
    return s


def projection(s,claim=None):
    claim=claim or s['data_claim']
    with specialist_rounds.read_snapshot(s['path']) as db:
        return transport._role_repair_projection(db,s['root'],s['project'],s['version'],s['chain'],'data',
            claim,rejection.ticket(s['project'],claim),for_send=True)


def test_current_repair_does_not_reprove_ancestors_or_rebuild_base(current_repair,monkeypatch):
    s=current_repair
    calls=list(s['calls'])
    def forbidden(*args,**kwargs):
        raise AssertionError('current repair traversed historical assignment proofs')
    for name in ('_verify_parent_dispositions','_verify_successor_origin','_verify_peer_revision_origin',
                 '_verify_rejection_producer','_require_tool_scope'):
        monkeypatch.setattr(transport,name,forbidden)
    monkeypatch.setattr(primary,'require_base',forbidden)
    monkeypatch.setattr(team,'_history',forbidden)
    assert projection(s).packet==s['data_claim']
    assert s['calls']==calls
    changed=deepcopy(s['data_claim'])
    changed['evidence']['materials']['dataset']='Changed later input'
    with pytest.raises(ValueError):
        projection(s,changed)


@pytest.mark.parametrize('change',['stopped','claim_hold','no_progress','source'])
def test_current_repair_rejects_late_or_invalid_current_work(current_repair,change,monkeypatch):
    s=current_repair
    claim=s['data_claim']
    with closing(sqlite3.connect(s['path'])) as db, db:
        if change=='claim_hold':
            rejection.receive(db,s['version'],'primary',claim['evidence']['origin_ticket'],binding=claim['binding'],
                raw=dict(hold=True,reason='Fixed terminal claim.',reopen_when='Owner decides.'),
                producer=dict(slot='repair_data',ticket=rejection.ticket(s['project'],claim),wire_hash=seal('fixed-state')),status='hold')
        elif change=='no_progress':
            family=rejection.replay(db,s['version'],'primary',claim['evidence']['origin_ticket'])
            prior=family['rejections'][-1]
            result=rejection.receive(db,s['version'],'primary',claim['evidence']['origin_ticket'],binding=claim['binding'],
                raw=prior['raw'],errors=prior['errors'],producer=dict(slot='repair_data',
                    ticket=rejection.ticket(s['project'],claim),wire_hash=seal('fixed-state')),status='rejected')
            assert result['status']=='no_progress'
        elif change=='source':
            notebook=ws.view(db,team.status(db,s['version'])['notebook'])
            ws.correct_source(db,notebook['project'],parent=notebook['head'],ref='dataset',
                              value='Changed source',reason='Fixed current-source negative.')
        else:
            state=team.status(db,s['version'])
            # Inject only the current-state boundary; owner-stop application is covered separately.
            state['tasks'][s['data_task']['task_id']]['state']='stopped'
            monkeypatch.setattr(team,'status',lambda *args:deepcopy(state))
    with pytest.raises(ValueError):
        projection(s)


def test_current_repair_checks_only_original_and_immediate_paid_rejection(current_repair,monkeypatch):
    s=current_repair
    first_ticket=None
    last_ticket=None
    for bad in (dict(observed=None,refs=[],limits=[]),dict(observed=None,refs=['outside'],limits=[])):
        claim=s['data_claim']
        ticket=rejection.ticket(s['project'],claim)
        first_ticket=first_ticket or ticket
        last_ticket=ticket
        s['outputs'].append(bad)
        assert s['provider'].repair_role('data',claim,ticket)==bad
        producer=dict(slot='repair_data',ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
        with closing(sqlite3.connect(s['path'])) as db, db:
            primary.receive(db,s['version'],s['data_task']['task_id'],packet=claim,raw=bad,producer=producer)
            base=claim['evidence']
            family=rejection.replay(db,s['version'],'primary',base['origin_ticket'])
            assert family['status']=='rejected'
            s['data_claim']=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
    actual=transport._known_reply
    tickets=[]
    def current_receipt(root,project,slot,ticket,chain=None,**kwargs):
        assert ticket!=first_ticket,'current repair rechecked an older paid repair ancestor'
        tickets.append(ticket)
        return actual(root,project,slot,ticket,chain,**kwargs)
    monkeypatch.setattr(transport,'_known_reply',current_receipt)
    assert projection(s).packet==s['data_claim']
    assert tickets==[s['data_claim']['evidence']['origin_ticket'],last_ticket]


def test_current_repair_preserves_actual_paid_format_diagnostic(initial_owner):
    s=initial_owner
    task,packet=prepare_data(s)
    s['outputs'].append(['Actual fixed nonobject provider reply'])
    with pytest.raises(transport.RoleReplyFormatRejected) as failed:
        s['provider'].role('data',packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_role_json_format(db,s['root'],s['project'],s['version'],s['provider'],packet,failed.value)
        base=primary.base(db,s['version'],task['task_id'],project=s['project'])
        claim=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
    s['data_claim']=claim
    checked=projection(s)
    assert checked.failure['receipt_kind']=='provider_format'
    assert checked.failure['rejected_reply']['provider_format_rejection']['content_hash']==failed.value.content_hash


def test_method_sdk_parent_rejection_uses_its_actual_model_step(native_repair,monkeypatch):
    s=native_repair
    claim=s['method_claim']
    bad=dict(unexpected='Second fixed native method final with a different error.')
    native=dict(content=json.dumps(bad),tool_calls=[])
    s['outputs'].append(native)
    assert s['provider'].method_harness_call(s['method_packet'],s['method_step'],s['method_transcript'],
        s['method_schemas'],verify_workspace_result=lambda *args:None,repair_claim=claim)==native
    producer=transport.confirm_method_harness_repair_completion(s['root'],s['project'],s['version'],s['chain'],
        s['method_packet'],claim,s['method_step'],bad)
    assert producer['slot']=='repair_method_sdk'
    with closing(sqlite3.connect(s['path'])) as db, db:
        primary.receive(db,s['version'],s['method_task']['task_id'],packet=claim,raw=bad,producer=producer)
        family=rejection.replay(db,s['version'],'primary',claim['evidence']['origin_ticket'])
        assert family['status']=='rejected'
        follow=rejection.prepare(db,s['version'],'primary',claim['evidence']['origin_ticket'],
            base_request=claim['evidence'],project=s['project'])
    def forbidden(*args,**kwargs):
        raise AssertionError('SDK rejection used recursive prior-claim verification')
    monkeypatch.setattr(transport,'_verify_rejection_producer',forbidden)
    with specialist_rounds.read_snapshot(s['path']) as db:
        checked=transport._role_repair_projection(db,s['root'],s['project'],s['version'],s['chain'],'method',
            follow,rejection.ticket(s['project'],follow),for_send=True)
    assert checked.parent_rejection['producer']==producer
    with closing(sqlite3.connect(s['path'])) as db, db:
        team_research_rounds.publish(db,s['version'],s['project'],team.require_primary_publication(db,s['version'])['binding'])
    good=sample_reply('method',s['method_ref'])
    good.update(disposition='design',research_design=dict(evidence_refs=[s['method_ref']],
        steps=['Inspect the authorized synthetic context.'],output='A candidate method.',
        stop='Formal computation needs user authorization.',execution=None))
    final=dict(content=json.dumps(good),tool_calls=[])
    s['outputs'].append(final)
    transcript=s['method_transcript']+[dict(role='assistant',**native)]
    step=s['method_step']+1
    assert s['provider'].method_harness_call(s['method_packet'],step,transcript,s['method_schemas'],
        verify_workspace_result=lambda *args:None,repair_claim=follow)==final
    completed=transport.confirm_method_harness_repair_completion(s['root'],s['project'],s['version'],s['chain'],
        s['method_packet'],follow,step,good)
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_repair(db,s['root'],s['project'],s['version'],follow,good,producer=completed)
    with monkeypatch.context() as local:
        local.setattr(transport,'_role_repair_projection',forbidden)
        transport.verify_role_repair_completion(s['root'],s['project'],s['version'],s['chain'],
            s['method_task']['task_id'],s['method_packet']['binding'],good,completed)


def test_current_repair_rejects_changed_original_paid_response(current_repair):
    s=current_repair
    ticket=s['data_claim']['evidence']['origin_ticket']
    with s['workspace'].connection() as db:
        raw=db.execute('SELECT result FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0]
        result=json.loads(raw)
        result['understanding']=dict(unexpected='Changed paid response')
        result['content']=json.dumps(result['understanding'])
        db.execute('UPDATE model_receipts SET result=? WHERE request_key=?',(canonical(result),ticket))
    with pytest.raises(ValueError,match='exact paid response'):
        projection(s)


def test_original_author_repairs_and_owner_reviews_without_historical_projection(current_repair,monkeypatch):
    s=current_repair
    claim=s['data_claim']
    with closing(sqlite3.connect(s['path'])) as db, db:
        publication=team.require_primary_publication(db,s['version'])
        team_research_rounds.publish(db,s['version'],s['project'],publication['binding'])
    good=sample_reply('data','dataset')
    s['outputs'].append(good)
    ticket=rejection.ticket(s['project'],claim)
    assert s['provider'].repair_role('data',claim,ticket)==good
    producer=dict(slot='repair_data',ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_repair(db,s['root'],s['project'],s['version'],claim,good,producer=producer)
    def forbidden(*args,**kwargs):
        raise AssertionError('accepted repaired work used historical send projection')
    monkeypatch.setattr(transport,'_role_repair_projection',forbidden)
    monkeypatch.setattr(transport,'_verify_rejection_producer',forbidden)
    transport.verify_role_repair_completion(s['root'],s['project'],s['version'],s['chain'],
        s['data_task']['task_id'],s['data_packet']['binding'],good,producer)
    with closing(sqlite3.connect(s['path'])) as db, db:
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        work=team_owner_work.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        review=team_owner_work.prepare(db,s['version'],work)
    raw=dict(business_decision=answer(review['current_business_request']['evidence']))
    s['outputs'].append(raw)
    review_ticket=transport.owner_work_ticket(s['project'],s['version'],review)
    assert s['provider'].owner_work(review,review_ticket)==raw
    with closing(sqlite3.connect(s['path'])) as db, db:
        result=team_owner_work.receive(db,s['version'],work,step_binding=review['binding'],raw=raw,
            producer=dict(slot='owner_work',ticket=review_ticket,wire_hash=seal(s['provider']._messages(review))))
        assert result['state']=='completed'
        evidence=team_dispatch_summary._saved(db,s['version'])['event']['evidence']
        assert evidence['items'][0]['producer']==producer


@pytest.mark.parametrize('kind',['task_progress','ask_role','coordination_request'])
def test_repaired_action_checks_its_actual_application_without_replaying_origins(initial_owner,monkeypatch,kind):
    from app.research_lab import team_action_repair as action
    s=initial_owner
    task,packet=prepare_data(s)
    if kind=='task_progress':
        good=dict(summary='Review metadata.',evidence_refs=['dataset'],unresolved='Need source coverage.',
                  next_action='continue',wait_for=None)
        bad=dict(good,evidence_refs=['outside'])
    elif kind=='ask_role':
        good=dict(role='custodian',question='Review available context.',decision_use='Choose the next check.',
                  refs=[],continuation=None)
        bad=dict(good,refs=['outside'])
    else:
        good=dict(kind='dependency',requirement='Review next work.',impact='Need a team decision.',
                  related_task_ids=[task['task_id']],refs=['dataset'])
        bad=dict(good,related_task_ids=['outside-task'])
    original={kind:bad}
    s['outputs'].append(original)
    assert s['provider'].role('data',packet)==original
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_project_role(db,s['root'],s['project'],s['version'],'data',packet,original)
    with closing(sqlite3.connect(s['path'])) as db, db:
        base=action.base(db,s['version'],task['task_id'],project=s['project'])
        claim=rejection.prepare(db,s['version'],'task_action',base['origin_ticket'],base_request=base,project=s['project'])
    raw={kind:good}
    s['outputs'].append(raw)
    ticket=rejection.ticket(s['project'],claim)
    assert s['provider'].repair_role('data',claim,ticket)==raw
    producer=dict(slot='repair_data',ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db:
        rounds._receive_role_repair(db,s['root'],s['project'],s['version'],claim,raw,producer=producer)
    receipt=dict(task_id=task['task_id'],action_kind=kind,origin_request_binding=packet['binding'],
                 origin_ticket=base['origin_ticket'],repair_binding=claim['binding'],producer=producer)
    def forbidden(*args,**kwargs):
        raise AssertionError('applied repaired action replayed historical origins')
    monkeypatch.setattr(transport,'_role_repair_projection',forbidden)
    monkeypatch.setattr(action,'require_application',forbidden)
    monkeypatch.setattr(team,'_history',forbidden)
    transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],receipt,good)


def test_summary_gate_requires_actual_applied_review_not_pending_claim(initial_owner,monkeypatch):
    s=initial_owner
    task,packet=prepare_data(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        publication=team.require_primary_publication(db,s['version'])
        team_research_rounds.publish(db,s['version'],s['project'],publication['binding'])
    good=sample_reply('data','dataset')
    s['outputs'].append(good)
    assert s['provider'].role('data',packet)==good
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db,s['root'],s['project'],s['version'],'data',packet,good)
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        work=team_owner_work.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        review=team_owner_work.prepare(db,s['version'],work)
        sent=team.dispatch_record(db,s['version'],task['task_id'],packet['binding'])
        state=team.status(db,s['version'])
        # Isolate the review barrier from the separately tested failed-task/workspace gate.
        state['tasks'][task['task_id']]['state']='failed'
        evidence=dict(task_id=task['task_id'],request_binding=packet['binding'],kind='primary',role='data')
        assert team_dispatch_summary._saved(db,s['version']) is None
        with monkeypatch.context() as local:
            local.setattr(team.roles,'_require_current',lambda *args:None)
            transport._require_current_role_repair_state(db,s['version'],evidence,state,sent)
    raw=dict(business_decision=answer(review['current_business_request']['evidence']))
    ticket=transport.owner_work_ticket(s['project'],s['version'],review)
    s['outputs'].append(raw)
    assert s['provider'].owner_work(review,ticket)==raw
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(review)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        applied=team_owner_work.receive(db,s['version'],work,step_binding=review['binding'],raw=raw,producer=producer)
        assert applied['state']=='completed'
        saved=team_dispatch_summary._saved(db,s['version'])
        receipt=team_owner_work.require_result(db,s['version'],work,review['binding'])
        assert receipt['application']==dict(kind='business_decision',binding=saved['binding'])
        with monkeypatch.context() as local:
            local.setattr(team.roles,'_require_current',lambda *args:None)
            with pytest.raises(ValueError,match='reviewed role step'):
                transport._require_current_role_repair_state(db,s['version'],evidence,state,sent)
