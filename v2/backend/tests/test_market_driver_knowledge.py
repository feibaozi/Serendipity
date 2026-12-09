from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db.connection import get_conn
from app.knowledge.change_set_repository import register_knowledge_change_set, get_knowledge_change_set
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from test_market_driver_consumption import setup as driver_setup, payload, repository
from test_standard_knowledge_bridge import bridge as standard_bridge
from test_standard_news_daily import configured
from test_matching_network import world, subject, Encoder


def module():
    return import_module('app.knowledge.market_driver_patch')


@pytest.fixture
def shared(driver_setup, tmp_path):
    conn = get_conn()
    answer = payload()
    answer['impacts'].append({**answer['impacts'][0], 'direction':'negative',
                              'outcome':'Financing costs may rise', 'markets':['CN_A']})
    answer['limitations'] = ['No realized flow data.']
    owner = repository().claim(conn, driver_setup)
    repository().finish(conn, driver_setup, owner, raw=json.dumps(answer), model='fixture')
    row = repository().get_reading(conn, driver_setup['news']['news_id'], driver_setup['driver']['object_id'])
    root = tmp_path/'vault'
    root.mkdir()
    for name in ('index.md','log.md'):
        (root/name).write_text('# '+name+'\n', encoding='utf-8', newline='\n')
    yield conn, root, row['reading_id']+':0'
    conn.close()


def preview(shared, **changes):
    _, root, impact_id = shared
    return module().build_market_driver_patch_preview(impact_id=impact_id, vault_path=str(root), **changes)


def test_shared_preview_retains_scope_source_and_no_fabricated_standard_relations(shared):
    conn, root, impact_id = shared
    first = preview(shared)
    repeated = preview(shared, as_of=first['as_of'])
    assert first == repeated
    assert first['status']=='previewed' and first['source_kind']=='market_driver_impact'
    assert first['impact_id']==first['relation_id']==impact_id
    assert first['llm_calls']==0 and first['formal_score_impact'] is False
    assert len(first['operations'])==5
    card = next(op for op in first['operations'] if op['operation_type']=='market_driver_impact')
    assert 'Financing expectations' in card['content'] and 'No realized flow data.' in card['content']
    assert 'CN_A' in card['content'] and 'If implemented' in card['content']
    assert 'US_EQUITY' not in card['content'] and 'Financing costs' not in card['content']
    assert 'A policy statement.' in card['content'] and ':' not in card['path']
    assert len(list(root.rglob('*.md')))==2
    for table in ('evidence_relation_v2','standard_text_relation_v2'):
        assert conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==0


def test_shared_accept_reject_rollback_and_scope_protection(shared, tmp_path):
    _, root, impact_id = shared
    draft = preview(shared)
    register_knowledge_change_set(draft, str(root))
    assert get_knowledge_change_set(draft['change_set_id'])['source_kind']=='market_driver_impact'
    request = dict(impact_id=impact_id,vault_path=str(root),as_of=draft['as_of'],change_set_id=draft['change_set_id'])
    with pytest.raises(ValueError):
        module().accept_market_driver_patch(**request,confirm_write=False)
    with pytest.raises(ValueError):
        module().accept_market_driver_patch(**{**request,'impact_id':impact_id[:-1]+'1'},confirm_write=True)
    other = tmp_path/'other'
    other.mkdir()
    with pytest.raises(ValueError):
        module().accept_market_driver_patch(**{**request,'vault_path':str(other)},confirm_write=True)
    accepted = module().accept_market_driver_patch(**request,confirm_write=True)
    assert accepted['status']=='accepted'
    assert module().accept_market_driver_patch(**request,confirm_write=True)['write_performed'] is False
    rolled = rollback_knowledge_change_set(change_set_id=draft['change_set_id'],vault_path=str(root),confirm_rollback=True)
    assert rolled['status']=='rolled_back'
    assert (root/'index.md').read_text(encoding='utf-8')=='# index.md\n'


@pytest.mark.parametrize('tamper',['raw','answer','packet','time'])
def test_changed_or_unavailable_shared_reading_never_exports(shared,tamper):
    conn,root,impact_id = shared
    if tamper=='raw':
        conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed material'")
    elif tamper=='answer':
        conn.execute("UPDATE market_driver_reading_v2 SET answer_json='{}'")
    elif tamper=='packet':
        conn.execute("UPDATE market_driver_reading_v2 SET input_hash='changed'")
    else:
        conn.execute('UPDATE market_driver_reading_v2 SET decided_at=?',
                     ((datetime.now(timezone.utc)+timedelta(days=1)).timestamp(),))
    conn.commit()
    with pytest.raises(ValueError):
        preview(shared)
    assert len(list(root.rglob('*.md')))==2


