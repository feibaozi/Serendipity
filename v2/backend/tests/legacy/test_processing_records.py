from datetime import datetime, timezone
import json
import pytest

from app.news_policy.processing_records import list_processing_records, get_processing_record
from app.news_policy.daily import run_daily_news
from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder


def process(configured, tmp_path, status='related'):
    conn,_=configured
    def model(task):
        ids=list(task['packet']['objects'])
        return {'raw':json.dumps({'groups':[{'direction':d,'path':'Cause -> effect','condition':'If applicable','objects':ids}
            for d in ('positive','negative')] if status=='related' else [],
            'unknown':ids if status=='unknown' else [],'excluded':ids if status=='excluded' else []})}
    run_daily_news(conn,source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive',
        executors=executors(navigation=model),tagger=lambda _:[],encoder=Encoder(),
        news_ids=[conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]])
    return conn


@pytest.mark.parametrize('status',['related','unknown','excluded'])
def test_records_and_detail_use_native_navigation_readonly(configured,tmp_path,status):
    conn=process(configured,tmp_path,status)
    before=conn.total_changes
    records=list_processing_records(conn)
    row=records['records'][0]
    assert row['target_count']==row['navigation_succeeded']==1
    assert row[status+'_count']==1 and row['consumption_status']=='complete'
    assert 'reading_succeeded' not in row and 'admitted_count' not in row
    detail=get_processing_record(conn,row['run_key'])
    assert detail['objects'][0]['status']==status
    assert len(detail['objects'][0]['groups'])==(2 if status=='related' else 0)
    assert 'readings' not in detail and conn.total_changes==before
    assert conn.execute('SELECT count(*) FROM news_standard_reading_v2').fetchone()[0]==0


def test_filters_pagination_unknown_and_source_validation(configured,tmp_path):
    conn=process(configured,tmp_path)
    assert list_processing_records(conn,published_date='2026-09-01')['total']==1
    assert list_processing_records(conn,published_date='2026-09-02')['total']==0
    assert list_processing_records(conn,source_id="' OR 1=1 --")['total']==0
    assert not list_processing_records(conn,offset=1)['records']
    assert get_processing_record(conn,'missing') is None
    with pytest.raises(ValueError): list_processing_records(conn,published_date='invalid')
    key=list_processing_records(conn)['records'][0]['run_key']
    conn.execute("UPDATE news_policy_raw_v2 SET summary='tampered'")
    conn.commit()
    changed=get_processing_record(conn,key)
    assert changed['source_changed'] and changed['news']['summary']=='tampered'
    assert changed['objects']==[]
