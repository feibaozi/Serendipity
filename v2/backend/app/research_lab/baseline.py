"""Fixed daily volume association baseline, not a trading backtest."""
import numpy as np
import pandas as pd
from .metrics import adjusted_close_return_5, volume_ratio_20, volume_ratio_ge_2

VERSION='daily_volume_association_v1'


def samples(frame, calendar):
    ratios,_=volume_ratio_20(frame,calendar)
    outcomes,_=adjusted_close_return_5(frame,calendar)
    ratio_values={(r.stock_code,r.trade_date):r.ratio for r in ratios.itertuples(index=False)}
    outcome_values={(r.stock_code,r.trade_date):r.outcome for r in outcomes.itertuples(index=False)}
    rows=[];excluded={'boundary':0,'invalid_window':0}
    # Only this association method intersects the independent metric populations.
    for code,_ in frame.groupby('stock_code',sort=True):
        for i,day in enumerate(calendar):
            if i<20 or i+5>=len(calendar):
                excluded['boundary']+=1;continue
            key=(code,day)
            if key not in ratio_values or key not in outcome_values:
                excluded['invalid_window']+=1;continue
            ratio=ratio_values[key];outcome=outcome_values[key]
            rows.append(dict(stock_code=code,trade_date=day,ratio=ratio,outcome=outcome,event=volume_ratio_ge_2(ratio)))
    return pd.DataFrame(rows,columns=['stock_code','trade_date','ratio','outcome','event']),excluded


def difference(s):
    differences=[]
    for _,g in s.groupby('stock_code'):
        a=g.loc[g.event,'outcome'];b=g.loc[~g.event,'outcome']
        if len(a)==0 or len(b)==0:return None
        differences.append(float(a.mean()-b.mean()))
    return float(np.mean(differences)) if differences else None


def analyze(frame,calendar):
    s,excluded=samples(frame,calendar)
    groups=[]
    for (code,event),g in s.groupby(['stock_code','event']):
        groups.append(dict(stock_code=code,event=bool(event),n=len(g),mean_pct=float(g.outcome.mean()),median_pct=float(g.outcome.median()),q25_pct=float(g.outcome.quantile(.25)),q75_pct=float(g.outcome.quantile(.75))))
    effect=difference(s);draws=[];rng=np.random.default_rng(20261116)
    # Shared moving date blocks preserve contemporaneous stock dependence.
    days=sorted(s.trade_date.unique());n=len(days)
    if effect is not None and n>=10:
        indexed={d:s[s.trade_date==d] for d in days}
        for _ in range(1000):
            starts=rng.integers(0,n-10+1,size=(n+9)//10)
            picked=[days[j] for start in starts for j in range(start,start+10)][:n]
            value=difference(pd.concat([indexed[d] for d in picked],ignore_index=True))
            if value is not None:draws.append(value)
    interval=[float(v) for v in np.quantile(draws,[.025,.975])] if len(draws)>=900 else None
    return dict(version=VERSION,execution_status='succeeded',validation_status='exploratory',
        conclusion='insufficient_conditions' if effect is None else 'exploratory_only',
        sample_count=len(s),excluded=excluded,groups=groups,difference_pct=effect,interval_pct=interval,
        bootstrap_valid=len(draws),bootstrap_total=1000,seed=20261116,block_days=10,
        limitations=['Selected three stocks, not market representative','Historical availability unverified; no causal or executable-return claim','Fixed block length; interval coverage not independently validated'])
