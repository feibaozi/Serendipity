import json
import sqlite3

import pytest
from app.news_policy import workbench_trace as trace


@pytest.fixture
def fixture(monkeypatch):
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    tables = {
        'news_policy_raw_v2': 'news_id,title,published_at,fetched_at',
        'news_event_profile_v2': 'news_id,status,created_at,decided_at,history_json,material_json',
        'news_screening_task_v2': 'task_key,news_id,status,created_at,decided_at,history_json,output_json,payload_json',
        'news_screening_call_v2': 'news_id,input_json',
        'news_navigation_pair_v2': 'news_id,object_id,job_id',
        'news_navigation_job_v2': 'job_id,news_id,run_key,status,created_at,decided_at,attempts_json,bindings_json,source_hash',
        'news_screening_consumption_v2': 'receipt_id INTEGER,run_key,status,created_at,result_json',
        'news_routing_scope_v2': 'news_id,route_key,input_json,created_at',
    }
    for table, columns in tables.items():
        conn.execute(f'CREATE TABLE {table} ({columns})')
    network = {'source': {'news_id': 'n'}, 'events': [], 'profiles': {'a': {'identity': {'name': 'A'}}}}
    inputs = {'network': network, 'recall': {'entry_ids': ['a'], 'retrieval_status': 'complete'}}
    key = trace.digest(inputs)
    run = dict(run_key=key, news_id='n', input=inputs, result={'task_keys': ['t'], 'candidates': ['a']},
               status='complete', created_at=10, completed_at=20)
    monkeypatch.setattr(trace, 'get_run', lambda c, k: run)
    def insert(table, *values):
        conn.execute(f'INSERT INTO {table} VALUES ({",".join("?" for _ in values)})', values)
    insert('news_screening_task_v2', 't','n','success',1,5,
           json.dumps([{'status':'failed','started_at':1,'raw':'SECRET'}, {'status':'success','finished_at':5,'owner':'SECRET'}]),
           '{"decision":"include"}', '{"operation":"entry","event":{"event_id":"e"},"target_id":"a"}')
    yield conn, run, insert
    conn.close()


def test_missing_is_not_success_and_attempts_are_safe(fixture):
    conn, run, insert = fixture
    run['result']['task_keys'].append('missing')
    result = trace.read_trace(conn, run['run_key'])
    assert result['stages'][1]['status'] == 'not_recorded'
    assert result['shared']['status'] == 'not_recorded'
    assert result['tasks']['missing'] == 1
    assert result['tasks']['items'][0]['predates_scope'] is True
    assert len(result['tasks']['items'][0]['attempts']) == 2
    assert 'SECRET' not in json.dumps(result)
    assert trace.read_trace(conn, run['run_key'], offset=1)['tasks']['items'] == []


def test_only_referenced_navigation_jobs_and_packets_are_counted(fixture):
    conn, run, insert = fixture
    source_hash = trace.digest(run['input']['network']['source'])
    for job, status in [('referenced','succeeded'), ('unrelated','failed')]:
        insert('news_navigation_job_v2',job,'n','old',status,1,5,'[]','{"P1":{"object_id":"a"}}',source_hash)
    insert('news_navigation_pair_v2','n','a','referenced')
    insert('news_screening_call_v2','n','{"task_keys":["t"]}')
    insert('news_screening_call_v2','n','{"task_keys":["t","other"]}')
    result = trace.read_trace(conn,run['run_key'])
    assert [j['job_id'] for j in result['navigation_jobs']] == ['referenced']
    assert result['stages'][4]['status'] == 'succeeded'
    assert result['screening_packet_records'] == result['mixed_scope_packets'] == 1


def test_no_entry_and_consumption_history(fixture):
    conn, run, insert = fixture
    run['status'] = 'no_entry'
    run['result'] = {'candidates': []}
    insert('news_screening_consumption_v2',1,run['run_key'],'partial',10,'{}')
    insert('news_screening_consumption_v2',2,run['run_key'],'complete',20,'{"objects":[{"object_id":"a","status":"related","navigation_hash":"private"}]}')
    result = trace.read_trace(conn,run['run_key'])
    assert result['stages'][4]['status'] == 'not_required'
    assert result['stages'][5]['status'] == 'complete'
    assert len(result['consumption_receipts']) == 2
    assert result['consumption_receipts'][-1]['objects'][0]['status'] == 'related'
    assert 'navigation_hash' not in result['consumption_receipts'][-1]['objects'][0]


def test_changed_frozen_scope_rejected(fixture):
    conn, run, _ = fixture
    run['input']['recall']['entry_ids'].append('b')
    with pytest.raises(ValueError, match='scope_changed'):
        trace.read_trace(conn,run['run_key'])
