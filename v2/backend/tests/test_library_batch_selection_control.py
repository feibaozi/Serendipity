"""Task2: fixed author requests, real synthetic sources, normal role tool tickets."""
import json
import sqlite3
from copy import deepcopy
import pytest
from test_library_metadata_tools import initial_owner, metadata, lead_start, env, prepare_data
from test_library_batches import fixture_batch
from app.api import research_team_tools as tools, research_team_round as review
from app.research_lab import library_batch as b, library_qualification as q


def settle(args, raw, turn):
    for _ in range(40):
        try:return tools.accept(*args, raw, turn=turn)
        except review.RoleReceiptPending:pass
    pytest.fail('batch did not settle')


def test_author_pause_control_retry_reaches_normal_continuation(initial_owner, metadata, monkeypatch):
    s=initial_owner;spec=fixture_batch(s,metadata);spec['on_error']='pause'
    task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);assert s['provider'].role('data',packet)==raw
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    perform=tools._perform;failed=[];scans=[];scan=q._scan_file
    def once(*a,**kw):
        if a[3]['intent']['op']=='library_qualify' and not failed:
            failed.append(True);return dict(status='rejected',code='partition_unavailable')
        return perform(*a,**kw)
    monkeypatch.setattr(tools,'_perform',once)
    monkeypatch.setattr(q,'_scan_file',lambda *a,**kw:(scans.append(1),scan(*a,**kw))[1])
    paused=settle(args,raw,0)
    assert paused['status']=='needs_author' and paused['counts']['qualified']==0
    with sqlite3.connect(s['path']) as db:
        ref=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)[0]['ref']
    control=dict(tool_request=dict(op='library_batch_control',batch_ref=ref,action='resume',reason='Retry the failed synthetic part explicitly.',retry_parts=[0]))
    s['outputs'].append(control)
    assert s['provider'].tool_turn('data',packet,0,paused)==control
    from app.api.research_team_worker import _consumer_lock
    with _consumer_lock(s['root'],'team-tool-action-'+paused['batch_id']+'.sqlite') as acquired:
        assert acquired
        with pytest.raises(review.RoleReceiptPending):tools.accept(*args,control,turn=1)
        assert scans==[],'resume must share the original batch consumer lock'
    done=settle(args,control,1)
    assert done['status']=='completed' and done['counts']==dict(qualified=2,registered=2,inspected=2,adopted=2),done
    assert len(scans)==2
    assert tools.accept(*args,raw,turn=0)==paused,'published parent facts remain immutable'
    with sqlite3.connect(s['path']) as db:
        part=b.part(db,paused['batch_id'],0)
        assert 'receipts' not in part and 'attempts' not in part
        assert set(part['successful_stages'])==set(b.STAGES)
        assert b.summary(db,paused['batch_id'])['counts']['adopted']==2
    assert tools.accept(*args,control,turn=1)==done
    from test_team_dispatch import sample_reply
    reply=sample_reply('data','_question',s['question']);s['outputs'].append(reply)
    assert s['provider'].tool_turn('data',packet,1,done)==reply
    calls=list(s['calls']);assert s['provider'].tool_turn('data',packet,1,done)==reply
    assert s['calls']==calls and calls.count('tool_data')==2


