"""Read verified QDC price series from the local dataset packages."""
import hashlib
import io
import json
import math
import re
from datetime import datetime, timezone, timedelta
from functools import lru_cache


FUTURES = "us_futures_1d/full/all.parquet"
MONTHLY = "cmo_commodity/prices/full/all.parquet"
SERIES = {
    "gc-qdc": (FUTURES, "GC", "黄金期货 GC", "来源原值"),
    "cl-qdc": (FUTURES, "CL", "原油期货 CL", "来源原值"),
    "bz-qdc": (FUTURES, "BZ", "布伦特原油期货 BZ", "来源原值"),
    "gold-month": (MONTHLY, "Gold", "黄金月均价", "($/troy oz)"),
    "brent-month": (MONTHLY, "Crude oil, Brent", "Brent 月均价", "($/bbl)"),
    "wti-month": (MONTHLY, "Crude oil, WTI", "WTI 月均价", "($/bbl)"),
}

CONT = "cn_futures_1d/main_cont/full/all.parquet"
CN_BARS = "cn_futures_1d/bars/full/*.parquet"
OPT = "cn_opt_commodity_1d/bars/full/*.parquet"
BASIS = "cn_spot_basis/bars/full/all.parquet"
MACRO = "imai_macro/macro_intl_daily/full/all.parquet"
EIA = "imai_eia/eia_obs/full/all.parquet"
IV = "cn_opt_commodity_1d/gold_monthly_iv/full/all.parquet"
ETF_PRICE = "cn_etf_1d/full/*.parquet"
ETF_NAV = "cn_etf_nav/nav/full/*.parquet"
ETF_SHARES = "imai_etf/full/*.parquet"
ETF_CODES = ("518880", "159934", "159937")
SERIES.update({
    "au-spot": (BASIS, "AU", "国内黄金 · 基差表现货参考价", "来源原值"),
    "au-cont": (CONT, "AU0", "国内黄金 · AU0 连续", "元/克"),
    "sc-cont": (CONT, "SC0", "国内原油 · SC0 连续", "元/桶"),
})
SERIES.update({
    "spot-brent": (MACRO, "DCOILBRENTEU", "Brent 日现货", "美元/桶"),
    "spot-wti": (MACRO, "DCOILWTICO", "WTI 日现货", "美元/桶"),
    "spot-spread": (MACRO, "DCOILBRENTEU", "Brent 减 WTI · 同日现货价差", "美元/桶"),
    "oil-commercial": (EIA, "PET.WCESTUS1.W", "美国商业原油库存（剔除 SPR）", "千桶"),
    "oil-spr": (EIA, "PET.WCSSTUS1.W", "美国战略原油储备", "千桶"),
    "oil-production": (EIA, "PET.WCRFPUS2.W", "美国原油产量", "千桶/日"),
    "oil-exports": (EIA, "PET.WCREXUS2.W", "美国原油出口", "千桶/日"),
    "oil-utilization": (EIA, "PET.WPULEUS3.W", "美国炼厂可运营产能利用率", "%"),
    "au-main-price": (BASIS, "AU", "黄金主力期货 · 基差表", "来源原值"),
    "au-main-basis": (BASIS, "AU", "黄金基差 · 主力期货减现货", "来源原值"),
})
ROBOT = "cn_macro_monthly/econ_indicator/full/all.parquet"
CREATION_SERIES = {
    "cu-cont": (CONT, "CU0", "沪铜主力连续收盘", "元/吨"),
    "cu-month": (MONTHLY, "Copper", "世界银行铜月均价", "($/mt)"),
    "robot-output": (ROBOT, "industrial_output", "规模以上工业企业工业机器人月产量", "套"),
    "robot-output-yoy": (ROBOT, "industrial_output", "工业机器人月产量同比", "%"),
}
SERIES.update(CREATION_SERIES)
for etf in ETF_CODES:
    ticker = etf + (".XSHG" if etf == "518880" else ".XSHE")
    for metric, path, symbol, label, unit in [
        ("close", ETF_PRICE, ticker, "收盘", "元/份"), ("nav", ETF_NAV, etf, "单位净值", "元/份"),
        ("premium", ETF_PRICE, ticker, "同日折溢价", "%"), ("shares", ETF_SHARES, etf, "份额", "份"),
    ]:
        SERIES[f"etf-{etf}-{metric}"] = (path, symbol, etf+" "+label, unit)
