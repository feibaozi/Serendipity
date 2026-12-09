"""QDC inputs for the market-environment note. Cache aggregates by verified package version."""
import io
import json
from functools import lru_cache
from threading import Lock

import numpy as np
import pandas as pd

from .qdc_charts import _verified_bytes

INDEX = "cn_index_1d/full"
BARS = "cn_daily_full/full"
CHANGE = "cn_mainflow_1d/full"
FACTOR = "cn_adj_factor/full"
BOND = "cn_rate_cn/bond_yield/full"
MACRO = "cn_macro_monthly/econ_indicator/full"
MARGIN = "cn_margin/margin/full"
GLOBAL = "imai_macro/macro_intl_daily/full"
PANELS = {
    "mkt-overview": ("指数、沪深宽度与成交额", [INDEX,BARS,CHANGE,FACTOR]),
    "mkt-bonds": ("中国国债收益率与期限利差", [BOND]),
    "mkt-shibor": ("1 周 Shibor", ["cn_rate_cn/shibor/full"]),
    "mkt-economy": ("工业、社零与投资同比", [MACRO]),
    "mkt-industry": ("申万一级行业上涨比例", ["cn_sw_index/index_daily/full"]),
    "mkt-margin": ("融资余额与 20 日变化", [MARGIN]),
    "mkt-fx": ("离岸美元兑人民币 USD/CNH", ["cn_fx_1d/full"]),
    "mkt-dollar": ("美元广义指数", [GLOBAL]),
    "mkt-us10": ("美国 10 年期国债收益率", [GLOBAL]),
}
A_SHARE = r"(?:(?:600|601|603|605|688)\d{3}\.XSHG|(?:000|001|002|003|300|301)\d{3}\.XSHE)"
_read_lock = Lock()


def files(root, directory):
    sku, prefix = directory.split("/", 1)
    parts = json.loads((root/sku/".sku.json").read_text("utf-8"))["parts"]
    items = tuple((root/sku/k,v["sha256"],(root/sku/k).stat().st_mtime_ns) for k,v in sorted(parts.items())
                  if k.rpartition("/")[0] == prefix and k.endswith(".parquet"))
    if not items:
        raise ValueError("missing " + directory)
    return items


def frame(parts, columns):
    return pd.concat([pd.read_parquet(io.BytesIO(_verified_bytes(path,digest)),columns=columns.split())
                      for path,digest,_ in parts], ignore_index=True)


def dates(ts):
    return pd.to_datetime(ts,unit="ms",utc=True).dt.tz_convert("Asia/Shanghai").dt.strftime("%Y-%m-%d")


def overview(parts):
    idx = frame(parts[0],"ts symbol close")
    codes = {"000300.XSHG":"沪深300","000905.XSHG":"中证500","000852.XSHG":"中证1000"}
    idx = idx[idx.symbol.isin(codes)]
    closes = idx.pivot(index="ts",columns="symbol",values="close").rename(columns=codes)
    closes.index = dates(closes.index.to_series())
    bars = frame(parts[1],"ts symbol close volume amount")
    bars["day"] = dates(bars.ts)
    a = bars.symbol.str.fullmatch(A_SHARE)
    bj = bars.symbol.str.fullmatch(r"(?:[48]\d{5}|920\d{3})\.XBSE")
    traded = (bars.volume>0) & (bars.close>0)
    amounts = bars[(a|bj)&traded & (bars.amount>=0)].copy()
    amounts["venue"] = amounts.symbol.str[-4:]
    amounts = amounts.pivot_table(index="day",columns="venue",values="amount",aggfunc="sum")
    amount = amounts[["XSHG","XSHE","XBSE"]].sum(axis=1,min_count=3)/1e8
    active = bars[a & traded][["day","symbol"]]
    pct = frame(parts[2],"trade_date symbol pct_chg").rename(columns={"trade_date":"day"})
    pct["day"] = pct.day.astype(str)
    active = active.merge(pct,on=["day","symbol"],how="left",validate="one_to_one")
    adj = frame(parts[3],"d symbol hfq_factor").sort_values(["symbol","d"])
    prior = adj.groupby("symbol").hfq_factor.shift()
    events = adj.loc[prior.notna() & adj.hfq_factor.ne(prior),["d","symbol"]].rename(columns={"d":"day"})
    events["day"] = events.day.astype(str)
    active = active.merge(events.drop_duplicates().assign(ex=True),on=["day","symbol"],how="left")
    valid = active[np.isfinite(active.pct_chg) & active.ex.isna()].copy()
    valid["venue"] = valid.symbol.str[-4:]
    g = valid.groupby("day")
    counts = g.size()
    venues = valid.groupby(["day","venue"]).size().unstack()
    out = closes.copy()
    out["上涨家数"] = valid.pct_chg.gt(0).groupby(valid.day).sum()
    out["平盘"] = valid.pct_chg.eq(0).groupby(valid.day).sum()
    out["沪有效"],out["深有效"] = venues.XSHG,venues.XSHE
    out["有效分母"] = counts
    out["剔除数"] = active.groupby("day").size()-counts
    out["上涨占比"] = (100*out["上涨家数"]/counts).where((venues.XSHG>0)&(venues.XSHE>0))
    out["5日均值"] = out["上涨占比"].rolling(5).mean()
    out["成交额"] = amount
    out["相对前20日"] = amount/amount.shift().rolling(20).mean()
    return out


