"""Evidence and QDC panels for the reviewed Ascend chain."""
from functools import lru_cache
from threading import Lock

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import io
import json

from .market_charts import dates, files
from .qdc_charts import _verified_bytes

INCOME = "cn_fin_statements/income/full"
CASH = "cn_fin_statements/cashflow/full"
BALANCE = "cn_fin_statements/balance/full"
SEGMENT = "cn_revenue_segment/full"
DC = "cn_board/dc_daily/full"
THS = "cn_board/ths_daily/full"
INDEX = "cn_index_1d/full"
SW = "cn_sw_index/index_daily/full"
MEMBERS = "cn_board/dc_member/full"
CHANGES = "cn_mainflow_1d/full"
PANELS = {
    "asc-events": ("节点事件时间线", ["imai_news/full","news_flash/full"]),
    "asc-mix": ("天亿马 · 公司业务结构", [SEGMENT,INCOME]),
    "asc-tym": ("天亿马 · 公司经营趋势", [INCOME,CASH,BALANCE]),
    "asc-telecom": ("中国电信 · 集团经营背景", [INCOME,CASH,BALANCE]),
    "asc-theme": ("昇腾主题 · 市场表现", [DC,THS,INDEX,MEMBERS,CHANGES]),
    "asc-industry": ("申万行业对照", [SW,INDEX]),
}
LOCK = Lock()
INDUSTRIES = ["半导体","计算机设备","通信设备","软件开发","IT服务Ⅱ"]
CODE = {"asc-tym":"301178","asc-telecom":"601728"}
OFFICIAL = [
    ("2026-03-02","2026-03-02","华为","芯片与系统","Atlas 950 SuperPoD 全球发布","厂商发布","https://www.huawei.com/en/news/2026/3/mwc-superpod-ai"),
    ("2026-09-17","2026-09-17","华为","系统互联、软件生态","Atlas 960E SuperPoD 发布；厂商披露 CANN 开源进展","厂商发布","https://www.huawei.com/en/news/2026/9/hc-ascend960-supernode"),
    ("2026-10-29","2026-10-29","湖北科投","集群部署","武汉昇腾 950DT 超节点集群上线","媒体报道上线","https://www.cls.cn/detail/2518883"),
    ("2026-11-13","2026-11-16","电信汕头分公司、华为、天亿马","集群部署","汕头昇腾 950DT 词元出海集群举行启用仪式","地方项目启用","https://www.shantou.gov.cn/cnst/ywdt/styw/content/post_2585143.html"),
]


def load(parts, columns, filters=None):
    dfs=[]
    for path,digest,_ in parts:
        table=pq.read_table(io.BytesIO(_verified_bytes(path,digest)),columns=columns.split(),filters=filters)
        dfs.append(table.to_pandas())
    return pd.concat(dfs,ignore_index=True)


def events(parts):
    rows=[dict(trade_date=day,known=known,主体=who,节点=node,事件=title,阶段=stage,url=url,records=[])
          for day,known,who,node,title,stage,url in OFFICIAL]
    # Add coverage only to reviewed event identities. Later stages require separate review.
    for i,group in enumerate(parts):
        date,text=("publish_time","body") if i==0 else ("ts","content")
        cols=f"source {date} title {text}"+(" news_id origin_news_id content_hash" if i==0 else "")
        for path,digest,_ in group:
            for batch in pq.ParquetFile(io.BytesIO(_verified_bytes(path,digest))).iter_batches(columns=cols.split(),batch_size=8192):
                d=batch.to_pandas()
                day=d[date].astype(str).str[:10]
                d=d[day.isin(["2026-10-29","2026-11-16","2026-11-17"])]
                for rec in d.to_dict("records"):
                    content=str(rec.get(text) or "")
                    headline=str(rec.get("title") or "")
                    copy=headline+" "+content
                    if "950DT" not in copy: continue
                    if "武汉" in copy and "上线" in copy and str(rec[date])[:10]=="2026-10-29": event=rows[2]
                    elif "词元出海" in copy and "启用" in copy and str(rec[date])[:10] in ("2026-11-16","2026-11-17"): event=rows[3]
                    else: continue
                    event["records"].append(dict(table=path.parent.parent.name,source=rec["source"],published=str(rec[date]),
                        title=headline or content[:80],id=str(rec.get("news_id") or ""),origin=str(rec.get("origin_news_id") or "")))
    for row in rows:
        row["value"]=1
    return pd.DataFrame(rows).set_index("trade_date"),"已复核事件；展开报道可回查转载。实际负载、复购与项目回款仍待披露。","事件"


def mix(parts):
    d=load(parts[0],"symbol report_date category_type main_business_composition operating_revenue revenue_ratio gross_margin",[("symbol","=","301178"),("category_type","=","按产品分类")])
    d=d[d.main_business_composition.isin(["算力服务","算力与信息设备销售"])]
    notice=load(parts[1],"report_date notice_date",[("SECURITY_CODE","=","301178")])
    d["report_date"]=d.report_date.astype(str)
    notice["report_date"]=notice.report_date.astype(str)
    d=d.merge(notice,on="report_date",validate="many_to_one")
    fields={}
    for name,g in d.groupby("main_business_composition"):
        g=g.set_index("notice_date")
        fields[name+"收入"]=g.operating_revenue/10000
        fields[name+"占比"]=g.revenue_ratio*100
        fields[name+"毛利率"]=g.gross_margin*100
        fields["报告期"]=g.report_date.astype(str)
    df=pd.DataFrame(fields)
    df["value"]=df["算力服务收入"]
    return df,"公司级中报 · 按产品分类；仅列两项算力业务。汕头项目收入、利用率与回款均待独立披露。","万元"


