from test_library_metadata_tools import initial_owner, metadata, lead_start, env, prepare_data
import json
import hashlib
import pytest
from app.api import research_team_tools as tools
from app.api import research_team_round as review
from app.research_lab import library_metadata, library_qualification as q, library_batch as b


def fixture_batch(s, metadata):
    import pyarrow as pa
    import pyarrow.parquet as pq
    folder=metadata/'alpha'/'full'
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/'part.parquet'
    pq.write_table(pa.Table.from_pylist([dict(symbol=x,d='2026-02-01',value=17.) for x in ['X','Y']]),path)
    sku_path=metadata/'alpha'/'.sku.json'
    sku=json.loads(sku_path.read_text(encoding='utf-8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size,date_min='2026-02-01',date_max='2026-02-01')
    sku_path.write_text(json.dumps(sku),encoding='utf-8')
    q.admit(s['root'],metadata,authority_ref='current-goal:library-research-purpose')
    candidate=next(i['candidate_id'] for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    return dict(op='library_batch',source=dict(candidate_id=candidate,symbol_field='symbol',date_field='d',fields=['value']),parts=[dict(label=str(i),symbols=[x],start='2026-02-01',end='2026-02-01') for i,x in enumerate(['X','Y'])],adoption=dict(min_rows=1,max_duplicate_keys=0,max_nulls={'value':0},reason='Selected explicit bounded snapshots.'),on_empty='skip',on_partial='pause',on_condition='skip',on_error='continue')


def test_explicit_batch_normal_tool_pending_and_fact_results(initial_owner,metadata,monkeypatch):
    s=initial_owner
    raw=dict(tool_request=fixture_batch(s,metadata))
    task,packet=prepare_data(s)
    s['outputs'].append(raw)
    assert s['provider'].role('data',packet)==raw
    scans=[]
    original=q._scan_file
    def scan(*a,**kw):
        scans.append(1)
        return original(*a,**kw)
    monkeypatch.setattr(q,'_scan_file',scan)
    calls=list(s['calls'])
    for _ in range(12):
        try:
            result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
        except review.RoleReceiptPending:
            continue
        break
    assert result['operation']=='library_batch'
    assert result['status']=='completed',result
    assert result['counts']==dict(qualified=2,registered=2,inspected=2,adopted=2)
    assert len(scans)==2
    assert s['calls']==calls
    assert 'symbols' not in json.dumps(result) and 'snapshot' not in json.dumps(result)
    assert tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)==result
    assert len(scans)==2

@pytest.mark.parametrize('boundary',['qualification','register','inspect'])
def test_original_child_commit_recovers_without_successful_decode_replay(initial_owner,metadata,monkeypatch,boundary):
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);assert s['provider'].role('data',packet)==raw
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    scans=[];original_scan=q._scan_file
    def scan(*a,**kw):scans.append(1);return original_scan(*a,**kw)
    monkeypatch.setattr(q,'_scan_file',scan)
    name={'qualification':'qualify','register':'register','inspect':'_catalogue_inspect'}[boundary]
    module=tools if boundary=='inspect' else q
    original=getattr(module,name);interrupted=[]
    def crash(*a,**kw):
        result=original(*a,**kw)
        if not interrupted:
            interrupted.append(result)
            raise review.RoleReceiptPending('Fixed committed child before parent index')
        return result
    monkeypatch.setattr(module,name,crash)
    for _ in range(12):
        with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
        if interrupted:break
    assert interrupted
    before=len(scans)
    monkeypatch.setattr(module,name,original)
    for _ in range(12):
        try:result=tools.accept(*args,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['status']=='completed',result
    assert len(scans)==2 and before==1
    assert len(scans)-before==1 # only the independent second part decodes
    assert s['calls'].count('data')==1


def test_changed_registration_blocks_only_its_part_and_does_not_restore_admin_facts(initial_owner,metadata,monkeypatch):
    from app.research_lab.flow_v2 import ResearchFlowV2
    from test_research_lab_dialogue_u2 import ROUTE
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    # qualification and registration of first part
    for _ in range(2):
        with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    import sqlite3
    with sqlite3.connect(s['path']) as db:
        current=json.loads(db.execute('SELECT document FROM library_batch_parts WHERE ordinal=0').fetchone()[0])
        dataset=b.receipt(db,current['successful_stages']['register'])['result']['dataset_id']
    flow=ResearchFlowV2(s['workspace'],ROUTE)
    source=flow._source(dataset)
    flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    for _ in range(12):
        try:result=tools.accept(*args,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['status']=='partial'
    assert result['counts']==dict(qualified=2,registered=2,inspected=1,adopted=1),result
    assert result['parts'][0]['status']=='blocked' and result['parts'][1]['status']=='completed'
    assert flow._source(dataset).research_allowed is False


@pytest.mark.parametrize('case',['empty','condition','partial','all_fail'])
def test_stage_facts_and_author_rules_never_claim_adoption(initial_owner,metadata,monkeypatch,case):
    s=initial_owner;spec=fixture_batch(s,metadata)
    if case=='empty':
        for i,p in enumerate(spec['parts']):p['symbols']=['ABSENT'+str(i)]
    if case=='condition':spec['adoption']['min_rows']=9
    if case=='partial':
        from app.research_lab import catalogue_profile
        monkeypatch.setattr(catalogue_profile,'MAX_ROWS',0)
    if case=='all_fail':
        def unavailable(*a,**kw):raise PermissionError('Fixed revoked candidate')
        monkeypatch.setattr(q,'qualify',unavailable)
    raw=dict(tool_request=spec);task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    for _ in range(12):
        try:result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['counts']['adopted']==0 and result['counts']['registered']==0,result
    assert result['status']==('needs_author' if case=='partial' else 'partial')
    assert all('adopt' not in p['completed_stages'] for p in result['parts'])


def test_same_batch_competing_consumers_and_wrong_task(initial_owner,metadata,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    entered,release=Event(),Event();scan=q._scan_file;calls=[]
    def held(*a,**kw):
        calls.append(1);entered.set();assert release.wait(10)
        return scan(*a,**kw)
    monkeypatch.setattr(q,'_scan_file',held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(tools.accept,*args,raw,turn=0)
        assert entered.wait(10)
        try:
            with pytest.raises(review.RoleReceiptPending,match='in progress'):tools.accept(*args,raw,turn=0)
        finally:release.set()
        with pytest.raises(review.RoleReceiptPending):future.result(timeout=10)
    wrong=list(args);wrong[3]='wrong-task'
    with pytest.raises(ValueError):tools.accept(*wrong,raw,turn=0)
    assert len(calls)==1

def test_final_batch_current_permission_and_parent_only_reference(initial_owner,metadata):
    from app.research_lab import library_batch as b,owner_review_opinion_projection as projection
    from app.research_lab.flow_v2 import ResearchFlowV2
    from test_research_lab_dialogue_u2 import ROUTE
    import sqlite3
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    for _ in range(12):
        try:result=tools.accept(*args,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert all('refs' not in part for part in result['parts'])
    with sqlite3.connect(s['path']) as db:
        assert b.task_summaries(db,s['version'],task['task_id'])==[result]
        private=b.parts(db,result['batch_id'])[0]
        registered_private=b.receipt(db,private['successful_stages']['register'])['result']
        dataset=registered_private['dataset_id']
    safe=projection._material('tool:'+'a'*64,json.dumps(result|dict(private='NEVER_SEND',parts=[p|dict(symbols=['PRIVATE_OBJECT'],source_path='C:/private') for p in result['parts']])))
    assert safe['counts']==result['counts']
    assert 'PRIVATE_OBJECT' not in json.dumps(safe) and 'C:/private' not in json.dumps(safe)
    flow=ResearchFlowV2(s['workspace'],ROUTE);source=flow._source(dataset)
    flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    tools.require_current_result(s['root'],dict(project=s['project'],review_version=s['version']),result)
    with pytest.raises(ValueError):tools.require_current_result(s['root'],dict(project=s['project'],review_version=s['version']),registered_private)
    with pytest.raises(ValueError):tools._catalogue_inspect(s['root'],dataset)


def test_missing_or_stale_current_part_index_requires_reconciliation(initial_owner,metadata):
    from app.research_lab import library_batch as b
    import sqlite3
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    with pytest.raises(review.RoleReceiptPending):tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
    with sqlite3.connect(s['path']) as db:
        batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0]
        old=db.execute("SELECT binding,body FROM specialist_rounds WHERE subject=? AND json_extract(body,'$.event.op')='part_planned' LIMIT 1",(__import__('app.research_lab.planning',fromlist=['seal']).seal(['library_batch',batch_id]),)).fetchone()
        document=json.loads(old[1])['event']['current']
        db.execute('UPDATE library_batch_parts SET document=?,binding=? WHERE ordinal=0',(json.dumps(document),old[0]))
        with pytest.raises(ValueError,match='reconciliation'):b.summary(db,batch_id)
        db.execute('DELETE FROM library_batch_parts WHERE ordinal=0')
        with pytest.raises(ValueError,match='reconciliation'):b.summary(db,batch_id)

@pytest.mark.parametrize('change',['source','schema'])
def test_frozen_source_or_schema_change_stops_remaining_stages(initial_owner,metadata,change):
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    if change=='source':
        path=metadata/'alpha'/'full'/'part.parquet'
        path.write_bytes(path.read_bytes()+b'changed')
    else:
        path=metadata/'数据字典.json'
        text=path.read_text(encoding='utf-8')
        path.write_text(text.replace('DOUBLE','VARCHAR'),encoding='utf-8')
    for _ in range(8):
        try:result=tools.accept(*args,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['status']=='partial' and result['counts']['adopted']==0 and result['counts']['registered']==0,result


def test_original_paid_transport_unknown_cannot_start_batch_or_resend(initial_owner,metadata):
    import sqlite3
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['unknown']=True
    with pytest.raises(Exception):s['provider'].role('data',packet)
    calls=list(s['calls'])
    with pytest.raises(Exception):s['provider'].role('data',packet)
    assert s['calls']==calls and calls.count('data')==1
    with sqlite3.connect(s['path']) as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='library_batches'").fetchone() is None


def test_bounded_batch_stage_keeps_same_job_scheduler_available(tmp_path,monkeypatch):
    from app.api import research_team_worker as worker,research_library_batches as adapter
    row=dict(job_id='fixture',state='queued',project_id='project',review_version='version')
    monkeypatch.setattr(worker,'_rows',lambda *a,**kw:[row])
    monkeypatch.setattr(adapter,'advance_job_batches',lambda *a,**kw:True)
    ordinary=[]
    monkeypatch.setattr(worker,'_advance',lambda *a,**kw:ordinary.append(row['job_id']))
    assert worker._consume_job(tmp_path,'fixture')
    assert ordinary==['fixture'],'a batch phase cannot suppress independent ready work in the same job'


def test_missing_batch_task_index_is_not_an_empty_task():
    import sqlite3
    from app.research_lab import library_batch as b
    spec=dict(op='library_batch',source=dict(candidate_id='library_'+'a'*64,symbol_field='symbol',date_field='d',fields=['value']),parts=[dict(label='fixed',symbols=['X'],start='2026-02-01',end='2026-02-01')],adoption=dict(min_rows=1,max_duplicate_keys=0,max_nulls={'value':0},reason='Fixed bounded source choice.'),on_empty='skip',on_partial='pause',on_condition='skip',on_error='continue')
    with sqlite3.connect(':memory:') as db:
        b.start(db,context=dict(scope=dict(review_version='v'),action=dict(task_id='task')),parent_request_binding='a'*64,spec=b.Batch.model_validate(spec),source_identity={})
        db.execute('DROP TABLE library_batches')
        with pytest.raises(ValueError,match='reconciliation'):b.task_summaries(db,'v','task')


def test_integer_date_missing_transform_returns_existing_actionable_diagnostic(initial_owner,metadata):
    import pyarrow as pa
    import pyarrow.parquet as pq
    s=initial_owner;spec=fixture_batch(s,metadata)
    path=metadata/'alpha'/'full'/'part.parquet'
    pq.write_table(pa.Table.from_pylist([dict(symbol=x,d=1769904000,value=17.) for x in ['X','Y']]),path)
    sku_path=metadata/'alpha'/'.sku.json';sku=json.loads(sku_path.read_text(encoding='utf-8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size)
    sku_path.write_text(json.dumps(sku),encoding='utf-8')
    spec['source']['candidate_id']=next(i['candidate_id'] for i in library_metadata.discover()['items'] if i['logical_key']=='alpha')
    task,packet=prepare_data(s);raw=dict(tool_request=spec)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    for _ in range(8):
        try:result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['status']=='partial' and result['counts']['adopted']==0
    assert [p['issue'] for p in result['parts']]==['timestamp_transform_required']*2,result
    assert 'C:' not in json.dumps(result) and '1769904000' not in json.dumps(result)


def test_revoked_part_history_reaches_author_normal_tool_turn_and_data_reuse_still_refuses(initial_owner,metadata):
    import sqlite3
    from app.research_lab import library_batch as b
    from app.research_lab.flow_v2 import ResearchFlowV2
    from test_research_lab_dialogue_u2 import ROUTE
    from test_team_dispatch import sample_reply
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    for _ in range(2):
        with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    with sqlite3.connect(s['path']) as db:
        batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0]
        original=b.parts(db,batch_id)[0]
        scope=b.plan(db,batch_id)['context']['scope']
        original_receipts=b.successful_receipts(db,original)
        registered=next(r['result'] for r in original_receipts if r['stage']=='register')
    flow=ResearchFlowV2(s['workspace'],ROUTE);source=flow._source(registered['dataset_id'])
    flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    for _ in range(12):
        try:result=tools.accept(*args,raw,turn=0)
        except review.RoleReceiptPending:continue
        break
    assert result['status']=='partial' and result['counts']==dict(qualified=2,registered=2,inspected=1,adopted=1)
    assert result['parts'][0]['status']=='blocked' and result['parts'][1]['status']=='completed'
    with pytest.raises(ValueError):tools.require_current_result(s['root'],scope,result|dict(counts=result['counts']|dict(adopted=999)))
    with pytest.raises(ValueError):tools.require_current_result(s['root'],scope|dict(chain='wrong-chain'),result)
    before=list(s['calls']);reply=sample_reply('data','_question',s['question'])
    s['outputs'].append(reply)
    assert s['provider'].tool_turn('data',packet,0,result)==reply
    assert s['calls']==before+['tool_data']
    wire=json.dumps(s['wires'][-1])
    assert 'source_or_registration_not_current' in wire and 'NEVER_SEND' not in wire
    with pytest.raises(ValueError):tools.require_current_result(s['root'],scope,registered)
    with pytest.raises(ValueError):tools._catalogue_inspect(s['root'],registered['dataset_id'])
    history=[dict(binding=r['binding'],event=dict(op='result',result=r['result'])) for r in original_receipts]
    with pytest.raises(ValueError):
        tools._perform(s['root'],scope,'data',dict(intent=dict(op='library_register',qualification_ref='tool:'+next(r['binding'] for r in original_receipts if r['stage']=='qualification'),reason='Use the original qualification.'),purpose='Fixed data reuse after administrative revocation'),(),{},tool_history=history)
    assert flow._source(registered['dataset_id']).research_allowed is False


def test_deleted_plan_current_row_is_explicit_and_unrelated_task_is_unchanged(initial_owner,metadata,monkeypatch):
    import sqlite3
    from app.research_lab import library_batch as b
    from app.api import research_library_batches as adapter,research_team_worker as worker
    s=initial_owner;raw=dict(tool_request=fixture_batch(s,metadata));task,packet=prepare_data(s)
    s['outputs'].append(raw);s['provider'].role('data',packet)
    args=(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1)
    with pytest.raises(review.RoleReceiptPending):tools.accept(*args,raw,turn=0)
    with sqlite3.connect(s['path']) as db:
        batch_id=db.execute('SELECT batch_id FROM library_batches').fetchone()[0]
        db.execute('DELETE FROM library_batches WHERE batch_id=?',(batch_id,))
        db.commit()
        assert b.task_summaries(db,s['version'],'unrelated-task')==[]
        with pytest.raises(ValueError,match='reconciliation'):b.task_summaries(db,s['version'],task['task_id'])
    diagnostics=[]
    monkeypatch.setattr(worker,'_record_wake_diagnostic',lambda root,job,source,error=None:diagnostics.append((source,getattr(error,'code',None))))
    job=dict(project_id=s['project'],review_version=s['version'],chain_id=s['chain'],round_number=1)
    assert adapter.advance_job_batches(s['root'],job) is False
    assert diagnostics==[('library_batch:'+batch_id,'repair_required')]
    with pytest.raises(review.RoleReceiptPending,match='repair_required'):tools.accept(*args,raw,turn=0)
    with sqlite3.connect(s['path']) as db:
        assert db.execute('SELECT count(*) FROM library_batches').fetchone()[0]==0
        subject=['role_local_tools',s['version'],'data',packet['binding']]
        assert [r['event']['op'] for r in __import__('app.research_lab.specialist_rounds',fromlist=['history']).history(db,subject)]==['request']
