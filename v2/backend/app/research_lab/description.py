"""Fixed, retrospective volume-ratio description. No outcomes or hypothesis testing."""
import math
import re

import pandas as pd

from .admission import DESCRIPTION, calendar_ready, definition_refs
from .metrics import volume_ratio_20
from .planning import seal

STATS=('mean','median','min','q25','q75','max')
LIMITATIONS=['仅描述所选股票和区间，不代表全市场。',
    '历史真实可得时间仍依来源声明，描述不证明可交易性或因果。',
    '分位数为样本线性插值，不是置信区间；单个观测不能说明稳定性。']


def statistics(values):
    if not len(values):return {k:None for k in STATS}
    return dict(mean=float(values.mean()),median=float(values.median()),min=float(values.min()),
        q25=float(values.quantile(.25,interpolation='linear')),
        q75=float(values.quantile(.75,interpolation='linear')),max=float(values.max()))


def analyze(frame,calendar,*,source_ref):
    ratios,_=volume_ratio_20(frame,calendar)
    observations=ratios.rename(columns={'ratio':'value'}).astype(
        {'stock_code':'string','trade_date':'string','value':'float64'})
    scope=dict(symbols=sorted(frame.stock_code.unique().tolist()),calendar=list(calendar))
    coverage=[];summaries=[]
    for code in scope['symbols']:
        values=observations.loc[observations.stock_code==code,'value']
        coverage.append(dict(stock_code=code,candidate_count=len(calendar),valid_count=len(values),
            excluded=dict(insufficient_history=min(20,len(calendar)),
                invalid_volume_window=max(0,len(calendar)-20)-len(values))))
        summaries.append(dict(stock_code=code,n=len(values),**statistics(values)))
    result=dict(schema_version='daily_metric_description_result_v1',method=DESCRIPTION,
        execution_status='succeeded',validation_status='exploratory',definition_ref=definition_refs(DESCRIPTION)[0],
        scope=scope,scope_ref=seal(scope),source_ref=dict(source_ref),sample_policy='ratio_only',
        unit='multiple',quantile_interpolation='linear',observation_count=len(observations),
        coverage=coverage,statistics=summaries,limitations=list(LIMITATIONS))
    validate_observations(result,observations)
    return result,observations


def validate_result(result):
    required={'schema_version','method','execution_status','validation_status','definition_ref','scope','scope_ref',
        'source_ref','sample_policy','unit','quantile_interpolation','observation_count','coverage','statistics','limitations'}
    if set(result)!=required:raise ValueError('description result fields mismatch')
    if (result['schema_version']!='daily_metric_description_result_v1' or result['method']!=DESCRIPTION or
        result['execution_status']!='succeeded' or result['validation_status']!='exploratory' or
        result['definition_ref']!=definition_refs(DESCRIPTION)[0] or result['sample_policy']!='ratio_only' or
        result['unit']!='multiple' or result['quantile_interpolation']!='linear'):
        raise ValueError('description definition or unit mismatch')
    scope=result['scope'];source=result['source_ref']
    if (set(scope)!={'symbols','calendar'} or not scope['symbols'] or
        any(not isinstance(c,str) or not c for c in scope['symbols']) or
        scope['symbols']!=sorted(set(scope['symbols'])) or not calendar_ready(DESCRIPTION,scope['calendar']) or
        result['scope_ref']!=seal(scope)):
        raise ValueError('description scope mismatch')
    if (set(source)!={'snapshot_sha256','execution_code_ref','availability'} or
        any(not isinstance(source[k],str) or not re.fullmatch('[0-9a-f]{64}',source[k]) for k in ['snapshot_sha256','execution_code_ref']) or
        not isinstance(source['availability'],str) or not source['availability'].strip()):
        raise ValueError('description source mismatch')
    if not isinstance(result['limitations'],list) or any(not isinstance(v,str) for v in result['limitations']):
        raise ValueError('description limitations mismatch')
    count=result['observation_count']
    if type(count) is not int or count<0:raise ValueError('invalid observation count')
    if (len(result['coverage'])!=len(scope['symbols']) or len(result['statistics'])!=len(scope['symbols'])):
        raise ValueError('description stock coverage mismatch')
    total=0
    for code,c,s in zip(scope['symbols'],result['coverage'],result['statistics']):
        if (set(c)!={'stock_code','candidate_count','valid_count','excluded'} or
            set(s)!={'stock_code','n',*STATS} or c['stock_code']!=code or s['stock_code']!=code or
            set(c['excluded'])!={'insufficient_history','invalid_volume_window'}):
            raise ValueError('description group contract mismatch')
        numbers=[c['candidate_count'],c['valid_count'],s['n'],*c['excluded'].values()]
        if (any(type(v) is not int or v<0 for v in numbers) or c['candidate_count']!=len(scope['calendar']) or
            c['excluded']['insufficient_history']!=20 or c['valid_count']!=s['n'] or
            c['valid_count']+sum(c['excluded'].values())!=c['candidate_count']):
            raise ValueError('description exclusions inconsistent')
        values=[s[k] for k in STATS]
        if not s['n']:
            if any(v is not None for v in values):raise ValueError('empty statistics must be null')
        else:
            if any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in values):
                raise ValueError('invalid description statistic')
            ordered=[s['min'],s['q25'],s['median'],s['q75'],s['max']]
            le=lambda a,b:a<=b or math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
            if not (all(le(a,b) for a,b in zip(ordered,ordered[1:])) and le(s['min'],s['mean']) and le(s['mean'],s['max'])):
                raise ValueError('description quantiles inconsistent')
            if s['n']==1 and not all(math.isclose(v,values[0],rel_tol=1e-12,abs_tol=1e-12) for v in values):
                raise ValueError('single observation statistics mismatch')
        total+=s['n']
    if total!=count:raise ValueError('description observation count inconsistent')


def validate_observations(result,observations):
    validate_result(result)
    if (list(observations.columns)!=['stock_code','trade_date','value'] or
        len(observations)!=result['observation_count'] or observations.isna().any().any() or
        observations.duplicated(['stock_code','trade_date']).any()):
        raise ValueError('description observations inconsistent')
    scope=result['scope']
    if (not observations.stock_code.isin(scope['symbols']).all() or
        not observations.trade_date.isin(scope['calendar'][20:]).all() or
        any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in observations.value)):
        raise ValueError('description observation value or scope invalid')
    for s in result['statistics']:
        values=observations.loc[observations.stock_code==s['stock_code'],'value']
        expected=statistics(values)
        if len(values)!=s['n'] or any((expected[k] is None)!=(s[k] is None) or
                expected[k] is not None and not math.isclose(expected[k],s[k],rel_tol=1e-12,abs_tol=1e-12) for k in STATS):
            raise ValueError('description statistics do not match observations')