def test_candidate_deny_does_not_revoke_other_candidate(library):
    import shutil
    from test_library_qualification import _qualify
    from app.research_lab import library_metadata
    e,source,path,intent,scope=library
    shutil.copytree(source/'alpha',source/'beta')
    sku=json.loads((source/'beta'/'.sku.json').read_text(encoding='utf-8'));sku['sku']='beta'
    (source/'beta'/'.sku.json').write_text(json.dumps(sku),encoding='utf-8')
    dictionary=json.loads((source/'数据字典.json').read_text(encoding='utf-8'))
    second=deepcopy(dictionary['数据集'][0]);second['文件夹']='beta';second['中文名']='乙目录'
    dictionary['数据集'].append(second)
    (source/'数据字典.json').write_text(json.dumps(dictionary,ensure_ascii=False),encoding='utf-8')
    candidates={i['logical_key']:i['candidate_id'] for i in library_metadata.discover()['items']}
    q.admit(e.ws.root,source,authority_ref='fixture:two-candidate')
    q.authorize_project_reads(e.ws.root,scope,authority_ref='fixture:project-read')
    qa=_qualify(e.ws.root,intent|dict(candidate_id=candidates['alpha']),scope)
    qb=_qualify(e.ws.root,intent|dict(candidate_id=candidates['beta']),scope)
    ra=q.register(e.f,qa,scope);rb=q.register(e.f,qb,scope)
    q.admit(e.ws.root,source,authority_ref='fixture:two-candidate',denied_candidates=[candidates['alpha']])
    assert e.f._source(rb['dataset_id']).research_allowed is True
    q.verify(e.ws.root,qb,scope);q.verify_registration(e.ws.root,rb,scope)
    q.verify_registered(e.ws.root,rb['dataset_id'])
    with pytest.raises((PermissionError,ValueError)):q.verify(e.ws.root,qa,scope)
    with pytest.raises((PermissionError,ValueError)):q.verify_registered(e.ws.root,ra['dataset_id'])

from test_library_qualification import library


