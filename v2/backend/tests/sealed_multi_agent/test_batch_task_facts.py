"""Task3 fixed synthetic execution facts; no provider or source reads."""
import json
import sqlite3
from copy import deepcopy

import pytest

from app.research_lab import library_batch as batch, specialist_rounds, team_dispatch
from app.research_lab.planning import seal
from app.research_lab.team_task_data_facts import initialize, task_data_facts
from test_library_metadata_tools import initial_owner, lead_start, env, prepare_data


def start(db, task='data-a', identity='batch-a', version='review-a', project='project-a', part_count=1):
    specialist_rounds.initialize(db)
    initialize(db)
    return batch.start(db, context=dict(scope=dict(project=project, review_version=version),
        action=dict(task_id=task)), parent_request_binding=seal(identity), source_identity={'private': 'SOURCE_CANARY'},
        spec=batch.Batch.model_validate(dict(op='library_batch', source=dict(candidate_id='library_'+'a'*64,
            symbol_field='symbol', date_field='date', fields=['value']),
            parts=[dict(label=str(i), symbols=['OBJECT_CANARY'+str(i)], start='2026-01-01', end='2026-01-02') for i in range(part_count)],
            adoption=dict(min_rows=1, max_duplicate_keys=0, max_nulls={'value': 0}, reason='Synthetic selection.'),
            on_empty='skip', on_partial='pause', on_condition='skip', on_error='continue')))


def test_current_batches_and_exact_submission_freeze():
    from app.research_lab.team_task_data_facts import submitted_batches
    from app.research_lab.owner_review_opinion_projection import _summary_item
    from app.research_lab.peer_material_wire_projection import assignment, _dependency
    from app.research_lab.role_opinion_projection import _opinion
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        one=start(db)
        start(db, identity='second-version')
        start(db, task='data-b', identity='other-task')
        facts=task_data_facts(db, 'review-a', 'data-a')
        assert len(facts['batches']) == 2
        assert all(x['counts']==dict(qualified=0,registered=0,inspected=0,adopted=0) for x in facts['batches'])
        assert assignment(dict(task_note_version=None,progress_binding=None,data_batch_facts=facts['batches']), 'data')['data_batch_facts']==facts['batches']
        team_dispatch._append(db,'review-a',[],dict(op='collect',task_id='data-a',role='data',work_id='work-a'))
        old=submitted_batches(team_dispatch._history(db,'review-a'))['work-a']
        action=batch.next_action(db,one)
        batch.record_result(db,one,action,dict(status='available',scan_complete=True,matching_rows=0,duplicate_key_rows=0,null_counts={'value':0}))
        assert task_data_facts(db,'review-a','data-a')['batches'][0]['state_hash'] != old[0]['state_hash']
        assert submitted_batches(team_dispatch._history(db,'review-a'))['work-a']==old
        item=dict(task_id='data-a',role='data',kind='primary',state='returned',work_id='work-a',data_batch_facts=old)
        assert _summary_item(item)['data_batch_facts']==old
        ref='tool:'+seal('public-parent')
        parent=dict(role='data',kind='primary',work_id='work-a',reply=dict(observed='Synthetic judgment.',refs=[ref],limits=[]),data_batch_facts=old)
        assert _dependency('data-a',parent)['data_batch_facts']==old
        assert _opinion('data-a',parent,{ref:'Public synthetic parent result.'})['opinion']['data_batch_facts']==old
        for altered in (dict(parent,role='method'),dict(parent,work_id=None)):
            with pytest.raises(ValueError):_dependency('data-a',altered)
        with pytest.raises(ValueError):_dependency('another-task',parent)
        with pytest.raises(ValueError):assignment(dict(task_note_version=None,data_batch_facts=old),'method')
        assert 'CANARY' not in json.dumps(old)


def test_batch_summary_validator_rejects_private_nested_values():
    from app.research_lab.team_task_data_facts import review_batches
    with sqlite3.connect(':memory:') as db:
        one=start(db)
        safe=batch.summary(db,one)
        assert review_batches([safe])==[safe]
        for path in ('top','part','issue','generation'):
            bad=deepcopy(safe)
            if path=='top':bad['source_path']='C:/PRIVATE_CANARY'
            elif path=='part':bad['parts'][0]['symbols']=['PRIVATE_CANARY']
            elif path=='issue':bad['parts'][0]['issue']='C:/PRIVATE_CANARY'
            else:bad['generation']=dict(phase='scan',complete=False,cursor='PRIVATE_CANARY')
            with pytest.raises(ValueError):review_batches([bad])


def test_current_batch_missing_index_requires_repair_without_initialize():
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        initialize(db)
        assert task_data_facts(db,'review-a','data-a')['batches']==[]
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='library_batches'").fetchone()
        start(db)
        db.execute('DELETE FROM library_batches')
        with pytest.raises(batch.RepairRequired):task_data_facts(db,'review-a','data-a')


