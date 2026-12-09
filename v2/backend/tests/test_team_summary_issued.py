"""Issued summary facts retain actual provenance independently of later changes."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as ws
from app.research_lab.planning import canonical, seal
from team_primary_fixture import current_primary
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer, complete


def test_capture_is_domain_generated_idempotent_and_keeps_preview_read_only(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        complete(db)
        before = db.total_changes
        preview = summary.preview(db, 'p')
        facts = summary.facts(db, 'p')
        assert facts == dict(phase='primary_assigned', round_state='awaiting_summary', eligible=True, evidence=preview)
        assert db.total_changes == before
        issued = summary.capture(db, 'p')
        assert set(issued['event']) == {'op','phase','round_state','eligible','evidence','provenance'}
        assert issued['event']['op'] == 'capture' and issued['event']['evidence'] == preview
        assert issued['event']['provenance']['dispatch_binding'] == preview['round_head']
        assert issued['event']['provenance']['workspace_binding'] == preview['notebook_head']
        assert summary.require_issued(db, 'p', issued['binding'], current=True) == issued
        assert summary.capture(db, 'p') == issued
        assert summary.preview(db, 'p') == preview
        scope = summary.input_scope(db, 'p', issued['binding'])
        assert scope['materials']['catalog'] == preview['materials']['catalog']
        assert set(scope['materials']) == set(scope['source_versions'])


def test_original_issued_facts_survive_a_real_root_source_new_version_but_cannot_send_fresh(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        state = complete(db)
        issued = summary.capture(db, 'p')
        original = deepcopy(issued)
        ws.correct_source(db, state['notebook'], parent=ws.view(db,state['notebook'])['head'],
            ref='catalog', value='New approved-version engineering source.', reason='actual new source version')
        db.commit()
        assert summary.require_issued(db, 'p', issued['binding']) == original
        with pytest.raises(ValueError):
            summary.require_issued(db, 'p', issued['binding'], current=True)
        assert summary.status(db, 'p')['state'] == 'stale'


@pytest.mark.parametrize('change', ['omit_task','work_reply','source_version','manifest'])
def test_a_self_hashed_capture_cannot_invent_coverage_work_or_sources(tmp_path, change):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        complete(db)
        issued = summary.capture(db, 'p')
        event = deepcopy(issued['event'])
        packet = event['evidence']
        if change == 'omit_task':
            packet['items'].pop()
        elif change == 'work_reply':
            item = next(item for item in packet['items'] if item['role']=='data')
            item['reply']['observed'] = 'Invented observation absent from the actual work.'
        elif change == 'source_version':
            item = next(item for item in packet['items'] if item['role']=='data')
            item['material_scope']['source_versions']['catalog'] = 'f'*64
        else:
            event['provenance']['records'].pop()
        body_packet = {key:value for key,value in packet.items() if key not in ('binding','authorized_to_execute')}
        packet['binding'] = seal(body_packet)
        subject = ['team_summary_evidence','p']
        rows = summary.specialist_rounds.history(db,subject)
        body = dict(parent=rows[-1]['binding'],decision=dict(subject=subject),event=event)
        forged = seal(body)
        db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),len(rows)+1,forged,canonical(body)))
        db.commit()
        with pytest.raises(ValueError):
            summary.require_issued(db,'p',forged)


def test_owner_facts_can_capture_a_real_pending_task_without_finalization_permission(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        raw = dict(initial_answer='核对两项同题目录边界。',minimum_delivery='有据范围和缺口。',assignments=[
            dict(task_ref=ref,role='data',goal='核目录声明。',completion_criteria='保留出处。',refs=['catalog'],depends_on=[])
            for ref in ('one','two')])
        setup = current_primary(db,'v',question='银行与科技盘中联动：核目录范围。',materials={'catalog':'Synthetic catalogue.'},decision=raw)
        one,two = setup['task_ids'].values()
        first = dispatch.dispatch(db,'v',one)
        dispatch.collect(db,'v',one,binding=first['binding'],reply=sample_reply('data'))
        dispatch.dispatch(db,'v',two)
        facts = summary.facts(db,'v')
        assert facts['round_state']=='dispatching' and not facts['eligible']
        issued = summary.capture(db,'v')
        assert not issued['event']['eligible']
        assert {item['task_id']:item['state'] for item in issued['event']['evidence']['items']} == {one:'returned',two:'dispatched'}
        assert summary.require_issued(db,'v',issued['binding'])==issued
        with pytest.raises(ValueError,match='not awaiting'):
            summary.preview(db,'v')


def test_free_role_text_equal_to_a_real_hash_never_registers_an_unrelated_claim_scope(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        setup = current_primary(db,'v',question='银行与科技盘中联动：核目录范围。',materials={'catalog':'Synthetic catalogue.'},
            decision=dict(initial_answer='核目录。',minimum_delivery='有据边界。',assignments=[dict(
                task_ref='inspect',role='data',goal='核目录范围。',completion_criteria='保留出处。',refs=['catalog'],depends_on=[])]))
        subject = ['unrelated_scope_fixture','v']
        event = dict(op='claim',packet=dict(binding='f'*64,materials={'private':'LOCAL_UNRELATED_MATERIAL'},
            source_versions={'private':'e'*64}))
        body = dict(parent=None,decision=dict(subject=subject),event=event)
        unrelated = seal(body)
        db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),1,unrelated,canonical(body)))
        task_id, = setup['task_ids'].values()
        request = dispatch.dispatch(db,'v',task_id)
        raw = sample_reply('data')
        raw['limits'][0]['text'] = unrelated  # Legal opaque role prose; never a reference field.
        dispatch.collect(db,'v',task_id,binding=request['binding'],reply=raw)
        db.commit()
        issued = summary.capture(db,'v')
        assert not any(item['binding']==unrelated for item in issued['event']['provenance']['records'])
        assert set(summary.input_scope(db,'v',issued['binding'])['materials']) == {'catalog','_question'}


def test_summary_owner_actual_helper_has_its_own_fact_snapshot_and_complete_peer_scope(tmp_path):
    from app.research_lab import team_owner_work as owner, team_summary_work as stage
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        complete(db)
        episode = stage.select_episode(db,'p','local-domain-fixture')
        work_id = owner.ensure(db,'p','local-domain-fixture',episode['stage_origin'],episode['activation'])
        asking = owner.prepare(db,'p',work_id)
        raw = dict(ask_role=dict(role='observer',question='核最低交付是否保留现有资料缺口。',
            decision_use='据回信决定汇总措辞。',refs=['catalog'],continuation=None))
        received = owner.receive(db,'p',work_id,step_binding=asking['binding'],raw=raw,
            producer=dict(slot='owner_work',ticket=owner.ticket(asking),wire_hash=seal(asking)))
        assert received['state']=='waiting'
        helper, = [job for job in dispatch.status(db,'p')['tasks'].values() if job['kind']=='assistance']
        before = summary.capture(db,'p')
        assert not before['event']['eligible']
        request = dispatch.dispatch(db,'p',helper['task_id'])
        reply = dict(status='supported',finding='目录只支持口径，汇总应保留覆盖未知。',refs=['catalog'])
        dispatch.collect(db,'p',helper['task_id'],binding=request['binding'],reply=reply)
        after = summary.capture(db,'p')
        assert after['event']['eligible'] and after['binding']!=before['binding']
        assert summary.require_issued(db,'p',before['binding'])==before
        assert summary.require_issued(db,'p',after['binding'])==after
        assert len(after['event']['evidence']['items'])==3
        assert len(after['event']['evidence']['peer_assistance'])==1
        scope = summary.input_scope(db,'p',after['binding'])
        ref = 'peer:'+helper['request_id']
        assert scope['materials'][ref]==canonical(reply)
        notebook = ws.view(db,dispatch.status(db,'p')['notebook'])
        assert scope['source_versions'][ref]==notebook['source_versions'][ref]
        assert set(scope['materials'])=={'catalog','_question',ref}


def test_public_status_does_not_publish_an_owner_save_without_its_actual_application(tmp_path, monkeypatch):
    from app.research_lab import team_owner_work as owner, team_summary_work as stage
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        complete(db)
        episode = stage.select_episode(db,'p','local-domain-fixture')
        work_id = owner.ensure(db,'p','local-domain-fixture',episode['stage_origin'],episode['activation'])
        packet = owner.prepare(db,'p',work_id)
        raw = dict(business_decision=answer(packet['current_business_request']['evidence']))
        original = owner.record_application
        def omit_summary_application(db, version, owner_id, *, step_binding, application):
            if owner_id == work_id and application['kind']=='business_decision':
                return owner.require_result(db,version,owner_id,step_binding)
            return original(db,version,owner_id,step_binding=step_binding,application=application)
        monkeypatch.setattr(owner,'record_application',omit_summary_application)
        owner.receive(db,'p',work_id,step_binding=packet['binding'],raw=raw,
            producer=dict(slot='owner_work',ticket=owner.ticket(packet),wire_hash=seal(packet)))
        saved = summary._saved(db,'p')
        assert saved is not None and owner.require_result(db,'p',work_id,packet['binding'])['application'] is None
        db.commit()
        with pytest.raises(ValueError,match='application'):
            summary.require_owner_summary(db,'p',saved['binding'])
        assert summary.status(db,'p')['state']!='summarized'


def test_an_inflight_snapshot_cannot_self_hash_eligible_into_permission(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        setup = current_primary(db,'v',question='银行与科技盘中联动：核目录范围。',materials={'catalog':'Synthetic catalogue.'},
            decision=dict(initial_answer='核目录。',minimum_delivery='有据边界。',assignments=[dict(
                task_ref='inspect',role='data',goal='核目录范围。',completion_criteria='保留出处。',refs=['catalog'],depends_on=[])]))
        task_id, = setup['task_ids'].values()
        dispatch.dispatch(db,'v',task_id)
        issued = summary.capture(db,'v')
        assert not issued['event']['eligible']
        event = deepcopy(issued['event'])
        event['eligible'] = True
        subject = ['team_summary_evidence','v']
        rows = summary.specialist_rounds.history(db,subject)
        body = dict(parent=rows[-1]['binding'],decision=dict(subject=subject),event=event)
        forged = seal(body)
        db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),len(rows)+1,forged,canonical(body)))
        db.commit()
        with pytest.raises(ValueError,match='eligibility'):
            summary.require_issued(db,'v',forged)


def test_issued_eligibility_cannot_erase_a_real_late_peer_message_without_an_ack(tmp_path):
    from app.research_lab import team_consultation as peer
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        setup = current_primary(db,'v',question='银行与科技盘中联动：核目录范围。',materials={'catalog':'Synthetic catalogue.'},
            decision=dict(initial_answer='核目录。',minimum_delivery='有据边界。',assignments=[dict(
                task_ref='inspect',role='data',goal='核目录范围。',completion_criteria='保留出处。',refs=['catalog'],depends_on=[])]))
        task_id, = setup['task_ids'].values()
        first = dispatch.dispatch(db,'v',task_id)
        asking = dict(role='observer',question='目录是否能支持最低交付？',decision_use='据回信核对可保留范围。',refs=['catalog'],
            continuation=dict(summary='先继续核对原目录声明。',evidence_refs=['catalog'],unresolved='同事尚未交回独立核对意见。',
                next_action='continue',approach='先区分目录声明与实际覆盖。',decision_use='决定已知范围应怎样写明。',wait_for=None))
        assistance = peer.submit_task(db,'v',first['binding'],asking)
        following = dispatch.dispatch(db,'v',task_id)
        dispatch.collect(db,'v',task_id,binding=following['binding'],reply=sample_reply('data'))
        old_work = dispatch.status(db,'v')['tasks'][task_id]['work_id']
        helper = dispatch.dispatch(db,'v',assistance['task_id'])
        dispatch.collect(db,'v',assistance['task_id'],binding=helper['binding'],
            reply=dict(status='supported',finding='目录存在只支持口径，实际覆盖仍需材料。',refs=['catalog']))
        actual_pending = dispatch.pending_peer_updates(db,'v')
        assert len(actual_pending)==1 and actual_pending[0]['old_work_id']==old_work
        issued = summary.capture(db,'v')
        assert issued['event']['evidence']['pending_peer_updates']==actual_pending and not issued['event']['eligible']
        event = deepcopy(issued['event'])
        event['eligible'] = True
        event['evidence']['pending_peer_updates'] = []
        event['evidence']['items'][0]['peer_review_pending'] = {}
        packet = event['evidence']
        packet['binding'] = seal({key:value for key,value in packet.items() if key not in ('binding','authorized_to_execute')})
        subject = ['team_summary_evidence','v']
        rows = summary.specialist_rounds.history(db,subject)
        body = dict(parent=rows[-1]['binding'],decision=dict(subject=subject),event=event)
        forged = seal(body)
        db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),len(rows)+1,forged,canonical(body)))
        db.commit()
        assert dispatch.pending_peer_updates(db,'v')==actual_pending
        assert summary._saved(db,'v') is None
        with pytest.raises(ValueError,match='pending|unreviewed|eligibility'):
            summary.require_issued(db,'v',forged)
