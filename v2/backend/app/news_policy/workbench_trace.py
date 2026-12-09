"""Projection of persisted history only; no execution, repair or inferred replay."""
import json
from collections import Counter
from datetime import datetime, timezone

from app.news_policy.screening_store import get_run
from app.news_policy.traversal import digest


def attempts(raw):
    # Deliberately omit raw answers, prompts, account identifiers and error bodies.
    return [{k: row.get(k) for k in ('status', 'started_at', 'finished_at')}
            for row in json.loads(raw or '[]')]


def stage(key, title, status='not_recorded', created_at=None, decided_at=None, counts=None, note=''):
    return dict(key=key, title=title, status=status, created_at=created_at,
                decided_at=decided_at, counts=counts or {}, note=note)


def read_trace(conn, run_key, offset=0, limit=30):
    run = get_run(conn, run_key)
    if run is None:
        raise LookupError('processing_record_not_found')
    if digest(run['input']) != run_key:
        raise ValueError('screening_scope_changed')
    network, result = run['input']['network'], run['result'] or {}
    news_id = run['news_id']
    news = conn.execute('SELECT title,published_at,fetched_at FROM news_policy_raw_v2 WHERE news_id=?', (news_id,)).fetchone()
    stages = [stage('ingest', '采集与入库', 'retained' if news else 'not_recorded',
                    counts={'articles': 1 if news else 0}, note='仅有原文保留及抓取时间；抓取重试、去重过程未投影。')]
    source = conn.execute('SELECT status,created_at,decided_at,history_json,material_json FROM news_event_profile_v2 WHERE news_id=?', (news_id,)).fetchone()
    source_attempts = []
    if source:
        from app.news_policy.event_profile import traversal_source
        matches = traversal_source(json.loads(source['material_json'])) == network['source']
        if matches:
            source_attempts = attempts(source['history_json'])
            stages.append(stage('source', '新闻首次解析', source['status'], source['created_at'], source['decided_at'],
                                {'events': len(network['events']), 'attempt_records': len(source_attempts)}))
        else:
            stages.append(stage('source', '新闻首次解析', 'scope_mismatch', note='现存解析与本范围原文不一致，未混用。'))
    else:
        stages.append(stage('source', '新闻首次解析'))
    recall = run['input']['recall']
    stages.append(stage('recall', '多通道召回', recall.get('retrieval_status', 'not_recorded'),
                        counts={'entry_objects': len(set(recall.get('entry_ids', [])))}, note='冻结召回快照；独立起止时间未记录。'))
    keys = sorted(set(result.get('task_keys', [])))
    rows = conn.execute('''SELECT t.task_key,t.status,t.created_at,t.decided_at,t.history_json,t.output_json,
        json_extract(t.payload_json,'$.operation') AS operation,
        json_extract(t.payload_json,'$.event.event_id') AS event_id,
        json_extract(t.payload_json,'$.edge.kind') AS edge_kind,
        json_extract(t.payload_json,'$.edge.id') AS edge_id,
        json_extract(t.payload_json,'$.edge.source') AS source_id,
        json_extract(t.payload_json,'$.target_id') AS target_id
        FROM news_screening_task_v2 t JOIN json_each(?) k ON t.task_key=k.value
        WHERE t.news_id=? ORDER BY t.created_at,t.task_key''', (json.dumps(keys), news_id)).fetchall()
    tasks = []
    for row in rows:
        item = dict(row)
        item['attempts'] = attempts(item.pop('history_json'))
        output = json.loads(item.pop('output_json') or '{}')
        item['decision'] = output.get('decision')
        item['predates_scope'] = item['decided_at'] is not None and item['decided_at'] < run['created_at']
        for role in ('source', 'target'):
            profile = network['profiles'].get(item[role+'_id'])
            item[role+'_name'] = profile['identity']['name'] if profile else None
        tasks.append(item)
    stages.append(stage('screening', '筛选与传播', run['status'], run['created_at'], run.get('completed_at'),
                        {'declared_tasks': len(keys), 'task_records': len(tasks),
                         'successful_tasks': sum(t['status']=='success' for t in tasks),
                         'candidate_objects': len(set(result.get('candidates', [])))},
                        '范围状态来自冻结结果；任务表为现存回执，不据此推造传播轮次。'))
    # Count packets once, not once per logical judgment. Mixed-scope packets are not allocated.
    packet_count, mixed_packets = 0, 0
    key_set = set(keys)
    for call in conn.execute('SELECT input_json FROM news_screening_call_v2 WHERE news_id=?', (news_id,)):
        call_keys = set(json.loads(call['input_json']).get('task_keys', []))
        if call_keys and call_keys <= key_set:
            packet_count += 1
        elif call_keys & key_set:
            mixed_packets += 1
    candidates = sorted(set(result.get('candidates', [])))
    pairs = conn.execute('''SELECT p.object_id,j.status,j.job_id FROM news_navigation_pair_v2 p JOIN news_navigation_job_v2 j USING(job_id)
        JOIN json_each(?) c ON p.object_id=c.value WHERE p.news_id=? AND j.source_hash=?''',
                         (json.dumps(candidates), news_id, digest(network['source']))).fetchall()
    referenced_jobs = {row['job_id'] for row in pairs}
    jobs = []
    for row in conn.execute('SELECT job_id,run_key,status,created_at,decided_at,attempts_json,bindings_json,source_hash FROM news_navigation_job_v2 WHERE news_id=? ORDER BY created_at,job_id', (news_id,)):
        if row['source_hash'] != digest(network['source']):
            continue
        bindings = json.loads(row['bindings_json'])
        ids = {b['object_id'] for b in bindings.values()}
        if row['run_key'] != run_key and row['job_id'] not in referenced_jobs:
            continue
        jobs.append(dict(job_id=row['job_id'], status=row['status'], created_at=row['created_at'],
                         decided_at=row['decided_at'], source_run_key=row['run_key'],
                         referenced_from_other_scope=row['run_key'] != run_key,
                         object_count=len(ids.intersection(candidates)),
                         attempt_records=len(json.loads(row['attempts_json'] or '[]'))))
    pair_counts = Counter()
    for row in pairs:
        pair_counts[row['status']] += 1
    nav_status = ('not_required' if not candidates and run['status'] in ('complete','no_entry') else
                  'succeeded' if candidates and pair_counts['succeeded'] == len(candidates) else 'pending' if jobs else 'not_recorded')
    stages.append(stage('navigation', '轻量解读', nav_status,
                        counts={'candidate_objects':len(candidates),'successful_objects':pair_counts['succeeded'], 'job_records':len(jobs)},
                        note='一个任务可覆盖多个对象；跨范围回执引用不计为本轮新增模型请求。'))
    receipts = []
    for row in conn.execute('SELECT receipt_id,status,created_at,result_json FROM news_screening_consumption_v2 WHERE run_key=? ORDER BY receipt_id', (run_key,)):
        body = json.loads(row['result_json'])
        receipts.append(dict(receipt_id=row['receipt_id'], status=row['status'], created_at=row['created_at'],
                             reason=body.get('reason'), object_counts=dict(Counter(o['status'] for o in body.get('objects', []))),
                             objects=[{k: o.get(k) for k in ('object_id','status','job_id','decided_at')} for o in body.get('objects', [])]))
    last = receipts[-1] if receipts else None
    stages.append(stage('consumption', '对象消费', last['status'] if last else 'not_recorded',
                        decided_at=last['created_at'] if last else None,
                        counts={'receipt_records':len(receipts)}, note='仅显示已保存消费回执，不在读取时重新物化。'))
    shared = read_shared(conn, run)
    return dict(run_key=run_key, news_id=news_id, news=dict(news) if news else None,
                observed_at=datetime.now(timezone.utc).isoformat(), stages=stages, shared=shared,
                events=[{k: event.get(k) for k in ('event_id','claim','mode')} for event in network['events']],
                source_attempts=source_attempts, navigation_jobs=jobs, consumption_receipts=receipts,
                tasks=dict(total=len(tasks), declared=len(keys), missing=len(keys)-len(tasks), offset=offset,
                           limit=limit, items=tasks[offset:offset+limit], statuses=dict(Counter(t['status'] for t in tasks)),
                           operations=dict(Counter(t['edge_kind'] or t['operation'] for t in tasks))),
                screening_packet_records=packet_count or None, mixed_scope_packets=mixed_packets,
                missing=['传播轮次及精确先后未记录','排队时长、完整调用用量未聚合','抓取与入库去重尝试未记录'],
                writes_performed=False)


