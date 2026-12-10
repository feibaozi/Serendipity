"""M2 synthetic registration and metadata-only method admission."""
from copy import deepcopy
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab import admission
from app.research_lab import data_registration as reg
from app.research_lab.execution import validate_spec, FIXED
from app.research_lab.planning import seal
from test_research_lab_data_registration import e, spec, snapshot, commit
from test_research_lab_controlled_registration import c, material, start, confirm, hashes


def short_material(e, n):
    v=spec();v['calendar']=v['calendar'][:n]
    snapshot(e.path, [dict(stock_code='000001',trade_date=d,volume=100.,close=10.,adj_factor=1.) for d in v['calendar']])
    doc=dict(label='Short synthetic',sha256=reg.digest(e.path),bytes=e.path.stat().st_size,
        **{k:v[k] for k in ['symbols','calendar','calendar_basis']})
    mid='material_'+seal(doc);doc=dict(doc,material_id=mid)
    folder=e.ws.root/'materials'/mid;folder.mkdir(parents=True)
    (folder/'data.parquet').write_bytes(e.path.read_bytes())
    (folder/'material.json').write_text(json.dumps(doc),encoding='utf-8')
    return v,doc


@pytest.mark.parametrize('n',[20,21,25,26])
def test_registration_has_no_method_window_gate(e,c,n):
    v,doc=short_material(e,n)
    p=start(c,doc).json()
    assert p['can_confirm'] and p['detail']['status']=='ready_for_registration'
    saved=confirm(c,doc,p)
    assert saved.status_code==200,saved.text
    detail=saved.json()
    assert detail['registration_admission']['ready']
    methods={m['method_id']:m for m in detail['method_admissions']}
    description=methods['daily_metric_description_v1']
    association=methods['daily_volume_association_v1']
    assert description['ready'] is (n>=21)
    assert association['ready'] is (n>=26)
    assert description['execution_available']  # Availability still does not grant approval/start.
    assert description['valid_observations'] is None
    assert description['potential_observations']==max(0,n-20)
    assert association['potential_observations']==max(0,n-25)
    metrics={m['metric_id']:m for m in detail['metric_capabilities']}
    assert metrics['volume_ratio_20_mean_excl_current']['ready'] is (n>=21)
    assert metrics['adjusted_close_return_5']['ready']
    assert all(m['valid_observations'] is None for m in metrics.values())
    assert detail['facts']['quality_ready'] is (n>=26)  # Legacy association-only meaning stays narrow.
    source_id=detail['dataset_id']
    candidates=c('GET','registration-materials/'+doc['material_id']+'/source-confirmations').json()['items']
    assert [i['dataset_id'] for i in candidates]==[source_id]
    reused=c('POST','registration-preview',dict(material_id=doc['material_id'],reuse_source_dataset_id=source_id))
    assert reused.status_code==200 and reused.json()['can_confirm']


@pytest.mark.parametrize('change',['confirmed','research_allowed','volume_unit','adjustment'])
def test_registration_permission_and_semantics_remain_required(e,c,change):
    _,doc=short_material(e,25)
    sem=spec()['semantics'];sem[change]=False if change in ('confirmed','research_allowed') else 'unknown'
    p=start(c,doc,sem).json()
    assert not p['can_confirm'] and not p['detail']['registration_admission']['ready']
    assert all(not a['ready'] for a in p['detail']['method_admissions'])
    assert confirm(c,doc,p).status_code==409


def test_catalogue_get_never_initializes_scans_or_computes(e,c,monkeypatch,tmp_path):
    from app.api import research_lab as api
    import app.research_lab.metrics as metrics
    _,doc=short_material(e,25)
    p=start(c,doc).json();assert confirm(c,doc,p).status_code==200
    before=hashes(e.ws.root)
    def forbidden(*a,**k):pytest.fail('GET must not profile, compute, initialize or repair')
    monkeypatch.setattr(reg,'inspect_snapshot',forbidden)
    monkeypatch.setattr(reg,'prepare_registration',forbidden)
    monkeypatch.setattr(metrics,'volume_ratio_20',forbidden)
    monkeypatch.setattr(metrics,'adjusted_close_return_5',forbidden)
    monkeypatch.setattr(pq,'read_table',forbidden)
    monkeypatch.setattr(api.dialogue,'open_flow',forbidden)
    metric=c('GET','metric-catalogue');assert metric.status_code==200,metric.text
    assert len(metric.json()['items'])==3
    assert all(len(i['definition_hash'])==64 and len(i['code_hash'])==64 for i in metric.json()['items'])
    methods=c('GET','method-catalogue');assert methods.status_code==200
    assert len(methods.json()['items'])==2
    detail=c('GET','data-catalogue/datasets/'+p['detail']['dataset_id'])
    assert detail.status_code==200 and detail.json()['method_admissions'][1]['valid_observations'] is None
    assert hashes(e.ws.root)==before
    monkeypatch.setattr(api,'WORKSPACE_ROOT',tmp_path/'absent')
    assert c('GET','metric-catalogue').status_code==200
    assert c('GET','method-catalogue').status_code==200
    assert c('GET','data-catalogue').json()==dict(initialized=False,items=[],previews=[])
    assert not (tmp_path/'absent').exists()


