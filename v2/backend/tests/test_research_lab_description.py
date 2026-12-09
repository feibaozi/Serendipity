"""M3 synthetic-only description and publication contracts."""
from copy import deepcopy
import math
import json
from pathlib import Path

import pandas as pd
import pytest

from app.research_lab import description
from app.research_lab.description_reporting import build_bundle, render_report
from app.research_lab import execution
from app.research_lab.admission import DESCRIPTION, definition_refs


def material(n=25):
    days=pd.bdate_range('2025-01-01',periods=n).strftime('%Y-%m-%d').tolist()
    frame=pd.DataFrame([dict(stock_code=code,trade_date=d,volume=200. if i==20 else 100.,
        close=float('nan'),adj_factor=float('nan')) for code in ['A','B'] for i,d in enumerate(days)])
    return frame,days


SOURCE=dict(snapshot_sha256='a'*64,execution_code_ref='b'*64,availability='unknown; retrospective only')


def analyze(f,days):return description.analyze(f,days,source_ref=SOURCE)


@pytest.mark.parametrize('n,invalid,expected',[(21,False,1),(25,True,0),(25,False,5)])
def test_zero_one_and_full_population(n,invalid,expected):
    f,days=material(n)
    if invalid:f['volume']=0.
    result,obs=analyze(f,days)
    assert list(obs.columns)==['stock_code','trade_date','value']
    assert len(obs)==2*expected and result['observation_count']==len(obs)
    assert result['unit']=='multiple' and result['quantile_interpolation']=='linear'
    assert not {'groups','event','outcome','difference_pct','interval_pct','bootstrap','seed'} & set(result)
    for c,s in zip(result['coverage'],result['statistics']):
        assert c['candidate_count']==n
        assert c['valid_count']==expected and c['excluded']['insufficient_history']==20
        assert c['valid_count']+sum(c['excluded'].values())==n
        assert s['n']==expected
        if expected==0:assert all(s[k] is None for k in description.STATS)
        if expected==1:assert all(s[k]==2. for k in description.STATS)
    if expected==5:assert set(days[-5:])==set(obs.trade_date)
    bundle=build_bundle(result)
    assert bundle['schema_version']=='research_description_bundle_v1'
    assert bundle['conclusion_type']==('descriptive_result' if expected else 'insufficient_conditions')
    assert 'findings' not in bundle and 'sample_count' not in bundle
    report=render_report(bundle)
    assert '倍数' in report and 'coverage-counts' in report and 'quantile-overview' in report
    assert '<script' not in report and SOURCE['snapshot_sha256'] in report


def test_linear_quantiles_and_missing_calendar_do_not_shift():
    f,days=material(26)
    f=f[~((f.stock_code=='B') & (f.trade_date==days[22]))]
    result,obs=analyze(f,days)
    a=result['statistics'][0]
    values=obs.loc[obs.stock_code=='A','value']
    assert a['q25']==float(values.quantile(.25,interpolation='linear'))
    b=result['coverage'][1]
    assert b['valid_count']==2 and b['excluded']['invalid_volume_window']==4
    assert result['coverage'][0]['valid_count']==6


@pytest.mark.parametrize('change',['coverage','unit','null','source','quantile','definition','extra'])
def test_description_contract_rejects_inconsistent_result(change):
    result,_=analyze(*material(21))
    if change=='coverage':result['coverage'][0]['valid_count']+=1
    elif change=='unit':result['unit']='percent'
    elif change=='null':result['statistics'][0]['mean']=None
    elif change=='source':result['source_ref']['snapshot_sha256']='broken'
    elif change=='quantile':result['statistics'][0]['q25']=3.
    elif change=='definition':result['definition_ref']['definition_hash']='0'*64
    else:result['outcome']=0
    with pytest.raises(ValueError):build_bundle(result)


def test_report_escapes_object_and_source_text():
    f,days=material(21);f['stock_code']=f['stock_code'].replace({'A':'<script>alert(1)</script>'})
    result,_=analyze(f,days);result['source_ref']['availability']='<img src=x onerror=alert(1)>'
    report=render_report(build_bundle(result))
    assert '<script>' not in report and '<img src=x' not in report
    assert '&lt;script&gt;' in report