def read_shared(conn, run):
    # A news id alone is insufficient to attach a different routing/catalog scope.
    routes = []
    for row in conn.execute('SELECT route_key,input_json FROM news_routing_scope_v2 WHERE news_id=? ORDER BY created_at DESC', (run['news_id'],)):
        scope = json.loads(row['input_json'])
        if scope.get('targeted_run_key') == run['run_key'] and digest(scope) == row['route_key']:
            routes.append(scope)
    if len(routes) != 1:
        return dict(status='not_recorded', note='未找到唯一可核实的同范围共享分支。', drivers=[], attempts=[])
    scope = routes[0]
    eligibility = conn.execute('SELECT * FROM news_driver_eligibility_v2 WHERE news_id=? AND input_hash=?',
                               (run['news_id'], scope.get('eligibility_input_hash'))).fetchone()
    if not eligibility:
        return dict(status='not_recorded',note='同范围资格回执未记录。',drivers=[],attempts=[])
    selected = [d['driver_key'] for d in json.loads(eligibility['answer_json'] or '{}').get('decisions', []) if d['decision']=='include']
    drivers = []
    for key in selected:
        row = conn.execute('SELECT * FROM market_driver_reading_v2 WHERE news_id=? AND driver_object_id=?',
                           (run['news_id'], scope['driver_ids'].get(key))).fetchone()
        valid = False
        if row:
            news = json.loads(row['input_json'])['news']
            source = run['input']['network']['source']
            valid = all(news.get(k) == source.get(k) for k in ('news_id','published_at','spans'))
        drivers.append(dict(driver_key=key,status=row['status'] if valid else 'not_recorded',
                            decided_at=row['decided_at'] if valid else None,
                            attempts=attempts(row['history_json']) if valid else []))
    return dict(status=eligibility['status'], note='并行共享分支；资格通过不等于共享解释已完成。',
                created_at=eligibility['created_at'],decided_at=eligibility['decided_at'],
                drivers=drivers,attempts=attempts(eligibility['history_json']))