FUTURE_ID = re.compile(r"(au|sc|sc_tas)-(\d{4})")
OPTION_ID = re.compile(r"(au|sc)(\d{4})([cp])(\d+(?:\.\d+)?)")


def binding(series):
    if not isinstance(series, str):
        return None
    if series in SERIES:
        return SERIES[series]
    if re.fullmatch(r"iv-au\d{4}", series):
        return IV, series[3:], series[3:].upper()+" 黄金隐含波动率", "%"
    base, sep, field = series.rpartition("-")
    if sep and field in ("volume", "oi") and (FUTURE_ID.fullmatch(base) or OPTION_ID.fullmatch(base)
                                              or base in ("au-cont","sc-cont")):
        path, symbol, _, _ = binding(base)
        return path, symbol, symbol+" "+("成交量" if field=="volume" else "持仓量"), "手"
    unit = "元/克" if series.startswith("au") else "元/桶"
    if match := FUTURE_ID.fullmatch(series):
        code = "".join(match.groups()).upper()
        if series.startswith("sc_tas"):
            return CN_BARS, code, code + " TAS 源表收盘字段", "来源原值"
        return CN_BARS, code, code + " 期货收盘", unit
    if match := OPTION_ID.fullmatch(series):
        asset, month, side, strike = match.groups()
        code = asset + month + side.upper() + strike
        label = "看涨" if side == "c" else "看跌"
        return OPT, code, code + " " + label + "权利金", unit
    return None


def _verified_bytes(path, digest):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("QDC package checksum mismatch")
    return content


@lru_cache(maxsize=48)
def _catalog_part(path, digest, stamp, key):
    import pyarrow.parquet as pq
    data = pq.read_table(io.BytesIO(_verified_bytes(path, digest)),
                         columns=[key, "close", "volume"]).to_pandas()
    rows = data[data[key].str.match(r"(?i)^(au|sc)", na=False)]
    has_trade = (rows.volume > 0) & rows.close.notna() & (rows.close.abs() < math.inf)
    return has_trade.groupby(rows[key]).any().to_dict()


def contract_catalog(root, asset):
    result = {}
    for source, key in [(CN_BARS, "symbol"), (OPT, "contract")]:
        sku = root / source.split("/")[0]
        manifest = json.loads((sku / ".sku.json").read_text(encoding="utf-8"))
        for name, meta in manifest["parts"].items():
            if not re.fullmatch(r"bars/full/\d{4}-\d{2}\.parquet", name):
                continue
            path = sku / name
            for symbol, traded in _catalog_part(path, meta["sha256"], path.stat().st_mtime_ns, key).items():
                if not symbol.lower().startswith(asset):
                    continue
                series = symbol.lower()
                if key == "symbol":
                    series = series[:-4] + "-" + series[-4:]
                if binding(series):
                    result[series] = result.get(series, False) or bool(traded)
    return result


@lru_cache(maxsize=160)
def _read_part(path, digest, stamp, symbol, key, columns):
    import pyarrow.parquet as pq

    content = _verified_bytes(path, digest)
    return pq.read_table(io.BytesIO(content), filters=[(key, "=", symbol)],
                         columns=list(columns)).to_pylist()


