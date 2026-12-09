from pathlib import Path
import json
import sqlite3
import asyncio
import hashlib
import shutil
from types import SimpleNamespace

from fastapi import FastAPI
import httpx
import pytest

from app.research_lab.assets import publish_history,read_asset,list_assets,read_projects,artifact_bytes
from app.api import research_lab

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'data/research_lab/baseline-20261116'
ASSET=ROOT/'data/research_lab/assets/lab_asset_96a4ca825c648157fea885b4'


@pytest.fixture(autouse=True)
def persisted_report(tmp_path,monkeypatch):
    read_asset(ASSET.parent,ASSET.name)
    report=tmp_path/'source-receipt';(report/'published').mkdir(parents=True)
    for name in ['result.json','samples.parquet','bundle.json','report.html']:
        shutil.copyfile(ASSET/name,report/'published'/name)
    for name in ['attempt.json','source-manifest.json','source-resolved.json']:
        shutil.copyfile(ASSET/'provenance'/name,report/name)
    manifest=json.loads((ASSET/'asset.json').read_text(encoding='utf-8'))
    for relative in ['result.json','samples.parquet','bundle.json','report.html',
            'provenance/attempt.json','provenance/source-manifest.json','provenance/source-resolved.json']:
        target=report/'published'/relative if not relative.startswith('provenance/') else report/Path(relative).name
        assert hashlib.sha256(target.read_bytes()).hexdigest()==manifest['files'][relative]
    monkeypatch.setitem(globals(),'REPORT',report)


def published(tmp_path):
    root=tmp_path/'assets'
    return root,publish_history(BASE,REPORT,root)


def client(tmp_path,monkeypatch):
    monkeypatch.setattr(research_lab,'ASSET_ROOT',tmp_path/'assets')
    monkeypatch.setattr(research_lab,'WORKSPACE_ROOT',tmp_path/'workspace')
    app=FastAPI();app.include_router(research_lab.router,prefix='/api/v2')
    def request(method,path,**kwargs):
        async def run():
            transport=httpx.ASGITransport(app=app,client=('127.0.0.1',50000))
            async with httpx.AsyncClient(transport=transport,base_url='http://127.0.0.1') as c:
                return await asyncio.wait_for(c.request(method,path,**kwargs),10)
        return asyncio.run(run())
    return SimpleNamespace(get=lambda path,**kw:request('GET',path,**kw),
        post=lambda path,**kw:request('POST',path,**kw))


def test_missing_roots_are_empty_without_initialization(tmp_path):
    root=tmp_path/'absent'
    assert list_assets(root)==dict(initialized=False,items=[])
    assert read_projects(root)==dict(initialized=False,items=[])
    assert not root.exists()


def test_publish_copies_exact_bytes_with_provenance_and_is_idempotent(tmp_path):
    root,asset=published(tmp_path)
    target=root/asset['asset_id']
    for name in ['result.json','samples.parquet','bundle.json','report.html']:
        assert (target/name).read_bytes()==(REPORT/'published'/name).read_bytes()
    assert (target/'snapshot.parquet').read_bytes()==(BASE/'snapshot.parquet').read_bytes()
    assert (target/'provenance/attempt.json').read_bytes()==(REPORT/'attempt.json').read_bytes()
    assert (target/'provenance/source-manifest.json').read_bytes()==(BASE/'manifest.json').read_bytes()
    before={p:p.read_bytes() for p in target.rglob('*') if p.is_file()}
    assert publish_history(BASE,REPORT,root)==asset
    assert before=={p:p.read_bytes() for p in before}
    assert asset['kind']=='historical_reference' and 'approval_id' not in asset


def test_gets_only_read_existing_assets_and_keep_source_meaning(tmp_path):
    root,asset=published(tmp_path);before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    detail=read_asset(root,asset['asset_id'])
    assert detail['bundle']['conclusion_type']=='no_stable_pattern'
    assert detail['bundle']['sample_count']==654
    assert set(detail['dataset']['symbols'])=={'000001','300750','600519'}
    assert len(list_assets(root)['items'])==1
    assert b'<html' in artifact_bytes(root,asset['asset_id'],'report.html')[0].lower()
    assert before=={p:p.read_bytes() for p in before}


