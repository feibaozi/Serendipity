import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

from fastapi import FastAPI
import httpx
import pytest

from app.api import research_lab as api
from app.research_lab import data_registration as reg
from app.research_lab.execution import digest,write_json
from test_research_lab_data_registration import e,spec,prepare,commit


@pytest.fixture
def catalogue(e,monkeypatch):
    registered=commit(e);v=spec();v['semantics']['source_label']='Pending synthetic preview'
    preview=prepare(e,v);folder=e.ws.root/'registration_previews';folder.mkdir()
    write_json(folder/(preview['preview_hash']+'.json'),preview)
    monkeypatch.setattr(api,'WORKSPACE_ROOT',e.ws.root)
    app=FastAPI();app.include_router(api.router,prefix='/api/v2')
    def request(method,path):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',1)),base_url='http://127.0.0.1') as client:
                return await client.request(method,'/api/v2/research-lab'+path)
        return asyncio.run(run())
    e.request=request;e.registered=registered;e.preview=preview;e.monkeypatch=monkeypatch
    return e


def detail_url(e):return '/data-catalogue/datasets/'+e.registered['dataset_id']


def test_catalogue_and_previews_are_separate_and_readonly(catalogue):
    e=catalogue;before={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    def forbidden(*a,**kw):pytest.fail('GET must not inspect, prepare, register or initialize')
    for name in ['inspect_snapshot','prepare_registration','register_snapshot']:e.monkeypatch.setattr(reg,name,forbidden)
    r=e.request('GET','/data-catalogue');assert r.status_code==200,r.text
    body=r.json();assert len(body['items'])==1 and len(body['previews'])==1
    assert body['items'][0]['dataset_id']==e.registered['dataset_id']
    assert body['previews'][0]['preview_hash']==e.preview['preview_hash']
    d=e.request('GET',detail_url(e));assert d.status_code==200,d.text
    assert d.json()['diagnostics']['rows']==30 and not d.json()['can_register']
    assert d.json()['semantics']['confirmed'] and d.json()['semantics_origin']=='operator_declaration_not_program_proof'
    p=e.request('GET','/data-catalogue/previews/'+e.preview['preview_hash'])
    assert p.status_code==200 and p.json()['kind']=='saved_preview' and p.json()['registered'] is False
    assert p.json()['current_file_checked'] is False and not p.json()['can_register']
    assert 'snapshot' not in p.json()['source']
    assert e.request('GET','/data-catalogue/previews/'+e.preview['preview_hash']+'?path=C:/do-not-open').json()==p.json()
    assert before=={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}


def test_unrecorded_diagnostics_are_not_generated(catalogue):
    e=catalogue;source=deepcopy(e.registered['source']);source['dataset_id']='without_diagnostics';e.f.register_dataset(source)
    r=e.request('GET','/data-catalogue/datasets/without_diagnostics')
    assert r.status_code==200,r.text
    assert r.json()['diagnostics'] is None and r.json()['preview'] is None
    assert r.json()['diagnostics_state']=='missing' and r.json()['facts_state']=='missing'
    facts=deepcopy(e.registered['facts']);facts['dataset_id']='without_diagnostics';e.f.register_data_facts(facts)
    d=e.request('GET','/data-catalogue/datasets/without_diagnostics').json()
    assert d['facts']['quality_ready'] is True and d['diagnostics'] is None and d['status']=='not_assessed'


@pytest.mark.parametrize('kind',['registration','preview'])
def test_catalogue_rejects_tampered_saved_diagnostics(catalogue,kind):
    e=catalogue
    if kind=='registration':
        path=e.ws.root/'registrations'/(e.registered['dataset_id']+'.json')
        d=json.loads(path.read_text(encoding='utf-8'));d['registration']['program']['rows']=999
        endpoint=detail_url(e)
    else:
        path=e.ws.root/'registration_previews'/(e.preview['preview_hash']+'.json')
        d=json.loads(path.read_text(encoding='utf-8'));d['program']['rows']=999
        endpoint='/data-catalogue/previews/'+e.preview['preview_hash']
    write_json(path,d);before=path.read_bytes()
    assert e.request('GET',endpoint).status_code==409 and path.read_bytes()==before


def test_no_registration_or_path_endpoint_and_missing_workspace(catalogue,tmp_path):
    e=catalogue
    for endpoint in ['/data-catalogue','/data-catalogue/register','/data-catalogue/previews/'+e.preview['preview_hash']]:
        assert e.request('POST',endpoint).status_code in [404,405]
    assert e.request('GET','/data-catalogue/previews/not-a-hash').status_code==409
    assert e.request('GET','/data-catalogue/datasets/not_registered').status_code==404
    e.monkeypatch.setattr(api,'WORKSPACE_ROOT',tmp_path/'absent')
    r=e.request('GET','/data-catalogue');assert r.status_code==200 and r.json()==dict(initialized=False,items=[],previews=[])
    assert e.request('GET',detail_url(e)).status_code==404
    assert not (tmp_path/'absent').exists()


def test_program_and_source_pending_statuses_are_not_conflated(catalogue):
    e=catalogue;v=spec();v['semantics']['volume_unit']='unknown';v['semantics']['confirmed']=False
    pending=commit(e,v)
    r=e.request('GET','/data-catalogue/datasets/'+pending['dataset_id']);assert r.status_code==200,r.text
    d=r.json();assert d['diagnostics']['quality_ready'] is True and d['status']=='needs_confirmation'
    assert d['source']['external_allowed'] is False and not d['source']['research_allowed']
    assert not d['facts']['quality_ready'] and not d['can_register']