def test_normal_task_note_api_reads_compact_facts_and_reports_corruption(initial_owner, monkeypatch):
    from app.api import research_lab as api
    from fastapi import HTTPException
    s=initial_owner
    task, packet=prepare_data(s)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',s['root'])
    with sqlite3.connect(s['path']) as db:
        one=start(db,task=task['task_id'],version=s['version'],project=s['project'],part_count=40)
        start(db,task='other-task',identity='other',version=s['version'],project=s['project'])
    before=list(s['calls'])
    response=api.data_task_note(s['project'],s['version'],task['task_id'])
    page=json.loads(response.body)
    facts,=page['data_facts']['batches']
    assert facts['batch_id']==one and facts['part_count']==40
    assert facts['parts_has_more'] and len(facts['parts'])==32
    print('task3_compact_api',json.dumps(dict(planned_parts=40,projected_parts=len(facts['parts']),response_bytes=len(response.body),new_provider_calls=len(s['calls'])-len(before))))
    assert page['note'] is None and 'CANARY' not in response.body.decode()
    assert page['data_facts']['counts']['adopted']==0
    assert response.headers['cache-control']=='no-store'
    assert s['calls']==before
    with sqlite3.connect(s['path']) as db:
        db.execute('DELETE FROM library_batch_status WHERE batch_id=?',(one,))
    with pytest.raises(HTTPException) as error:api.data_task_note(s['project'],s['version'],task['task_id'])
    assert error.value.status_code==409 and error.value.detail=='repair_required'
    with sqlite3.connect(s['path']) as db:
        assert task_data_facts(db,s['version'],'other-task')['batches'][0]['part_count']==1


@pytest.mark.parametrize('case',['empty','partial','revoked'])
def test_blocked_facts_keep_actual_stage_count_and_safe_owner_material(case):
    from app.research_lab.owner_review_opinion_projection import _material
    from app.research_lab.team_task_data_facts import review_batches
    with sqlite3.connect(':memory:') as db:
        one=start(db)
        action=batch.next_action(db,one)
        if case=='revoked':result=dict(status='rejected',code='local_research_permission_unavailable')
        else:result=dict(status='available' if case=='empty' else 'partial',scan_complete=case=='empty',matching_rows=0 if case=='empty' else 2,duplicate_key_rows=0,null_counts={'value':0})
        batch.record_result(db,one,action,result)
        summary=task_data_facts(db,'review-a','data-a')['batches'][0]
        assert summary['counts']==dict(qualified=int(case=='empty'),registered=0,inspected=0,adopted=0)
        assert summary['parts'][0]['issue']
        projected=_material('tool:'+seal(summary),json.dumps(summary))
        assert projected['state_hash']==summary['state_hash']
        assert projected['parts']==summary['parts']
        bad=deepcopy(summary);bad['parts'][0]['private_reply']={'value':'PRIVATE_CANARY'}
        with pytest.raises(ValueError):_material('tool:'+seal(bad),json.dumps(bad))
        with pytest.raises(ValueError):review_batches([dict(summary,counts=dict(summary['counts'],qualified=True))])


def test_normal_collect_freezes_batch_version_for_owner_facts(initial_owner):
    from test_team_dispatch import sample_reply
    from app.research_lab import team_dispatch_summary as summary
    from app.research_lab.team_task_data_facts import submitted_batches
    s=initial_owner
    task,packet=prepare_data(s)
    with sqlite3.connect(s['path']) as db:
        one=start(db,task=task['task_id'],version=s['version'],project=s['project'])
    raw=sample_reply('data','dataset')
    s['outputs'].append(raw)
    assert s['provider'].role('data',packet)==raw
    with sqlite3.connect(s['path']) as db:
        returned=team_dispatch.collect(db,s['version'],task['task_id'],binding=packet['binding'],reply=raw)
        work=returned['tasks'][task['task_id']]['work_id']
        frozen=submitted_batches(team_dispatch._history(db,s['version']))[work]
        action=batch.next_action(db,one)
        batch.record_result(db,one,action,dict(status='available',scan_complete=True,matching_rows=0,duplicate_key_rows=0,null_counts={'value':0}))
        item,=summary.facts(db,s['version'])['evidence']['items']
        assert item['work_id']==work and item['data_batch_facts']==frozen
        assert item['data_batch_facts'][0]['counts']['qualified']==0
        assert task_data_facts(db,s['version'],task['task_id'])['batches'][0]['counts']['qualified']==1
    assert s['calls']==['owner_work','data']


def test_current_batch_reads_do_not_grow_with_unrelated_history():
    with sqlite3.connect(':memory:') as db:
        start(db)
        reads=[]
        db.set_trace_callback(reads.append)
        before=task_data_facts(db,'review-a','data-a')
        first=[q for q in reads if q.lstrip().upper().startswith('SELECT')]
        db.set_trace_callback(None)
        for i in range(400):
            subject=['unrelated',i]
            body=dict(parent=None,decision=dict(subject=subject),event=dict(op='unrelated',private='PRIVATE_CANARY'))
            db.execute('INSERT INTO specialist_rounds VALUES(?,?,?,?)',(seal(subject),1,seal(body),json.dumps(body)))
        reads.clear()
        db.set_trace_callback(reads.append)
        assert task_data_facts(db,'review-a','data-a')==before
        assert [q for q in reads if q.lstrip().upper().startswith('SELECT')]==first
        print('task3_current_reads',json.dumps(dict(unrelated_history_added=400,selects_before=len(first),selects_after=len([q for q in reads if q.lstrip().upper().startswith('SELECT')]))))


def test_control_conflict_projection_rejects_arbitrary_error_text():
    from app.research_lab.owner_review_opinion_projection import _material
    with sqlite3.connect(':memory:') as db:
        one=start(db)
        original=batch.summary(db,one)
        conflict=dict(original,operation='library_batch_control',status='conflict',code='batch_state_changed',
            previous_status='needs_author',current_status='pending',
            reason='Review the current execution and control facts before another business decision.')
        projected=_material('tool:'+seal(conflict),json.dumps(conflict))
        assert projected['state_hash']==original['state_hash'] and projected['status']=='conflict'
        for bad in (dict(original,reason='PRIVATE_CANARY'),dict(conflict,reason='PRIVATE_CANARY')):
            with pytest.raises(ValueError):_material('tool:'+seal(bad),json.dumps(bad))