@lru_cache(maxsize=12)
def calculate(key, parts):
    title, sources = PANELS[key]
    unit, freq = "%","daily"
    if key == "mkt-overview":
        df=overview(parts)
        note="宽度仅沪深普通 A 股。分母为当日有成交、有收盘及有效源表涨跌幅，并剔除已知复权因子变动日的股票数；含平盘。成交额单列沪深北 A 股，单位亿元，量比为当日除以前 20 日均额。"
        unit,primary="指数点","沪深300"
    elif key=="mkt-bonds":
        d=frame(parts[0],"date curve tenor yield")
        df=d[d.curve.eq("中债国债收益率曲线") & d.tenor.isin(["1年","10年"])].pivot(index="date",columns="tenor",values="yield")
        df["10年减1年（bp）"]=(df["10年"]-df["1年"])*100
        primary,note="10年","中债国债到期收益率；期限利差按同日 10 年减 1 年计算。"
    elif key=="mkt-economy":
        d=frame(parts[0],"indicator sub_field period_kind value_yoy ref_date publish_date src_url")
        name=d.sub_field.str.split("|",regex=False).str[-1]
        fields={}
        for ind,sub,period,label in [("industrial_output","规模以上工业增加值","month","工业当月"),("retail_sales","社会消费品零售总额","month","社零当月"),("fixed_asset_inv","固定资产投资（不含农户）","ytd","投资累计")]:
            z=d[(d.indicator==ind)&(name==sub)&(d.period_kind==period)].dropna(subset=["value_yoy","publish_date"]).set_index("publish_date")
            fields[label]=z.value_yoy
            fields[label+"统计期"]=z.ref_date.astype(str)
            fields[label+"来源"]=z.src_url
        df=pd.DataFrame(fields)
        primary,note,freq="工业当月","横轴为公布日。工业、社零取当月同比，投资取年内累计同比；逐点保留统计期与原文。","monthly"
    elif key=="mkt-industry":
        d=frame(parts[0],"trade_day index_code index_type pct_chg")
        d=d[d.index_type.eq("一级行业")].pivot(index="trade_day",columns="index_code",values="pct_chg")
        df=pd.DataFrame({"有效行业":d.count(axis=1),"上涨行业":d.gt(0).sum(axis=1)})
        primary,note="上涨占比","上涨一级行业数 ÷ 当日有效一级行业数，含平盘。"
        df[primary]=100*df["上涨行业"]/df["有效行业"]
    elif key=="mkt-margin":
        d=frame(parts[0],"trade_date exchange_id rzye").pivot(index="trade_date",columns="exchange_id",values="rzye")/1e8
        df=pd.DataFrame({"沪深":d.SSE+d.SZSE,"北交所":d.BSE})
        for venue in ["沪深","北交所"]:
            df[venue+"20日变化"]=df[venue].diff(20)
        primary,note,unit="沪深","融资余额；沪深按同日相加，北交所单列。20 日变化为余额差。","亿元"
    else:
        if key=="mkt-shibor":
            d=frame(parts[0],"date tenor rate"); df=d[d.tenor=="1W"].set_index("date")[["rate"]]
            note="境内银行间一周拆借报价利率。"
        elif key=="mkt-fx":
            d=frame(parts[0],"date symbol close"); df=d[d.symbol=="USDCNH"].set_index("date")[["close"]]
            unit,note="CNH/USD","每美元兑离岸人民币收盘价；只使用 USDCNH。"
        else:
            code="DGS10" if key=="mkt-us10" else "DTWEXBGS"
            d=frame(parts[0],"ref_date available_date series_id value unit");d=d[d.series_id==code].dropna(subset=["ref_date","value"])
            df=d.set_index("ref_date")[["value","available_date"]].copy()
            df["available_date"]=df.available_date.astype(str)
            unit,note=str(d.unit.iloc[-1]),"横轴为美国观察日，逐点附来源给出的国内可用日期。"
        primary=df.columns[0]
    df=df.sort_index()
    if df.empty or df.index.has_duplicates: raise ValueError("ambiguous market dates: "+key)
    df["value"]=df[primary]
    if key=="mkt-economy":
        df["value"]=df[["工业当月","社零当月","投资累计"]].bfill(axis=1).iloc[:,0]
    df["quality_excluded"]=df.value.isna()
    df["trade_date"]=df.index.astype(str)
    points=json.loads(df.to_json(orient="records",double_precision=12))
    good=df[df.value.notna()]
    excluded=[p for p in points if p["quality_excluded"]]
    return dict(series=key,title=title,unit=unit,frequency=freq,window="all",synthetic=False,mode_label="QDC 本地只读",note=note,
                source_binding={"source_id":"QDC/"+", ".join(sources),"primary":primary},points=points,
                excluded_points=excluded,excluded_count=len(excluded),valid_point_count=len(good),
                source_latest_trade_date=points[-1]["trade_date"],valid_latest_trade_date=str(good.index[-1]),
                excluded_latest_trade_date=excluded[-1]["trade_date"] if excluded else None)


def read(root,key):
    with _read_lock:
        return calculate(key,tuple(files(root,s) for s in PANELS[key][1])).copy()