def source_rows(root, relative, symbol, key, columns):
    sku, part = relative.split("/", 1)
    manifest = json.loads((root / sku / ".sku.json").read_text(encoding="utf-8"))
    pattern = re.escape(part).replace(r"\*", r"\d{4}-\d{2}")
    names = sorted(n for n in manifest["parts"] if re.fullmatch(pattern,n))
    if not names:
        raise ValueError("QDC dataset unavailable")
    rows = []
    for name in names:
        path = root / sku / name
        rows.extend(_read_part(path, manifest["parts"][name]["sha256"], path.stat().st_mtime_ns,
                               symbol, key, tuple(columns)))
    return rows


def iv_months(root):
    rows = source_rows(root, IV, "au", "variety", ["underlying_contract"])
    return sorted({row["underlying_contract"] for row in rows
                   if re.fullmatch(r"au\d{4}", row["underlying_contract"])}, reverse=True)


def read_series(root, series):
    relative, symbol, title, unit = binding(series)
    monthly = relative == MONTHLY
    key, day, price = ("commodity", "month", "price") if monthly else ("ticker", "date", "close")
    extra = ["unit"] if monthly else []
    if relative in (CONT, CN_BARS):
        key, day = "symbol", "trade_date"
    if relative == ROBOT:
        key, day = "indicator", "ref_date"
        price = "value_yoy" if series.endswith("-yoy") else "value_abs"
        extra = ["sub_field", "period_kind", "publish_date", "src_url"]
    if relative == OPT:
        key = "contract"
    if relative == BASIS:
        key, day = "contract_code", "trade_date"
        price = {"au-main-price":"main_futures_price","au-main-basis":"main_basis"}.get(series,"spot_price")
        if series != "au-spot":
            extra = ["main_contract","spot_price"]
    if relative == MACRO:
        key, day, price = "series_id","ref_date","value"
    if relative == EIA:
        key, day, price = "series_id","period","val"
    if relative == IV:
        key, day, price = "underlying_contract","date","sigma"
    if relative == ETF_PRICE:
        key, day, price = "symbol","ts","close"
    if relative in (ETF_NAV, ETF_SHARES):
        key, day, price = "code","date","unit_nav" if relative == ETF_NAV else "shares"
    activity = series.endswith(("-volume","-oi"))
    if activity:
        price = "volume" if series.endswith("-volume") else "open_interest"
    traded = relative in (CN_BARS, OPT) and not activity
    if traded:
        extra.append("volume")
    rows = source_rows(root, relative, symbol, key, (day, price, *extra))
    if relative == ROBOT:
        labels = {"工业机器人(套)", "工业机器人（套）", "表1|工业机器人（台/套）", "表1|工业机器人（套）"}
        rows = [r for r in rows if r["period_kind"] == "month" and r["sub_field"] in labels]
    secondary = {}
    derived = series == "spot-spread" or series.endswith("-premium")
    secondary_id = ""
    if derived:
        if series == "spot-spread":
            other_path, other_symbol, other_key, other_day, other_price = MACRO,"DCOILWTICO","series_id","ref_date","value"
        else:
            other_path, other_symbol, other_key, other_day, other_price = ETF_NAV,symbol[:6],"code","date","unit_nav"
        secondary_id = f"QDC/{other_path} {other_symbol} {other_price}"
        for other in source_rows(root,other_path,other_symbol,other_key,(other_day,other_price)):
            date_key = str(other[other_day])[:10]
            if date_key in secondary:
                raise ValueError("Duplicate reference date")
            secondary[date_key] = other[other_price]
    points = []
    for row in rows:
        if monthly and row["unit"] != unit:
            raise ValueError("QDC price unit changed")
        trade_date = str(row[day])[:10]
        if relative == ETF_PRICE:
            trade_date = datetime.fromtimestamp(row[day]/1000,timezone(timedelta(hours=8))).date().isoformat()
        elif relative == EIA:
            trade_date = datetime.strptime(row[day],"%Y%m%d").date().isoformat()
        value = row[price]
        operands = {}
        if relative == ROBOT:
            operands.update(published=str(row["publish_date"]), source_url=row["src_url"])
        if derived:
            other = secondary.get(trade_date)
            operands = {"primary":value, "reference":other}
            if value is None or other is None or not math.isfinite(other):
                value = None
            elif series == "spot-spread":
                value -= other
            else:
                value = 100*(value/other-1) if other > 0 else None
        if relative == IV and value is not None:
            value *= 100
        if relative == BASIS and "main_contract" in row:
            operands.update(main_contract=row["main_contract"], spot_price=row["spot_price"])
        usable = value is not None and math.isfinite(value) and (not traded or (row["volume"] or 0) > 0)
        points.append(dict(trade_date=trade_date, value=value if usable else None,
                           quality_excluded=not usable, **operands))
    points.sort(key=lambda point: point["trade_date"])
    if not points or len({p["trade_date"] for p in points}) != len(points):
        raise ValueError("Missing or duplicate QDC dates")
    if relative == ROBOT:
        from calendar import monthrange
        from datetime import date
        by_month = {p["trade_date"]:p for p in points}
        start, end = (date.fromisoformat(points[i]["trade_date"]) for i in (0,-1))
        for month in range(start.year*12+start.month-1, end.year*12+end.month):
            year, offset = divmod(month, 12)
            day_key = date(year, offset+1, monthrange(year,offset+1)[1]).isoformat()
            by_month.setdefault(day_key, dict(trade_date=day_key,value=None,quality_excluded=True))
        points = sorted(by_month.values(),key=lambda r:r["trade_date"])
    excluded = [p for p in points if p["quality_excluded"]]
    valid_dates = [p["trade_date"] for p in points if not p["quality_excluded"]]
    note = ("日期表示统计月份。黄金自 2025-06 起采用现货日价均值，此前采用伦敦下午定盘日价均值。"
            if symbol == "Gold" else "日期表示统计月份。") if monthly else (
            "按来源代码展示收盘价；来源文件未列合约月份、换月或复权规则。")
    if traded:
        note = "固定合约，仅显示当日有成交的收盘价，缺失或无成交处断线。"
    elif relative == BASIS:
        note = "取 QDC 国内基差表 AU 的 spot_price，来源未标明银行、具体交割品或报价单位。"
    if activity:
        note = "按合约原始记录展示；零值保留，缺报断线。"
    elif relative == EIA:
        note = "EIA 周度观察，横轴为统计周日期。"
    elif relative == IV:
        note = "按标的月份展示，sigma × 100，单位为百分比。"
    elif relative == MACRO:
        note = "按观察日展示。" if not derived else "同日 Brent 减 WTI；缺少一侧报价时断线。"
    elif relative in (ETF_PRICE, ETF_NAV, ETF_SHARES):
        note = "按基金代码和交易日展示。" if not derived else "同基金、同一上海交易日：（收盘价 ÷ 单位净值 − 1）× 100%；缺净值或净值非正时断线。"
    elif series in ("au-main-price","au-main-basis"):
        note = "QDC 基差表逐日记录主力合约；基差按源表口径为主力期货减现货。"
    if relative == ROBOT:
        note = "横轴为统计月，公布日期见逐点版本；仅单月口径，缺报断线。产量不能代表装机量。"
    source = dict(source_id="QDC/" + relative, symbol=symbol, value_field=price)
    if derived:
        source.update(reference=secondary_id, formula=note)
    return dict(series=series, title=title, unit=unit, frequency="weekly" if relative == EIA else "monthly" if monthly or relative == ROBOT else "daily",
                window="all", synthetic=False, mode_label="QDC 本地只读", note=note,
                source_binding=source,
                points=points, valid_point_count=len(valid_dates), excluded_points=excluded,
                excluded_count=len(excluded), source_latest_trade_date=points[-1]["trade_date"],
                valid_latest_trade_date=valid_dates[-1] if valid_dates else None,
                excluded_latest_trade_date=excluded[-1]["trade_date"] if excluded else None)