def test_shared_api_preview_reject_and_existing_rollback(shared):
    from app.api.evidence import router
    _, root, impact_id = shared
    app = FastAPI()
    app.include_router(router,prefix='/api/v2')
    with TestClient(app) as client:
        body = dict(impact_id=impact_id,vault_path=str(root))
        first = client.post('/api/v2/evidence/market-driver-knowledge-patch-preview',json=body)
        assert first.status_code==200 and first.json()['ok'],first.text
        draft=first.json()['data']
        result=client.post('/api/v2/evidence/market-driver-knowledge-patch-reject',json={
            **body,'as_of':draft['as_of'],'change_set_id':draft['change_set_id']})
        assert result.json()['data']['status']=='rejected',result.text
        assert not (root/'01_Sources').exists()


def test_shared_invalid_identity_and_historical_boundary(shared):
    conn, root, impact_id=shared
    for bad in ('stdrel_'+'a'*24,impact_id+':x',impact_id[:-1]+'999','../outside'):
        with pytest.raises(ValueError):
            module().build_market_driver_patch_preview(impact_id=bad,vault_path=str(root))
    with pytest.raises(ValueError):
        preview(shared,as_of='2026-09-08')


def test_shared_page_conflict_expires_without_overwriting_human_edit(shared):
    _, root, impact_id = shared
    draft = preview(shared)
    register_knowledge_change_set(draft,str(root))
    (root/'index.md').write_text('Human edit',encoding='utf-8')
    with pytest.raises(ValueError,match='expired'):
        module().accept_market_driver_patch(impact_id=impact_id,vault_path=str(root),
            as_of=draft['as_of'],change_set_id=draft['change_set_id'],confirm_write=True)
    assert (root/'index.md').read_text(encoding='utf-8')=='Human edit'
    assert get_knowledge_change_set(draft['change_set_id'])['status']=='expired'
    assert not (root/'01_Sources').exists()


def test_shared_api_accept_then_common_rollback(shared):
    from app.api.evidence import router
    _, root, impact_id = shared
    app = FastAPI()
    app.include_router(router,prefix='/api/v2')
    with TestClient(app) as client:
        body=dict(impact_id=impact_id,vault_path=str(root))
        draft=client.post('/api/v2/evidence/market-driver-knowledge-patch-preview',json=body).json()['data']
        result=client.post('/api/v2/evidence/market-driver-knowledge-patch-accept',json={
            **body,'as_of':draft['as_of'],'change_set_id':draft['change_set_id'],'confirm_write':True}).json()
        assert result['ok'] and result['data']['status']=='accepted',result
        rolled=client.post('/api/v2/evidence/knowledge-patch-rollback',json={
            'vault_path':str(root),'change_set_id':draft['change_set_id'],'confirm_rollback':True}).json()
        assert rolled['ok'] and rolled['data']['status']=='rolled_back',rolled


def test_shared_and_object_exports_generate_identical_single_source_page(standard_bridge):
    from app.knowledge.standard_text_patch import build_standard_text_patch_preview
    from app.news_policy.event_profile import make_material
    from app.news_policy.market_drivers import make_packet
    from app.object_graph.market_drivers import load_catalog,register_catalog
    conn,root,relation_id=standard_bridge
    raw=dict(conn.execute('SELECT * FROM news_policy_raw_v2').fetchone())
    material=make_material(raw)
    catalog=load_catalog()
    ids=register_catalog(conn,catalog)
    conn.commit()
    driver=next(d for d in catalog.drivers if d.key=='pboc')
    packet=make_packet(dict(news_id=raw['news_id'],published_at=material['published_at'],source=material['source'],
        material_kind=material['material_kind'],spans=material['fields']),driver,ids['pboc'])
    owner=repository().claim(conn,packet)
    answer=payload()
    answer['impacts'][0]['news_refs']=['summary']
    repository().finish(conn,packet,owner,raw=json.dumps(answer),model='fixture')
    reading=repository().get_reading(conn,raw['news_id'],ids['pboc'])
    shared=module().build_market_driver_patch_preview(impact_id=reading['reading_id']+':0',vault_path=str(root))
    standard=build_standard_text_patch_preview(relation_id=relation_id,vault_path=str(root),as_of=shared['as_of'])
    sources=[next(op for op in draft['operations'] if op['operation_type']=='source_page_sync')
             for draft in (shared,standard)]
    assert sources[0]['path']==sources[1]['path']
    assert sources[0]['content']==sources[1]['content']


def test_body_only_provided_material_uses_the_same_source_fields_rule(driver_setup,tmp_path):
    packet=json.loads(json.dumps(driver_setup))
    packet['news']['spans'].pop('s0')
    conn=get_conn()
    try:
        conn.execute("UPDATE news_policy_raw_v2 SET title='' WHERE news_id=?",(packet['news']['news_id'],))
        conn.commit()
        owner=repository().claim(conn,packet)
        repository().finish(conn,packet,owner,raw=json.dumps(payload()),model='fixture')
        reading=repository().get_reading(conn,packet['news']['news_id'],packet['driver']['object_id'])
        root=tmp_path/'vault'
        root.mkdir()
        draft=module().build_market_driver_patch_preview(impact_id=reading['reading_id']+':0',vault_path=str(root))
        assert draft['status']=='previewed'
    finally:
        conn.close()