def accounts(key,parts):
    dfs=[]
    for part,field,label in zip(parts,["OPERATE_INCOME","SALES_SERVICES","ACCOUNTS_RECE"],["营收","销售收现","应收账款"]):
        d=load(part,"report_date notice_date "+field,[("SECURITY_CODE","=",CODE[key])]).set_index(["report_date","notice_date"])
        dfs.append((d[field]/1e8).rename(label))
    df=pd.concat(dfs,axis=1).sort_index().reset_index()
    # Derive a discrete quarter only from adjacent periods within the same year.
    quarter=pd.to_datetime(df.report_date).dt.to_period("Q")
    for label in ["营收","销售收现"]:
        cumul=df[label].copy()
        df[label]=cumul.diff().where(quarter.eq(quarter.shift()+1)).where(quarter.dt.quarter!=1,cumul)
    df["报告期"]=df.report_date.astype(str)
    df["value"]=df["营收"]
    return df.drop(columns="report_date").set_index("notice_date"),"横轴为公告日；营收和销售收现为单季度，应收账款为期末余额。仅反映公司整体。","亿元"


def prices(parts,industry):
    idx=load(parts[1 if industry else 2],"ts close",[("symbol","=","000300.XSHG")])
    idx.index=dates(idx.ts)
    result={"沪深300":idx.close}
    if industry:
        d=load(parts[0],"trade_day index_name close",[("index_name","in",INDUSTRIES)])
        for name,g in d.groupby("index_name"):
            result[name]=g.set_index(g.trade_day.astype(str)).close
    else:
        for part,code,label in zip(parts[:2],["BK0995.DC","886058.TI"],["东方财富昇腾","同花顺昇腾"]):
            cols="trade_date close"+(" amount" if code.endswith("DC") else "")
            d=load(part,cols,[("ts_code","=",code)])
            d.index=d.trade_date.astype(str)
            result[label]=d.close
            if "amount" in d: result["成交额"]=d.amount/1e8
        members=load(parts[3],"trade_date con_code",[("ts_code","=","BK0995.DC")])
        members["symbol"]=members.con_code.str.replace(r"\.SH$",".XSHG",regex=True).str.replace(r"\.SZ$",".XSHE",regex=True).str.replace(r"\.BJ$",".XBSE",regex=True)
        changes=load(parts[4],"trade_date symbol pct_chg",[("symbol","in",members.symbol.unique().tolist())])
        for data in (members,changes):
            data["trade_date"]=data.trade_date.astype(str)
        m=members.merge(changes,on=["trade_date","symbol"],how="left",validate="one_to_one")
        m.index=m.trade_date.astype(str)
        g=m.groupby(level=0)
        result["快照成分"]=g.size()
        result["有效分母"]=g.pct_chg.count()
        result["上涨家数"]=m.pct_chg.gt(0).groupby(level=0).sum()
        result["上涨占比"]=100*result["上涨家数"]/result["有效分母"].replace(0,np.nan)
    df=pd.DataFrame(result)
    df["value"]=df["沪深300"]
    return df,("行业与主题均属市场定价；曲线按区间首日归一。" if industry else "主题成分按东方财富当日快照，含平盘，缺快照留空。行情与成分归类不证明供应关系。"),"指数点"


@lru_cache(maxsize=9)
def calculate(key,parts):
    if key=="asc-events": df,note,unit=events(parts)
    elif key=="asc-mix": df,note,unit=mix(parts)
    elif key in CODE: df,note,unit=accounts(key,parts)
    else: df,note,unit=prices(parts,key=="asc-industry")
    df=df.sort_index()
    if df.empty or df.index.has_duplicates:raise ValueError("missing or ambiguous Ascend observations")
    df["trade_date"]=df.index.astype(str)
    df["quality_excluded"]=df.value.isna()
    points=json.loads(df.to_json(orient="records",double_precision=12))
    gaps=[p for p in points if p["quality_excluded"]]
    return dict(series=key,title=PANELS[key][0],unit=unit,frequency="event" if key=="asc-events" else "report" if key in (*CODE,"asc-mix") else "daily",
        window="all",synthetic=False,mode_label="QDC 与节点来源",note=note,source_binding={"source_id":", ".join(PANELS[key][1])},
        points=points,valid_point_count=len(points)-len(gaps),excluded_points=gaps,excluded_count=len(gaps),
        source_latest_trade_date=points[-1]["trade_date"],valid_latest_trade_date=str(df[df.value.notna()].index[-1]),
        excluded_latest_trade_date=gaps[-1]["trade_date"] if gaps else None)


def read(root,key):
    with LOCK:
        return calculate(key,tuple(files(root,s) for s in PANELS[key][1])).copy()
