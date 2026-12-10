from copy import deepcopy
import getpass
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
import asyncio
import httpx
import pytest
from fastapi import FastAPI
from app.api import research_lab as api
from app.research_lab.planning import canonical,digest,seal
from test_research_lab_data_registration import e,spec
from test_research_lab_dialogue_u2 import ROUTE


def material(e,label='Synthetic material'):
    doc=dict(label=label,sha256=digest(e.path),bytes=e.path.stat().st_size,
        **{k:spec()[k] for k in ['symbols','calendar','calendar_basis']})
    mid='material_'+seal(doc);doc=dict(doc,material_id=mid)
    folder=e.ws.root/'materials'/mid;folder.mkdir(parents=True)
    shutil.copyfile(e.path,folder/'data.parquet');(folder/'material.json').write_text(canonical(doc),encoding='utf-8')
    return doc,folder


@pytest.fixture
def c(e,monkeypatch):
    monkeypatch.setattr(api,'WORKSPACE_ROOT',e.ws.root)
    monkeypatch.setattr(api,'configured_route',lambda:ROUTE)
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    def req(method,path,body=None,**kwargs):
        async def call():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',50000)),base_url='http://127.0.0.1') as client:
                return await client.request(method,'/api/v2/research-lab/'+path,json=body,**kwargs)
        return asyncio.run(call())
    return req


def start(c,doc,sem=None):
    return c('POST','registration-preview',dict(material_id=doc['material_id'],semantics=sem or spec()['semantics']))
def confirm(c,doc,p,**changes):
    body=dict(material_id=doc['material_id'],preview_hash=p['preview_hash'],request_hash=p['request_hash'],confirm_registration=True);body.update(changes)
    return c('POST','registration-confirm',body)
def hashes(root):return {p.relative_to(root).as_posix():digest(p) for p in root.rglob('*') if p.is_file()}


def test_material_get_is_readonly_and_no_paths(e,c,monkeypatch):
    doc,folder=material(e);before=hashes(e.ws.root)
    monkeypatch.setattr('app.research_lab.data_registration.inspect_snapshot',lambda *a:pytest.fail('GET scanned'))
    r=c('GET','registration-materials');assert r.status_code==200
    assert r.json()['items']==[dict(doc,current_file_checked=False)]
    assert hashes(e.ws.root)==before
    assert c('POST','registration-preview',dict(material_id=doc['material_id'],semantics=spec()['semantics'],path=str(e.path))).status_code==422


def test_preview_confirm_then_duplicate_and_new_version(e,c):
    doc,folder=material(e);db=e.ws.db_path.read_bytes()
    r=start(c,doc);assert r.status_code==200,r.text
    p=r.json();assert p['can_confirm'] and p['detail']['registered'] is False
    assert 'snapshot' not in p['detail']['source'] and e.ws.db_path.read_bytes()==db
    saved=c('GET','data-catalogue/previews/'+p['preview_hash']);assert saved.status_code==200
    result=confirm(c,doc,p);assert result.status_code==200,result.text
    data=result.json();assert data['registered'] and not data['source']['external_allowed']
    before=hashes(e.ws.root);assert confirm(c,doc,p).json()==data;assert hashes(e.ws.root)==before
    project=e.f.create('Original',data['dataset_id'])
    sem=deepcopy(spec()['semantics']);sem['source_basis']='A new explicit source declaration'
    newer=start(c,doc,sem).json();assert newer['preview_hash']!=p['preview_hash']
    second=confirm(c,doc,newer);assert second.status_code==200
    assert second.json()['dataset_id']!=data['dataset_id'] and e.f.read(project)['dataset_id']==data['dataset_id']


@pytest.mark.parametrize('change',[dict(confirmed=False),dict(volume_unit='unknown'),dict(adjustment='unknown'),dict(research_allowed=False)])
def test_unready_source_cannot_confirm(e,c,change):
    doc,_=material(e);sem=dict(spec()['semantics'],**change)
    p=start(c,doc,sem).json();assert not p['can_confirm']
    before=e.ws.db_path.read_bytes();assert confirm(c,doc,p).status_code==409;assert e.ws.db_path.read_bytes()==before


def test_tamper_file_preview_and_wrong_binding(e,c,monkeypatch):
    doc,folder=material(e);p=start(c,doc).json()
    assert confirm(c,doc,p,preview_hash='0'*64).status_code==409
    other,_=material(e,'Other material');assert confirm(c,other,p).status_code==409
    with monkeypatch.context() as m:
        m.setattr(getpass,'getuser',lambda:'another-user');assert confirm(c,doc,p).status_code==403
    path=e.ws.root/'registration_previews'/(p['preview_hash']+'.json');old=path.read_bytes();path.write_bytes(b'{}')
    assert confirm(c,doc,p).status_code==409;path.write_bytes(old)
    (folder/'data.parquet').write_bytes(b'changed');assert confirm(c,doc,p).status_code==409
    assert not list((e.ws.root/'registrations').glob('*.json')) if (e.ws.root/'registrations').exists() else True


def test_no_workspace_init_foreign_origin_and_path_injection(e,c,monkeypatch):
    doc,_=material(e)
    assert start(c,dict(material_id='../outside')).status_code==422
    assert c('POST','registration-confirm',dict(material_id=doc['material_id'],preview_hash='0'*64,confirm_registration=False)).status_code==422
    assert c('GET','registration-materials',headers={'origin':'https://foreign.test'}).status_code==403
    missing=e.tmp/'absent';monkeypatch.setattr(api,'WORKSPACE_ROOT',missing)
    assert c('GET','registration-materials').json()==dict(initialized=False,items=[])
    assert start(c,doc).status_code in [404,409] and not missing.exists()


def test_bad_data_and_manifest_tamper(e,c):
    import pyarrow as pa
    import pyarrow.parquet as pq
    pq.write_table(pa.Table.from_pylist([dict(stock_code='000001',trade_date=d,close=10.,adj_factor=1.) for d in spec()['calendar']]),e.path)
    doc,folder=material(e);p=start(c,doc).json()
    assert not p['can_confirm'] and p['detail']['diagnostics']['missing_fields']==['volume']
    assert confirm(c,doc,p).status_code==409
    metadata=folder/'material.json';value=json.loads(metadata.read_bytes());value['label']='Changed';metadata.write_text(canonical(value),encoding='utf-8')
    assert c('GET','registration-materials').status_code==409


def test_material_symlink_cannot_escape(e,c):
    doc,folder=material(e);path=folder/'data.parquet';path.unlink();path.symlink_to(e.path)
    assert c('GET','registration-materials').status_code==409
    assert start(c,doc).status_code==409


def test_busy_lock_and_confirmation_body_are_strict(e,c):
    doc,_=material(e)
    (e.ws.root/'material-registration.lock').write_text('Another request')
    assert start(c,doc).status_code==409
    assert (e.ws.root/'material-registration.lock').read_text()=='Another request'
    assert c('POST','registration-confirm',dict(material_id=doc['material_id'],preview_hash='0'*64,confirm_registration=True,external_allowed=True)).status_code==422