def test_generation_uses_private_sqlite_cursor_and_exact_author_windows(initial_owner,metadata,monkeypatch):
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    from app.research_lab import library_metadata
    s=initial_owner;spec=fixture_batch(s,metadata)
    path=metadata/'alpha'/'full'/'part.parquet'
    pq.write_table(pa.Table.from_pylist([dict(symbol=x,d=day,value=2.) for x,day in [
        ('OUTSIDE','2026-01-01'),('X','2026-02-01'),('X','2026-02-01'),('Y','2026-02-01'),('Z','2026-02-02')]]),path,row_group_size=1)
    sku_path=metadata/'alpha'/'.sku.json';sku=json.loads(sku_path.read_text(encoding='utf-8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size,date_min='2026-01-01',date_max='2026-02-02')
    sku_path.write_text(json.dumps(sku),encoding='utf-8')
    spec['source']['candidate_id']=next(i['candidate_id'] for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    del spec['parts']
    spec['generation']=dict(kind='distinct_objects_in_window',start='2026-02-01',end='2026-02-01',group_size=1,order='binary_ascending',windows=[dict(start='2026-02-01',end='2026-02-01')])
    spec['adoption']['max_duplicate_keys']=1
    task,packet=prepare_data(s);raw=dict(tool_request=spec);s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    result=settle(args,raw,0)
    assert result['status']=='completed' and result['counts']['adopted']==2,result
    assert result['generation']['complete'] is True and result['generation']['rows_decoded']==5
    wire=json.dumps(result);assert 'OUTSIDE' not in wire and '"X"' not in wire and '"Y"' not in wire
    with sqlite3.connect(s['path']) as db:
        assert [r[0] for r in db.execute('SELECT object_value FROM library_batch_objects ORDER BY object_value')]==['X','Y']
        assert [p['intent']['symbols'] for p in b.parts(db,result['batch_id'])]==[['X'],['Y']]


def test_author_replace_requires_explicit_exact_full_part_reuse(initial_owner,metadata,monkeypatch):
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    original=settle(args,raw,0)
    with sqlite3.connect(s['path']) as db:ref=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)[0]['ref']
    replacement=deepcopy(spec);replacement['adoption']['reason']='Reuse only the explicitly selected exact synthetic scope.'
    control=dict(tool_request=dict(op='library_batch_control',batch_ref=ref,action='replace',reason='Replace this batch with explicit verified reuse.',replacement=replacement,
        reuse_parts=[dict(batch_ref=ref,ordinal=i,target_ordinal=i) for i in range(2)]))
    s['outputs'].append(control);assert s['provider'].tool_turn('data',packet,0,original)==control
    monkeypatch.setattr(q,'_scan_file',lambda *a,**kw:pytest.fail('explicit reusable whole parts must not decode again'))
    done=settle(args,control,1)
    assert done['status']=='completed' and done['counts']['adopted']==2,done
    assert all(p['reused'] for p in done['parts']) and done['batch_id']!=original['batch_id']
    with sqlite3.connect(s['path']) as db:
        assert b.plan(db,original['batch_id'])['control']=='replaced'
    assert tools.accept(*args,raw,turn=0)==original


def test_pending_operator_http_control_cas_and_original_action_reconciliation(initial_owner,metadata):
    import asyncio
    import httpx
    from app.main import create_app
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    with sqlite3.connect(s['path']) as db:batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0]
    async def run():
        app=create_app();base=f'/api/v2/research-lab/projects/{s["project"]}/team-review/library-batches/{batch_id}'
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            state=await client.get(base);assert state.status_code==200,state.text
            body=dict(review_version=s['version'],task_id=task['task_id'],expected_version=state.json()['version'],state_hash=state.json()['state_hash'],request_id='fixed-pause',action='pause',reason='Pause the fixed synthetic batch.')
            stopped=await client.post(base+'/control',json=body);assert stopped.status_code==200,stopped.text
            assert stopped.json()['status']=='needs_author'
            duplicate=await client.post(base+'/control',json=body);assert duplicate.json()==stopped.json()
            assert (await client.post(base+'/control',json=body|dict(request_id='wrong-version',state_hash='0'*64))).status_code==409
            assert (await client.post(base+'/control',json=body|dict(request_id='wrong-task',task_id='unrelated'))).status_code==409
            resumed=await client.post(base+'/control',json=body|dict(request_id='fixed-resume',state_hash=stopped.json()['state_hash'],action='resume',reason='Continue the same unfinished synthetic stages.'))
            assert resumed.status_code==200,resumed.text
    asyncio.run(run())
    result=settle(args,raw,0)
    assert result['status']=='completed' and result['counts']['adopted']==2

def test_progress_uses_compact_facts_and_bounded_pages_not_stage_history(monkeypatch):
    spec=dict(op='library_batch',source=dict(candidate_id='library_'+'a'*64,symbol_field='symbol',date_field='d',fields=['value']),
        parts=[dict(label=str(i),symbols=['S'+str(i)],start='2026-02-01',end='2026-02-01') for i in range(60)],
        adoption=dict(min_rows=1,max_duplicate_keys=0,max_nulls={'value':0},reason='Explicit synthetic parts for bounded progress reads.'),on_empty='skip',on_partial='pause',on_condition='skip',on_error='continue')
    with sqlite3.connect(':memory:') as db:
        b.start(db,context=dict(scope=dict(review_version='v',project='p'),action=dict(task_id='task')),parent_request_binding='a'*64,spec=b.Batch.model_validate(spec),source_identity={})
        for _ in range(4*60):
            action=b.next_action(db,'a'*64)
            result=dict(status='available',dataset_id='dataset',scan_complete=True,matching_rows=1,duplicate_key_rows=0,null_counts={'value':0})
            b.record_result(db,'a'*64,action,result)
        monkeypatch.setattr(b,'receipt',lambda *a:pytest.fail('progress must not open historical stage payloads'))
        summary=b.summary(db,'a'*64)
        assert summary['counts']['adopted']==60 and len(summary['parts'])<=32 and summary['parts_has_more'] is True
        assert b.state_hash(db,'a'*64)==summary['state_hash']
        assert b.next_action(db,'a'*64) is None
        late=b.part(db,'a'*64,40);late['state']='paused';late['issue']='late_synthetic_failure'
        b._save_part(db,'a'*64,late,dict(op='fixed_late_issue'))
        blocked=b.summary(db,'a'*64)
        assert blocked['status']=='needs_author' and blocked['parts'][0]['ordinal']==40
        assert blocked['parts'][0]['issue']=='late_synthetic_failure'

def test_stale_parent_control_returns_fresh_source_for_next_author_decision(initial_owner,metadata):
    import getpass
    from app.api import research_library_batches as adapter
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    original=settle(args,raw,0)
    with sqlite3.connect(s['path']) as db:ref=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)[0]['ref']
    body=dict(review_version=s['version'],task_id=task['task_id'],expected_version=original['version'],state_hash=original['state_hash'],request_id='user-pause-complete',action='pause',reason='Pause before an author revision.')
    adapter.user_control(s['root'],s['project'],original['batch_id'],body,owner=getpass.getuser())
    stale=dict(tool_request=dict(op='library_batch_control',batch_ref=ref,action='resume',reason='Continue the same author batch.'))
    s['outputs'].append(stale);assert s['provider'].tool_turn('data',packet,0,original)==stale
    conflict=settle(args,stale,1)
    assert conflict['status']=='conflict' and conflict['code']=='batch_state_changed'
    with sqlite3.connect(s['path']) as db:latest=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],1)[-1]['ref']
    decide=dict(tool_request=dict(op='library_batch_control',batch_ref=latest,action='resume',reason='Continue after reviewing the updated control facts.'))
    s['outputs'].append(decide);assert s['provider'].tool_turn('data',packet,1,conflict)==decide
    done=settle(args,decide,2)
    assert done['status']=='completed' and done['counts']['adopted']==2,done