def test_admission_hash_binding_and_unknown_method(e):
    p=reg.prepare_registration(e.path,spec())
    a=admission.assess_method('daily_metric_description_v1',p['source'],p['facts'],p['program'],p['spec'])
    assert a['ready'] and a['valid_observations'] is None
    changed=deepcopy(p);changed['spec']['semantics']['confirmed']=False
    b=admission.assess_method('daily_metric_description_v1',changed['source'],changed['facts'],changed['program'],changed['spec'])
    assert not b['ready'] and b['admission_hash']!=a['admission_hash']
    changed=deepcopy(p);changed['program']['sha256']='0'*64
    with pytest.raises(ValueError,match='binding'):
        admission.assess_method('daily_metric_description_v1',changed['source'],changed['facts'],changed['program'],changed['spec'])
    with pytest.raises(ValueError,match='method'):
        admission.assess_method('arbitrary',p['source'],p['facts'],p['program'],p['spec'])


def test_missing_profile_is_pending_not_synthesized(e,c):
    source=dict(dataset_id='unassessed',snapshot='input.parquet',sha256=reg.digest(e.path),symbols=spec()['symbols'],
        calendar=spec()['calendar'],available_time='unknown',volume_unit='lot',adjustment='close_times_factor',research_allowed=True)
    (e.ws.root/'input.parquet').write_bytes(e.path.read_bytes());e.f.register_dataset(source)
    before=hashes(e.ws.root)
    d=c('GET','data-catalogue/datasets/unassessed').json()
    assert not d['registration_admission']['ready']
    assert all(not a['ready'] and 'diagnostics_missing' in a['blockers'] for a in d['method_admissions'])
    assert hashes(e.ws.root)==before


def test_execution_rejects_short_association_and_incomplete_description_spec():
    days=spec()['calendar'][:25]
    with pytest.raises(ValueError,match='calendar'):
        validate_spec(dict(FIXED,symbols=['000001'],calendar=days))
    with pytest.raises(ValueError,match='description spec fields'):
        validate_spec(dict(method='daily_metric_description_v1',symbols=['000001'],calendar=days))


def test_existing_artifact_references_do_not_invent_definition_versions():
    refs=admission.association_observation_refs({'samples.parquet':'a'*64,'result.json':'b'*64})
    assert len(refs)==5
    assert all(r['definition_ref'] is None for r in refs)
    assert refs[0]['column']=='ratio' and refs[0]['sample_policy']=='ratio_return_intersection'
    assert refs[0]['artifact_sha256']=='a'*64
    assert refs[-1]['json_pointer']=='/interval_pct' and refs[-1]['artifact_sha256']=='b'*64
    with pytest.raises(ValueError):
        admission.association_observation_refs({'samples.parquet':'broken','result.json':'b'*64})


def test_short_association_compiler_blocks_without_breaking_understanding():
    from app.research_lab.understanding_v2 import compile_proposal
    from test_research_lab_understanding_v2 import fixture
    p,c,d=fixture();d['calendar']=d['calendar'][:25]
    result=compile_proposal(p,c,d)
    assert result['status']=='data_not_ready' and result['execution_spec'] is None
    assert any(b['code']=='calendar_inadequate' for b in result['blockers'])


def test_new_association_specs_freeze_metric_definitions_and_sample_policy():
    from app.research_lab.understanding_v2 import compile_proposal
    from test_research_lab_understanding_v2 import fixture
    p,c,d=fixture();result=compile_proposal(p,c,d)
    value=result['execution_spec']
    assert value['metric_definition_refs']==admission.definition_refs(admission.ASSOCIATION)
    assert value['sample_policy']=='ratio_return_intersection'
    value=deepcopy(value);value['metric_definition_refs'][0]['definition_hash']='0'*64
    with pytest.raises(ValueError,match='metric_definition_refs'):validate_spec(value)
    refs=admission.association_observation_refs({'samples.parquet':'a'*64,'result.json':'b'*64},
        definition_refs=admission.definition_refs(admission.ASSOCIATION))
    assert refs[0]['definition_ref']==admission.definition_refs(admission.ASSOCIATION)[0]
