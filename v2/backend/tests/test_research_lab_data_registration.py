from copy import deepcopy
from datetime import date,timedelta
import json
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab.flow_v2 import ResearchFlowV2
from app.research_lab.planning import DatasetCapability,ResearchWorkspace,digest
from test_research_lab_dialogue_u2 import ROUTE


def spec(**changes):
    v=dict(symbols=['000001'],calendar=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(30)],
        calendar_basis='Synthetic calendar, not an exchange calendar',semantics=dict(source_label='Synthetic fixture',
            source_basis='Generated for isolated tests only',confirmed=True,research_allowed=True,
            volume_unit='lot',adjustment='close_times_factor',available_time='unknown',availability_basis=''))
    v.update(changes);return v


def snapshot(path,rows=None):
    rows=rows if rows is not None else [dict(stock_code='000001',trade_date=d,volume=100.,close=10.,adj_factor=1.) for d in spec()['calendar']]
    pq.write_table(pa.Table.from_pylist(rows),path);return path


@pytest.fixture
def e(tmp_path,monkeypatch):
    ws=ResearchWorkspace(tmp_path/'workspace');f=ResearchFlowV2(ws,ROUTE)
    monkeypatch.setattr('app.research_lab.execution.execute',lambda *a,**kw:pytest.fail('no computation'))
    monkeypatch.setattr('app.research_lab.understanding_v2_channel.PROTOCOL.send',lambda *a,**kw:pytest.fail('no model'))
    return SimpleNamespace(ws=ws,f=f,path=snapshot(tmp_path/'input.parquet'),tmp=tmp_path)


def prepare(e,v=None):
    from app.research_lab.data_registration import prepare_registration
    return prepare_registration(e.path,v or spec())


def commit(e,v=None,p=None):
    from app.research_lab.data_registration import register_snapshot
    v=v or spec();p=p or prepare(e,v)
    return register_snapshot(e.f,e.path,v,expected_preview_hash=p['preview_hash'],confirm_registration=True)


def test_existing_low_level_registration_cannot_rebind_snapshot(e):
    data=DatasetCapability(dataset_id='fixed',snapshot='one.parquet',sha256=digest(e.path),symbols=spec()['symbols'],
        calendar=spec()['calendar'],available_time='unknown',volume_unit='lot',adjustment='close_times_factor')
    (e.ws.root/'one.parquet').write_bytes(e.path.read_bytes());(e.ws.root/'two.parquet').write_bytes(e.path.read_bytes())
    e.f.register_dataset(data);project=e.f.create('Original project','fixed');before=e.ws.db_path.read_bytes()
    with pytest.raises(ValueError,match='new dataset_id'):
        e.f.register_dataset(data.model_copy(update={'snapshot':'two.parquet'}))
    assert e.ws.db_path.read_bytes()==before and e.f.read(project)['dataset_id']=='fixed'


def test_preview_is_readonly_and_separates_assertions(e):
    before={str(p):digest(p) for p in e.tmp.rglob('*') if p.is_file()}
    p=prepare(e)
    assert p['program']['quality_ready'] and p['program']['rows']==30
    assert p['status']=='ready_for_registration' and p['source']['external_allowed'] is False
    assert p['semantics_origin']=='operator_declaration_not_program_proof'
    assert p['facts']['adjustment_verified'] and p['warnings']==['historical_availability_unknown_retrospective_only']
    assert before=={str(p):digest(p) for p in e.tmp.rglob('*') if p.is_file()}


@pytest.mark.parametrize('change',['missing_field','duplicate','missing_day','invalid_number','bad_date','wrong_symbol','wrong_type'])
def test_program_checks_do_not_silently_fix_bad_data(e,change):
    rows=pq.read_table(e.path).to_pylist()
    if change=='missing_field':rows=[{k:v for k,v in r.items() if k!='volume'} for r in rows]
    elif change=='duplicate':rows.append(deepcopy(rows[0]))
    elif change=='missing_day':rows.pop(3)
    elif change=='invalid_number':rows[0]['volume']=float('nan')
    elif change=='bad_date':rows[0]['trade_date']='2025-99-99'
    elif change=='wrong_symbol':rows[0]['stock_code']='600519'
    else:
        for r in rows:r['close']='10'
    snapshot(e.path,rows);p=prepare(e)
    assert not p['program']['quality_ready'] and not p['facts']['quality_ready']
    assert p['status']=='data_not_ready'
    registered=commit(e,p=p)
    assert registered['status']=='data_not_ready' and e.f._source(p['dataset_id']).external_allowed is False


@pytest.mark.parametrize('change',['unconfirmed','unit_unknown','adjustment_unknown','denied'])
def test_source_meaning_requires_explicit_confirmation(e,change):
    v=spec()
    if change=='unconfirmed':v['semantics']['confirmed']=False
    elif change=='unit_unknown':v['semantics']['volume_unit']='unknown'
    elif change=='adjustment_unknown':v['semantics']['adjustment']='unknown'
    else:v['semantics']['research_allowed']=False
    p=prepare(e,v);assert p['program']['quality_ready']
    assert p['status']!='ready_for_current_method'
    if change=='unconfirmed':assert not p['facts']['adjustment_verified'] and not p['source']['research_allowed']
    assert commit(e,v,p)['status']==p['status']


