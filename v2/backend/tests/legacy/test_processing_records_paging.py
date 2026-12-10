"""Projection-only regression: no news runner or model executors."""
import json
import sqlite3
from app.news_policy import processing_records as records


def test_key_page_preserves_order_filters_and_pair_counts(monkeypatch):
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE news_screening_run_v2(run_key,news_id,status,updated_at,result_json);
    CREATE TABLE news_policy_raw_v2(news_id,title,source_id,published_at);
    CREATE TABLE news_navigation_pair_v2(news_id,object_id,job_id);
    CREATE TABLE news_navigation_job_v2(job_id,status);''')
    for key,source in [('b','s'),('a','s'),('c','other')]:
        c.execute('INSERT INTO news_screening_run_v2 VALUES (?,?,?,?,?)',(key,key,'complete',1,json.dumps({'reading_jobs':[{'object_id':'x'},{'object_id':'x'},{'object_id':'y'}]})))
        c.execute('INSERT INTO news_policy_raw_v2 VALUES (?,?,?,?)',(key,key,source,'2026-09-01T12:00:00+08:00'))
        c.execute('INSERT INTO news_navigation_pair_v2 VALUES (?,?,?)',(key,'x','ok'))
        c.execute('INSERT INTO news_navigation_pair_v2 VALUES (?,?,?)',(key,'y','failed'))
        c.execute('INSERT INTO news_navigation_pair_v2 VALUES (?,?,?)',(key,'outside','ok'))
    c.execute("INSERT INTO news_navigation_job_v2 VALUES ('ok','succeeded')")
    c.execute("INSERT INTO news_navigation_job_v2 VALUES ('failed','failed')")
    monkeypatch.setattr(records,'get_receipt',lambda *_:None)
    c.execute('PRAGMA query_only=ON')
    result=records.list_processing_records(c,source_id='s',limit=1,offset=1)
    assert result['total']==2 and result['records'][0]['run_key']=='b'
    assert result['records'][0]['target_count']==3
    assert result['records'][0]['navigation_succeeded']==1
    assert 'navigation_result_json' not in result['records'][0]
    assert records.list_processing_records(c,published_date='2026-09-02')['records']==[]
    assert records.list_processing_records(c,offset=3)['records']==[]
    assert records.list_processing_records(c,source_id="' OR 1=1 --")['total']==0
    c.close()