def test_stage_io_reconciliation_has_zero_new_decode_but_nonzero_verification(initial_owner,metadata,monkeypatch):
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    saved=b.record_result;crashed=[]
    def interrupt(*a,**kw):
        if not crashed:crashed.append(True);raise RuntimeError('fixed adapter commit interruption')
        return saved(*a,**kw)
    monkeypatch.setattr(b,'record_result',interrupt)
    with pytest.raises(RuntimeError):tools.accept(*args,raw,turn=0)
    result=settle(args,raw,0)
    assert result['status']=='completed'
    with sqlite3.connect(s['path']) as db:
        metrics=[json.loads(r[0])['event']['metrics'] for r in db.execute("SELECT body FROM specialist_rounds WHERE json_extract(body,'$.event.op')='batch_stage_io' ORDER BY rowid")]
    assert metrics[0]['decode_bytes']>0 and metrics[0]['decode_batches']>0
    assert metrics[1]['decode_bytes']==0 and metrics[1]['verification_bytes']>0
    assert all(m['elapsed_seconds']>=0 and m['sampled_peak_rss_bytes']>0 for m in metrics)


def test_inflight_operator_cancel_keeps_original_artifact_and_stops_unclaimed(initial_owner,metadata,monkeypatch):
    import getpass
    from app.api import research_library_batches as adapter
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    perform=tools._perform;cancelled=[]
    def during(*a,**kw):
        result=perform(*a,**kw)
        if a[3]['intent']['op']=='library_qualify' and not cancelled:
            with sqlite3.connect(s['path']) as db:
                batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0];state=b.summary(db,batch_id)
            body=dict(review_version=s['version'],task_id=task['task_id'],expected_version=state['version'],state_hash=state['state_hash'],request_id='inflight-cancel',action='cancel',reason='Cancel remaining synthetic work.')
            cancelled.append(adapter.user_control(s['root'],s['project'],batch_id,body,owner=getpass.getuser()))
        return result
    monkeypatch.setattr(tools,'_perform',during)
    result=settle(args,raw,0)
    assert result['status']=='cancelled' and result['counts']==dict(qualified=1,registered=0,inspected=0,adopted=0)
    assert cancelled[0]['status']=='pending','claimed original must first reconcile'
    with sqlite3.connect(s['path']) as db:
        first=b.part(db,result['batch_id'],0);assert first['pending'] is None
        original=b.successful_receipts(db,first)[0]['result']
        assert (q._directory(s['root'])/(original['qualification_id']+'.parquet')).is_file()
        assert b.part(db,result['batch_id'],1)['attempt_count']==0


def test_uncertain_adapter_commit_remains_original_parent_pending(initial_owner,metadata,monkeypatch):
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    record=b.record_result;failed=[]
    def uncertain(*a,**kw):
        if not failed:failed.append(True);raise OSError('fixed uncertain SQLite result commit')
        return record(*a,**kw)
    monkeypatch.setattr(b,'record_result',uncertain)
    with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    assert settle(args,raw,0)['counts']['adopted']==2