def test_tamper_rejected_without_repair_or_overwrite(tmp_path):
    root,asset=published(tmp_path)
    path=root/asset['asset_id']/'report.html';path.write_bytes(b'bad')
    with pytest.raises(ValueError):read_asset(root,asset['asset_id'])
    with pytest.raises(ValueError):publish_history(BASE,REPORT,root)
    assert path.read_bytes()==b'bad'


@pytest.mark.parametrize('name',['../asset.json','provenance/attempt.json','unknown.html'])
def test_public_artifact_names_are_allowlisted(tmp_path,name):
    root,asset=published(tmp_path)
    with pytest.raises(ValueError):artifact_bytes(root,asset['asset_id'],name)
    with pytest.raises(ValueError):read_asset(root,'../outside')


def test_invalid_source_does_not_publish_partial_asset(tmp_path):
    with pytest.raises((ValueError,FileNotFoundError)):publish_history(tmp_path/'missing',REPORT,tmp_path/'assets')
    assert not (tmp_path/'assets').exists()


def test_asset_identity_and_manifest_fields_are_strict(tmp_path):
    root,asset=published(tmp_path)
    path=root/asset['asset_id']/'asset.json';doc=json.loads(path.read_text(encoding='utf-8'))
    doc['approval_id']='invented';path.write_text(json.dumps(doc),encoding='utf-8')
    with pytest.raises(ValueError):read_asset(root,asset['asset_id'])


def test_project_reader_is_readonly_and_does_not_repair_missing_tables(tmp_path,monkeypatch):
    root=tmp_path/'workspace';root.mkdir();db=root/'metadata.sqlite'
    with sqlite3.connect(db) as conn:conn.execute('CREATE TABLE unrelated(x INTEGER)')
    before=db.read_bytes()
    assert read_projects(root)==dict(initialized=False,items=[])
    assert db.read_bytes()==before
    monkeypatch.setattr('app.research_lab.assets.getpass.getuser',lambda:'fixture-owner')
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE flow_sessions(project_id TEXT,owner TEXT,document TEXT)')
        conn.execute('INSERT INTO flow_sessions VALUES (?,?,?)',('one','fixture-owner',json.dumps(
            dict(project_id='one',original_text='Study',status='clarifying',epoch=1,plan=None))))
        conn.execute('INSERT INTO flow_sessions VALUES (?,?,?)',('other','someone-else','{}'))
    before=db.read_bytes();data=read_projects(root)
    assert [p['project_id'] for p in data['items']]==['one']
    assert data['items'][0]['plan_available'] is False and db.read_bytes()==before


def test_api_empty_gets_do_not_create_roots_and_no_writes_exist(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch)
    for route in ['assets','projects']:
        response=c.get('/api/v2/research-lab/'+route)
        assert response.status_code==200 and response.json()['initialized'] is False
    assert not (tmp_path/'assets').exists() and not (tmp_path/'workspace').exists()
    assert c.post('/api/v2/research-lab/assets',json={}).status_code==405


def test_api_reads_real_asset_and_sandboxes_report(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch);root,asset=published(tmp_path)
    url='/api/v2/research-lab/assets/'+asset['asset_id']
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    assert c.get(url).status_code==200
    response=c.get(url+'/artifacts/report.html')
    assert response.status_code==200 and response.content==(REPORT/'published/report.html').read_bytes()
    assert 'sandbox' in response.headers['content-security-policy']
    assert response.headers['x-content-type-options']=='nosniff'
    assert c.get(url+'/artifacts/unknown.html').status_code==400
    assert before=={p:p.read_bytes() for p in before}


def test_api_rejects_foreign_origin_and_corruption(tmp_path,monkeypatch):
    c=client(tmp_path,monkeypatch);root,asset=published(tmp_path)
    assert c.get('/api/v2/research-lab/assets',headers={'origin':'https://example.com'}).status_code==403
    (root/asset['asset_id']/'report.html').write_bytes(b'corrupt')
    assert c.get('/api/v2/research-lab/assets/'+asset['asset_id']).status_code==409
