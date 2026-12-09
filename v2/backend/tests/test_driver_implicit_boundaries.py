from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from app.db import connection
from app.news_policy.driver_eligibility import VERSION, ensure_eligibility
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.recall import propose_market_drivers
from app.news_policy.routing import dispatch_channels
from app.object_graph.market_drivers import load_catalog, register_catalog


SAVED=json.loads((Path(__file__).parent/'fixtures/driver_implicit_boundaries.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case',SAVED['cases'],ids=lambda case:case['name'])
def test_real_implicit_and_false_name_boundaries_replay_without_external_calls(tmp_path,monkeypatch,case):
    monkeypatch.setattr(connection,'get_v2_db_path',lambda:tmp_path/'boundary.db')
    connection.init_db()
    conn=connection.get_conn()
    try:
        article=case['article']
        keys=list(article)
        conn.execute(f'INSERT INTO news_policy_raw_v2 ({",".join(keys)},fetched_at) '
            f'VALUES ({",".join("?" for _ in keys)},?)',
            [article[k] for k in keys]+[datetime.now(timezone.utc).isoformat()])
        catalog=load_catalog()
        ids=register_catalog(conn,catalog)
        conn.commit()
        nid=article['news_id']
        source=ensure_profile(conn,news_id=nid,executor=lambda _:{'raw':case['source_raw'],'model':'saved-deepseek-flash'})
        assert source['status']=='succeeded'
        material=source['record']['material']
        hints=propose_market_drivers(material,catalog)
        assert [p['driver_key'] for p in hints['proposals']]==case['expected_name_proposals']
        assert SAVED['eligibility_version']==VERSION
        first=ensure_eligibility(conn,news_id=nid,catalog=catalog,driver_ids=ids,
            executor=lambda _:{'raw':case['eligibility_raw'],'model':'saved-deepseek-flash'})
        assert first['status']=='succeeded'
        included=[d['driver_key'] for d in first['record']['answer']['decisions'] if d['decision']=='include']
        assert included==case['expected_included_keys']
        def unexpected(_): pytest.fail('A successful frozen judgment was executed again')
        assert ensure_profile(conn,news_id=nid,executor=unexpected)==source
        assert ensure_eligibility(conn,news_id=nid,catalog=catalog,driver_ids=ids,executor=unexpected)==first

        snapshot={'news_id':nid,'published_at':material['published_at'],'source':material['source'],
            'material_kind':material['material_kind'],'spans':{k:v for k,v in material['fields'].items() if v}}
        result=dispatch_channels(conn,news=snapshot,catalog=catalog,driver_ids=ids,proposed_driver_keys=included,
            targeted=lambda:{'news_id':nid,'status':'pending','reading_jobs':[]})
        assert [r['driver_key'] for r in result['shared']['jobs']]==included
        rows=conn.execute('SELECT input_json,attempt_count FROM market_driver_reading_v2').fetchall()
        assert len(rows)==len(included)
        assert all(r['attempt_count']==0 for r in rows)
        if case['name']=='implicit_pboc':
            events=source['record']['profile']['events']
            assert events[0]['actors']==['央行'] and events[0]['mode']=='plan'
            assert any(e['mode']=='forecast' for e in events)
            packet=json.loads(rows[0]['input_json'])
            assert packet['news']['spans']==snapshot['spans']
            reason=next(d['reason'] for d in first['record']['answer']['decisions'] if d['decision']=='include')
            assert reason not in json.dumps(packet,ensure_ascii=False)
            assert '中国人民银行' not in '\n'.join(packet['news']['spans'].values())
        else:
            assert any('国庆黄金周' in s['text'] for s in material['spans'].values())
            assert not rows
    finally: conn.close()