def test_policy_evidence_keeps_full_hash_receipts_and_rejects_missing_or_tampered(library):
    from test_library_qualification import _qualify
    from app.research_lab.planning import seal
    e,source,path,intent,scope=library
    q.admit(e.ws.root,source,authority_ref='fixture:original-policy')
    checked=_qualify(e.ws.root,intent,scope)
    original=json.loads((q._directory(e.ws.root)/'policy.json').read_text(encoding='utf-8'))
    assert checked['policy_ref']==seal(original),'retain original complete-policy hash format and qid'
    q.verify(e.ws.root,checked,scope)
    q.admit(e.ws.root,source,authority_ref='fixture:original-policy',denied_candidates=['library_'+'f'*64])
    assert q.verify(e.ws.root,checked,scope)['result']['qualification_id']==checked['qualification_id']
    evidence=q._policy_evidence_path(e.ws.root,checked['policy_ref'])
    content=evidence.read_text(encoding='utf-8');evidence.unlink()
    with pytest.raises(ValueError,match='policy evidence'):q.verify(e.ws.root,checked,scope)
    evidence.write_text(content.replace('original-policy','altered-policy'),encoding='utf-8')
    with pytest.raises(ValueError,match='policy evidence'):q.verify(e.ws.root,checked,scope)
    evidence.write_text(content,encoding='utf-8')
    q.admit(e.ws.root,source,authority_ref='fixture:different-authority')
    with pytest.raises((PermissionError,ValueError)):q.verify(e.ws.root,checked,scope)

def generated(spec):
    spec=deepcopy(spec);spec.pop('parts')
    spec['generation']=dict(kind='distinct_objects_in_window',start='2026-02-01',end='2026-02-01',group_size=1,order='binary_ascending',windows=[dict(start='2026-02-01',end='2026-02-01')])
    return spec


@pytest.mark.parametrize('boundary',['before_cursor_commit','after_cursor_commit'])
def test_generation_restart_only_redecodes_unfinished_group(initial_owner,metadata,monkeypatch,boundary):
    from app.research_lab import library_batch_selection as selection
    s=initial_owner;spec=generated(fixture_batch(s,metadata));task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    save=b._save_plan;failed=[]
    def interrupt(db,p,event):
        if event['op']=='generation_row_group' and not failed:
            failed.append(True);raise RuntimeError('fixed cursor commit interruption')
        return save(db,p,event)
    if boundary=='before_cursor_commit':
        monkeypatch.setattr(b,'_save_plan',interrupt)
        with pytest.raises(RuntimeError):tools.accept(*args,raw,turn=0)
    else:
        with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
        monkeypatch.setattr(selection,'_batches',lambda *a,**kw:pytest.fail('committed row group must not decode again'))
    result=settle(args,raw,0)
    assert result['counts']['adopted']==2 and result['generation']['complete']
    if boundary=='before_cursor_commit':
        assert result['generation']['repeated_row_groups']==1 and result['generation']['repeated_decode_bytes']>0
        assert result['generation']['rows_decoded']==4
    else:assert result['generation']['rows_decoded']==2
    with sqlite3.connect(s['path']) as db:
        assert db.execute('SELECT count(*) FROM library_batch_objects').fetchone()[0]==2
        assert b.plan(db,result['batch_id'])['part_count']==2


