import numpy as np
import pandas as pd
import pytest
from app.research_lab.baseline import analyze, samples


def frame():
    days=pd.bdate_range('2025-01-01',periods=60).strftime('%Y-%m-%d').tolist()
    return pd.DataFrame([dict(stock_code='X',trade_date=d,close=100.,volume=300. if i==25 else 100.,adj_factor=1.) for i,d in enumerate(days)]),days


def test_signal_excludes_today_and_adjusts_returns():
    f,d=frame();f.loc[30,'close']=50;f.loc[30,'adj_factor']=2
    s,_=samples(f,d)
    r=s[s.trade_date==d[25]].iloc[0]
    assert r.ratio==3 and r.outcome==0 and r.event


def test_missing_date_does_not_shift_horizon():
    f,d=frame();f=f[f.trade_date!=d[30]]
    s,excluded=samples(f,d)
    assert d[25] not in set(s.trade_date)
    assert excluded['invalid_window']>0


def test_duplicate_rejected():
    f,d=frame()
    with pytest.raises(ValueError,match='duplicate'): samples(pd.concat([f,f.iloc[:1]]),d)


def test_constant_outcome_and_reproduction():
    f,d=frame();a=analyze(f,d);b=analyze(f,d)
    assert a==b and a['difference_pct']==0
    assert a['interval_pct'] is None  # Rare events invalidate many bootstrap draws.


def test_absent_events_is_not_zero_effect():
    f,d=frame();f['volume']=100
    a=analyze(f,d)
    assert a['difference_pct'] is None and a['conclusion']=='insufficient_conditions'


def test_known_effect_is_computed_not_inferred():
    f,d=frame();f.loc[30,'close']=110
    s,_=samples(f,d)
    assert s.loc[s.event,'outcome'].iloc[0]==pytest.approx(10)


def test_nonfinite_window_is_excluded():
    f,d=frame();f.loc[24,'volume']=np.nan
    s,_=samples(f,d)
    assert d[25] not in set(s.trade_date)
