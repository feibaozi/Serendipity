from copy import deepcopy
import getpass
import json
import shutil
import pytest
from app.research_lab.planning import canonical,seal,digest
from test_research_lab_controlled_registration import e,c,material,spec,hashes,start,confirm
from test_research_lab_data_registration import commit

def sources(c,m):return c('GET','registration-materials/'+m['material_id']+'/source-confirmations')
def reuse(c,m,d):return c('POST','registration-preview',dict(material_id=m['material_id'],reuse_source_dataset_id=d))
def accept(c,m,p):return c('POST','registration-confirm',dict(material_id=m['material_id'],preview_hash=p['preview_hash'],request_hash=p['request_hash'],confirm_registration=True))

def test_reuse_confirmed_source_preserves_semantics_without_new_confirmation(e,c):
    old=commit(e);m,_=material(e);before=hashes(e.ws.root)
    r=sources(c,m);assert r.status_code==200
    item=r.json()['items'][0];assert item['dataset_id']==old['dataset_id']
    assert item['semantics']==old['spec']['semantics'] and hashes(e.ws.root)==before
    p=reuse(c,m,old['dataset_id']);assert p.status_code==200,p.text
    p=p.json();assert p['can_confirm'] and p['source_reuse']['confirmed_by']==getpass.getuser()
    assert p['detail']['semantics']==old['spec']['semantics']
    assert p['detail']['source']['available_time']=='unknown' and not p['detail']['source']['external_allowed']
    assert accept(c,m,p).status_code==200

@pytest.mark.parametrize('confirmed',[False,True])
def test_unconfirmed_or_foreign_source_not_eligible(e,c,monkeypatch,confirmed):
    v=spec();v['semantics']['confirmed']=confirmed;old=commit(e,v)
    m,_=material(e)
    if confirmed:monkeypatch.setattr(getpass,'getuser',lambda:'different-owner')
    assert sources(c,m).json()['items']==[]
    assert reuse(c,m,old['dataset_id']).status_code in [403,409]

def test_old_source_without_confirmation_record_is_not_promoted(e,c):
    m,_=material(e)
    e.f.register_dataset(dict(dataset_id='old_style',snapshot='materials/'+m['material_id']+'/data.parquet',
        sha256=m['sha256'],symbols=m['symbols'],calendar=m['calendar'],available_time='unknown',volume_unit='lot',
        adjustment='close_times_factor',research_allowed=True,external_allowed=False))
    before=hashes(e.ws.root);assert sources(c,m).json()['items']==[]
    assert reuse(c,m,'old_style').status_code==422
    assert hashes(e.ws.root)==before

@pytest.mark.parametrize('change',['content','calendar','basis'])
def test_material_changes_do_not_inherit_confirmation(e,c,change):
    old=commit(e);m,folder=material(e)
    if change=='content':
        # Same schema but a different byte identity is not an approved copy.
        import pyarrow.parquet as pq
        table=pq.read_table(folder/'data.parquet');pq.write_table(table,folder/'data.parquet',compression=None)
        m['sha256']=digest(folder/'data.parquet');m['bytes']=(folder/'data.parquet').stat().st_size
    elif change=='calendar':m['calendar']=m['calendar'][:-1]
    else:m['calendar_basis']='A different calendar declaration'
    m['material_id']='material_'+seal({k:v for k,v in m.items() if k!='material_id'})
    new=folder.parent/m['material_id'];folder.rename(new);(new/'material.json').write_text(canonical(m),encoding='utf-8')
    assert sources(c,m).json()['items']==[]
    assert reuse(c,m,old['dataset_id']).status_code==409

def test_reuse_and_manual_input_are_exclusive(e,c):
    old=commit(e);m,_=material(e)
    body=dict(material_id=m['material_id'],semantics=spec()['semantics'],reuse_source_dataset_id=old['dataset_id'])
    assert c('POST','registration-preview',body).status_code==422
    assert c('POST','registration-preview',dict(material_id=m['material_id'])).status_code==422

def test_origin_change_after_preview_blocks_confirmation(e,c):
    old=commit(e);m,_=material(e);p=reuse(c,m,old['dataset_id']).json()
    path=e.ws.root/'registrations'/(old['dataset_id']+'.json')
    v=json.loads(path.read_bytes());v['confirmed_by']='another-owner';path.write_text(canonical(v),encoding='utf-8')
    assert accept(c,m,p).status_code in [403,409]


def test_same_preview_can_bind_manual_reuse_and_another_material_without_overwrite(e,c):
    m,_=material(e);manual=start(c,m).json();original=confirm(c,m,manual).json()
    p=reuse(c,m,original['dataset_id']);assert p.status_code==200,p.text
    assert p.json()['preview_hash']==manual['preview_hash']
    assert p.json()['request_hash']!=manual['request_hash']
    other,_=material(e,'Another identical byte copy')
    second=reuse(c,other,original['dataset_id']);assert second.status_code==200,second.text
    assert second.json()['preview_hash']==manual['preview_hash']
    assert second.json()['request_hash']!=p.json()['request_hash']
    assert accept(c,other,second.json()).status_code==200