def test_floating_point_roundoff_is_not_an_invalid_summary():
    result,obs=analyze(*material(21))
    result['statistics'][0]['mean']=math.nextafter(result['statistics'][0]['max'],math.inf)
    description.validate_observations(result,obs)


def desc_spec(days):
    return dict(execution.DESCRIPTION_FIXED,symbols=['A','B'],calendar=days,availability='unknown; retrospective only')


def stage(tmp_path,n=21):
    f,days=material(n);snapshot=tmp_path/'snapshot.parquet';f.to_parquet(snapshot,index=False)
    source=dict(SOURCE,snapshot_sha256=execution.digest(snapshot))
    result,obs=description.analyze(f,days,source_ref=source)
    folder=tmp_path/'staging';folder.mkdir()
    obs.to_parquet(folder/'observations.parquet',index=False)
    execution.write_json(folder/'result.json',result)
    bundle=build_bundle(result);execution.write_json(folder/'bundle.json',bundle)
    (folder/'report.html').write_text(render_report(bundle),encoding='utf-8')
    resolved=dict(spec=desc_spec(days),snapshot_sha256=source['snapshot_sha256'],code={})
    # Match the code-ref binding used by the real worker, without running one.
    from app.research_lab.planning import seal
    result['source_ref']['execution_code_ref']=seal({})
    execution.write_json(folder/'result.json',result)
    bundle=build_bundle(result);execution.write_json(folder/'bundle.json',bundle)
    (folder/'report.html').write_text(render_report(bundle),encoding='utf-8')
    execution.write_json(tmp_path/'resolved.json',resolved)
    return result,obs


@pytest.mark.parametrize('change',['observations','bundle','report','extra','source','scope','duplicate','wrong_date','nonfinite'])
def test_safe_stage_rejects_tampering(tmp_path,change):
    result,obs=stage(tmp_path)
    folder=tmp_path/'staging'
    if change=='observations':
        obs.loc[0,'value']=9.;obs.to_parquet(folder/'observations.parquet',index=False)
    elif change=='bundle':execution.write_json(folder/'bundle.json',{})
    elif change=='report':(folder/'report.html').write_text('<script>bad</script>')
    elif change=='extra':(folder/'unapproved.txt').write_text('extra')
    elif change=='source':
        result['source_ref']['snapshot_sha256']='c'*64;execution.write_json(folder/'result.json',result)
    elif change=='scope':
        result['scope']['calendar']=result['scope']['calendar'][:-1];execution.write_json(folder/'result.json',result)
    elif change=='duplicate':
        obs.iloc[1]=obs.iloc[0];obs.to_parquet(folder/'observations.parquet',index=False)
    elif change=='wrong_date':
        obs.loc[0,'trade_date']=result['scope']['calendar'][0];obs.to_parquet(folder/'observations.parquet',index=False)
    else:
        obs.loc[0,'value']=float('inf');obs.to_parquet(folder/'observations.parquet',index=False)
    with pytest.raises(ValueError):execution._validate_stage(tmp_path,method=DESCRIPTION)
    assert not (tmp_path/'published').exists()


def test_exact_publication_and_hashes(tmp_path):
    stage(tmp_path)
    execution._validate_stage(tmp_path,method=DESCRIPTION)
    state={};execution._publish(tmp_path,state,method=DESCRIPTION)
    assert state['status']=='succeeded'
    assert set(state['artifacts'])=={'observations.parquet','result.json','bundle.json','report.html'}
    assert all(execution.digest(tmp_path/'published'/n)==h for n,h in state['artifacts'].items())
    assert not (tmp_path/'staging').exists()


def test_linked_artifact_is_never_published(tmp_path):
    stage(tmp_path)
    report=tmp_path/'staging/report.html';target=tmp_path/'untrusted.html'
    report.rename(target);report.symlink_to(target)
    with pytest.raises(ValueError,match='artifact'):execution._publish(tmp_path,{},method=DESCRIPTION)
    assert not (tmp_path/'published').exists()


def test_descriptor_rejects_association_parameters_and_unknown_method():
    _,days=material(21);spec=desc_spec(days);execution.validate_spec(spec)
    for field in ['threshold','horizon','bootstrap','seed','block_days']:
        with pytest.raises(ValueError):execution.validate_spec(dict(spec,**{field:0}))
    with pytest.raises(ValueError):execution.validate_spec(dict(spec,method='unknown'))