def test_new_content_new_id_preserves_old_reference_and_idempotence(e,monkeypatch):
    from app.research_lab.data_registration import read_registration
    first=commit(e);pid=e.f.create('Existing reference',first['dataset_id'])
    before={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    assert commit(e)==first
    assert before=={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    rows=pq.read_table(e.path).to_pylist();rows[0]['volume']=200.;snapshot(e.path,rows)
    second=commit(e);assert second['dataset_id']!=first['dataset_id']
    assert e.f.read(pid)['dataset_id']==first['dataset_id']
    assert read_registration(e.ws.root,first['dataset_id'])==first
    assert read_registration(e.ws.root,second['dataset_id'])==second
    monkeypatch.setattr(pq.ParquetFile,'iter_batches',lambda *a,**kw:pytest.fail('GET must not profile rows'))
    before={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    assert read_registration(e.ws.root,first['dataset_id'])==first
    assert before=={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}


def test_changed_preview_unconfirmed_commit_and_external_injection_rejected(e):
    from app.research_lab.data_registration import register_snapshot
    p=prepare(e);v=spec();v['semantics']['volume_unit']='share'
    with pytest.raises(ValueError):register_snapshot(e.f,e.path,v,expected_preview_hash=p['preview_hash'],confirm_registration=True)
    with pytest.raises(ValueError):register_snapshot(e.f,e.path,spec(),expected_preview_hash=p['preview_hash'],confirm_registration=False)
    v=spec();v['semantics']['external_allowed']=True
    with pytest.raises(ValueError):prepare(e,v)
    rows=pq.read_table(e.path).to_pylist();rows[0]['volume']=500.;snapshot(e.path,rows)
    with pytest.raises(ValueError):register_snapshot(e.f,e.path,spec(),expected_preview_hash=p['preview_hash'],confirm_registration=True)
    with e.ws.connection(readonly=True) as c:assert c.execute('SELECT count(*) FROM flow_sources').fetchone()[0]==0


def test_read_never_initializes_and_refuses_manifest_or_snapshot_tampering(e):
    from app.research_lab.data_registration import read_registration
    missing=e.tmp/'absent'
    with pytest.raises(FileNotFoundError):read_registration(missing,'dataset_'+'0'*64)
    assert not missing.exists()
    p=commit(e);source=e.f._source(p['dataset_id'])
    (e.ws.root/source.snapshot).write_bytes(b'changed')
    with pytest.raises(ValueError):read_registration(e.ws.root,p['dataset_id'])


def test_calendar_is_supplied_not_inferred_and_scale_is_bounded(e,monkeypatch):
    import app.research_lab.data_registration as reg
    v=spec();v['calendar']=v['calendar'][:10]
    assert prepare(e,v)['program']['out_of_calendar_rows']==20
    v=spec();v['calendar']=list(reversed(v['calendar']))
    with pytest.raises(ValueError):prepare(e,v)
    monkeypatch.setattr(reg,'MAX_ROWS',1)
    with pytest.raises(ValueError,match='limit'):prepare(e)


def test_semantic_revision_has_new_id_but_same_content_copy(e):
    first=commit(e);v=spec();v['semantics']['volume_unit']='share';second=commit(e,v)
    assert first['dataset_id']!=second['dataset_id']
    assert first['source']['snapshot']==second['source']['snapshot']
    assert len(list((e.ws.root/'snapshots').glob('*.parquet')))==1
    assert e.f._source(first['dataset_id']).volume_unit=='lot'


def test_interrupted_registration_get_does_not_repair(e,monkeypatch):
    from app.research_lab.data_registration import read_registration
    p=prepare(e)
    def fail(*a,**kw):raise RuntimeError('fixed registration interruption')
    monkeypatch.setattr(e.f,'register_data_facts',fail)
    with pytest.raises(RuntimeError):commit(e,p=p)
    before={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    r=read_registration(e.ws.root,p['dataset_id'])
    assert r==dict(dataset_id=p['dataset_id'],status='registration_incomplete',program=None)
    assert before=={str(p):digest(p) for p in e.ws.root.rglob('*') if p.is_file()}
    with e.ws.connection(readonly=True) as c:assert c.execute('SELECT count(*) FROM flow_v2_facts').fetchone()[0]==0


def test_manifest_tampering_and_conflicting_copy_are_not_overwritten(e):
    from app.research_lab.data_registration import read_registration
    p=prepare(e);dest=e.ws.root/p['source']['snapshot'];dest.parent.mkdir()
    dest.write_bytes(b'conflicting file')
    with pytest.raises(ValueError,match='conflicts'):commit(e,p=p)
    assert dest.read_bytes()==b'conflicting file'
    dest.unlink();r=commit(e,p=p)
    manifest=e.ws.root/'registrations'/(r['dataset_id']+'.json')
    document=json.loads(manifest.read_text(encoding='utf-8'));document['registration']['program']['rows']=999
    manifest.write_text(json.dumps(document),encoding='utf-8')
    with pytest.raises(ValueError,match='integrity'):read_registration(e.ws.root,r['dataset_id'])


def test_availability_claim_requires_basis_and_permission_is_not_a_plan(e):
    v=spec();v['semantics']['available_time']='source_verified'
    with pytest.raises(ValueError,match='basis'):prepare(e,v)
    p=commit(e)
    from app.research_lab.dialogue import list_datasets
    before=e.ws.db_path.read_bytes();catalog=list_datasets(e.ws.root)
    assert len(catalog['items'])==1 and catalog['items'][0]['external_allowed'] is False
    assert e.ws.db_path.read_bytes()==before
    with e.ws.connection(readonly=True) as c:
        for table in ['flow_sessions','flow_proposals','model_grants','model_receipts','flow_v2_plans','flow_v2_approvals','flow_v2_starts']:
            assert c.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
    source=e.f._source(p['dataset_id']);source.research_allowed=False;e.f.register_dataset(source)
    assert not e.f._source(p['dataset_id']).research_allowed