def test_revoked_candidate_blocks_only_dependent_normal_job(initial_owner,metadata):
    import shutil
    from app.research_lab import library_metadata,team_dispatch as dispatch
    from app.api import research_library_batches as adapter
    from test_team_owner_execution_boundaries import decision
    from test_team_lead_owner_transport import accept
    s=initial_owner;spec=fixture_batch(s,metadata)
    shutil.copytree(metadata/'alpha',metadata/'gamma')
    sku_path=metadata/'gamma'/'.sku.json';sku=json.loads(sku_path.read_text(encoding='utf-8'));sku['sku']='gamma';sku_path.write_text(json.dumps(sku),encoding='utf-8')
    dictionary=json.loads((metadata/'数据字典.json').read_text(encoding='utf-8'));second=deepcopy(dictionary['数据集'][0]);second['文件夹']='gamma';dictionary['数据集'].append(second)
    (metadata/'数据字典.json').write_text(json.dumps(dictionary,ensure_ascii=False),encoding='utf-8')
    candidates={i['logical_key']:i['candidate_id'] for i in library_metadata.discover()['items']}
    spec['source']['candidate_id']=candidates['alpha'];other=deepcopy(spec);other['source']['candidate_id']=candidates['gamma']
    owner=decision();owner['business_decision']['assignments'].append(dict(task_ref='independent',role='display',goal='Qualify the separate authorized candidate.',completion_criteria='Return local execution facts.',refs=['dataset'],depends_on=[],method_delivery=None))
    accept(s,s['packet'],owner)
    with sqlite3.connect(s['path']) as db,db:
        tasks=list(dispatch.status(db,s['version'])['tasks'].values())
        packets=[dispatch.dispatch(db,s['version'],t['task_id']) for t in tasks]
    for task,packet,chosen in zip(tasks,packets,[spec,other]):
        raw=dict(tool_request=chosen);s['outputs'].append(raw);s['provider'].role(task['role'],packet)
        with pytest.raises(review.RoleReceiptPending):tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
    q.admit(s['root'],metadata,authority_ref='current-goal:library-research-purpose',denied_candidates=[candidates['alpha']])
    job=dict(project_id=s['project'],review_version=s['version'],chain_id=s['chain'],round_number=1)
    for _ in range(24):
        if not adapter.advance_job_batches(s['root'],job):break
    with sqlite3.connect(s['path']) as db:
        results=[b.task_summaries(db,s['version'],t['task_id'])[0] for t in tasks]
    assert results[0]['status']=='partial' and results[0]['counts']['registered']==0,results
    assert results[1]['status']=='completed' and results[1]['counts']['adopted']==2,results


@pytest.mark.parametrize('policy',['skip','pause','stop'])
def test_generation_resource_partial_obeys_author_rule(initial_owner,metadata,monkeypatch,policy):
    from app.research_lab import catalogue_profile
    s=initial_owner;spec=generated(fixture_batch(s,metadata));spec['on_partial']=policy
    task,packet=prepare_data(s);raw=dict(tool_request=spec);s['outputs'].append(raw);s['provider'].role('data',packet)
    monkeypatch.setattr(catalogue_profile,'MAX_ROW_GROUP_BYTES',1)
    result=settle((s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1),raw,0)
    assert result['status']==('partial' if policy=='skip' else 'needs_author'),result
    assert result['part_count']==0 and result['counts']['adopted']==0
    assert result['generation']['issue']=='row_group_byte_limit'


@pytest.mark.parametrize('change',['owner','root_id_hash','purpose'])
def test_policy_stable_authority_changes_still_reject_original_receipt(library,change):
    from test_library_qualification import _qualify
    e,source,path,intent,scope=library
    checked=_qualify(e.ws.root,intent,scope)
    policy_path=q._directory(e.ws.root)/'policy.json';current=json.loads(policy_path.read_text(encoding='utf-8'))
    current[change]='changed-identity';policy_path.write_text(json.dumps(current),encoding='utf-8')
    with pytest.raises((PermissionError,ValueError)):q.verify(e.ws.root,checked,scope)

@pytest.mark.parametrize('fault',['changed_scope','denied_candidate','private_reference'])
def test_explicit_reuse_invalid_scope_or_permission_never_rescans(initial_owner,metadata,monkeypatch,fault):
    s=initial_owner;spec=fixture_batch(s,metadata);task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    original=settle(args,raw,0)
    with sqlite3.connect(s['path']) as db:
        ref=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)[0]['ref']
        private='tool:'+b.part(db,original['batch_id'],0)['successful_stages']['qualification']
    replacement=deepcopy(spec)
    if fault=='changed_scope':replacement['parts'][0]['end']='2026-02-02'
    if fault=='denied_candidate':q.admit(s['root'],metadata,authority_ref='current-goal:library-research-purpose',denied_candidates=[spec['source']['candidate_id']])
    control=dict(tool_request=dict(op='library_batch_control',batch_ref=ref,action='replace',reason='Explicitly review reuse of the selected original scope.',replacement=replacement,
        reuse_parts=[dict(batch_ref=private if fault=='private_reference' else ref,ordinal=0,target_ordinal=0)]))
    s['outputs'].append(control);assert s['provider'].tool_turn('data',packet,0,original)==control
    monkeypatch.setattr(q,'_scan_file',lambda *a,**kw:pytest.fail('failed reuse must never silently rescan'))
    denied=settle(args,control,1)
    assert denied['status']=='rejected',denied
    assert tools.accept(*args,control,turn=1)==denied,'safe rejection can be delivered/replayed without a data receipt'
    with sqlite3.connect(s['path']) as db:
        assert db.execute('SELECT count(*) FROM library_batches').fetchone()[0]==1
        assert b.plan(db,original['batch_id'])['control']=='active'


def test_generation_inflight_cancel_reconciles_private_group_before_terminal(initial_owner,metadata,monkeypatch):
    import getpass
    from app.research_lab import library_batch_selection as selection
    from app.api import research_library_batches as adapter
    s=initial_owner;spec=generated(fixture_batch(s,metadata));task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    batches=selection._batches;stopped=[]
    def during(*a,**kw):
        for chunk in batches(*a,**kw):
            yield chunk
            if not stopped:
                with sqlite3.connect(s['path']) as db:
                    batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0];state=b.summary(db,batch_id)
                body=dict(review_version=s['version'],task_id=task['task_id'],expected_version=state['version'],state_hash=state['state_hash'],request_id='generation-cancel',action='cancel',reason='Cancel after the current private bounded group.')
                stopped.append(adapter.user_control(s['root'],s['project'],batch_id,body,owner=getpass.getuser()))
    monkeypatch.setattr(selection,'_batches',during)
    result=settle(args,raw,0)
    assert stopped[0]['status']=='pending'
    assert result['status']=='cancelled' and result['part_count']==0 and result['generation']['rows_decoded']==2


def test_replacement_reconciles_claimed_old_action_without_transferring_facts():
    spec=dict(op='library_batch',source=dict(candidate_id='library_'+'a'*64,symbol_field='symbol',date_field='d',fields=['value']),
        parts=[dict(label=str(i),symbols=['S'+str(i)],start='2026-02-01',end='2026-02-01') for i in range(2)],
        adoption=dict(min_rows=1,max_duplicate_keys=0,max_nulls={'value':0},reason='Explicit synthetic replacement boundaries.'),on_empty='skip',on_partial='pause',on_condition='skip',on_error='continue')
    context=dict(scope=dict(review_version='v',project='p'),action=dict(task_id='task'))
    with sqlite3.connect(':memory:') as db:
        old=b.start(db,context=context,parent_request_binding='a'*64,spec=b.Batch.model_validate(spec),source_identity={})
        action=b.next_action(db,old)
        b.control(db,old,expected_state=b.state_hash(db,old),action='replace',reason='Fixed author replacement.',request_id='b'*64)
        new=b.start(db,context=context,parent_request_binding='b'*64,spec=b.Batch.model_validate(spec),source_identity={})
        assert b.next_action(db,old)['action_id']==action['action_id'],'only the claimed original can reconcile'
        b.record_result(db,old,action,dict(status='available',scan_complete=True,matching_rows=1,duplicate_key_rows=0,null_counts={'value':0}))
        assert b.next_action(db,old) is None
        assert b.summary(db,old)['status']=='replaced' and b.summary(db,old)['counts']['qualified']==1
        assert b.summary(db,new)['counts']['qualified']==0
        assert b.next_action(db,new)['stage']=='qualification'

def test_rejected_generation_decode_is_counted_before_byte_guard(initial_owner,metadata,monkeypatch):
    from app.research_lab import catalogue_profile
    s=initial_owner;spec=generated(fixture_batch(s,metadata));task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    monkeypatch.setattr(catalogue_profile,'MAX_BATCH_BYTES',1)
    result=settle((s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1),raw,0)
    assert result['status']=='needs_author' and result['generation']['issue']=='batch_byte_limit'
    assert result['generation']['decode_bytes']>1 and result['generation']['rows_decoded']==2
    assert result['part_count']==0
