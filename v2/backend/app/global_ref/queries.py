"""6-category external reference read-only DuckDB query layer (Package E5).

Strict invariants:
- Zero-copy read-only against `D:\\数据\\QDCData` (never writes, never touches formal SQLite DBs
  except the read-only `market_cockpit.sqlite` macro panel already built by Package E1).
- No black-box scoring: every payload is raw observations + percentile ranks + transparent
  decompositions. `llm_calls=0`.
- Missing sources degrade to `status='not_found'/'empty'` (ADR-02) and never zero-fill.
"""
from __future__ import annotations

from datetime import date, timedelta
import math
from pathlib import Path
import re
from typing import Any

import duckdb

from app.platform_data.sync_engine import default_qdc_root

CATEGORIES: tuple[str, ...] = (
    "commodity",
    "shipping_energy",
    "us_equity",
    "hk_ccass",
    "tariff_sanction",
    "macro_rate",
)

CATEGORY_LABELS: dict[str, str] = {
    "commodity": "大宗商品",
    "shipping_energy": "航运能源农产",
    "us_equity": "美股与13F",
    "hk_ccass": "港股与CCASS",
    "tariff_sanction": "关税与制裁",
    "macro_rate": "宏观利率",
}

# CMES code -> (中文名, 交易所库存口径名, 仓单口径名, 期权IV品种名)
COMMODITY_META: dict[str, tuple[str, str | None, str | None, str | None]] = {
    "A": ("豆一", "豆一", None, "豆一"),
    "AG": ("沪银", "沪银", "白银", None),
    "AL": ("沪铝", "沪铝", "铝", None),
    "AU": ("沪金", "沪金", "黄金", None),
    "BR": ("丁二烯橡胶", "丁二烯橡胶", None, None),
    "BU": ("沥青", "沥青", None, None),
    "BZ": ("纯苯", "纯苯", "纯苯小计", "纯苯"),
    "C": ("玉米", "玉米", "玉米小计", "玉米"),
    "CF": ("郑棉", "郑棉", "CF", "CF"),
    "CU": ("沪铜", "沪铜", "铜", None),
    "CY": ("棉纱", "棉纱", "CY", None),
    "EB": ("苯乙烯", "苯乙烯", "苯乙烯小计", "苯乙烯"),
    "EG": ("乙二醇", "乙二醇", "乙二醇小计", "乙二醇"),
    "FG": ("玻璃", "玻璃", "FG", "FG"),
    "FU": ("燃料油", "燃油", "燃料油", None),
    "HC": ("热卷", "热卷", None, None),
    "I": ("铁矿石", "铁矿石", "铁矿石小计", "铁矿石"),
    "J": ("焦炭", "焦炭", "焦炭小计", "焦炭"),
    "JD": ("鸡蛋", "鸡蛋", None, "鸡蛋"),
    "JM": ("焦煤", "焦煤", "焦煤小计", "焦煤"),
    "L": ("塑料", "塑料", "聚乙烯小计", "聚乙烯"),
    "LC": ("碳酸锂", "碳酸锂", "LC", "lc"),
    "LH": ("生猪", "生猪", "生猪小计", "生猪"),
    "M": ("豆粕", "豆粕", "豆粕小计", "豆粕"),
    "MA": ("甲醇", "甲醇", "MA", "MA"),
    "NI": ("沪镍", "镍", "镍", None),
    "OI": ("菜油", "菜油", "OI", "OI"),
    "P": ("棕榈油", "棕榈", "棕榈油小计", "棕榈油"),
    "PB": ("沪铅", "沪铅", "铅", None),
    "PF": ("短纤", "短纤", "PF", "PF"),
    "PG": ("液化石油气", "液化石油气", "液化石油气小计", "液化石油气"),
    "PL": ("丙烯", None, None, "PL"),
    "PM": ("普麦", None, "PM", None),
    "PP": ("聚丙烯", "聚丙烯", "聚丙烯小计", "聚丙烯"),
    "PR": ("瓶片", "瓶片", "PR", "PR"),
    "PS": ("多晶硅", "多晶硅", "PS", "ps"),
    "PX": ("对二甲苯", "对二甲苯", "PX", "PX"),
    "RB": ("螺纹钢", "螺纹钢", None, None),
    "RM": ("菜粕", "菜粕", "RM", "RM"),
    "RU": ("橡胶", "橡胶", "天然橡胶", None),
    "SA": ("纯碱", "纯碱", "SA", "SA"),
    "SF": ("硅铁", "硅铁", "SF", "SF"),
    "SH": ("烧碱", "烧碱", "SH", "SH"),
    "SI": ("工业硅", "工业硅", "SI", "si"),
    "SM": ("锰硅", "锰硅", "SM", "SM"),
    "SN": ("沪锡", "锡", "锡", None),
    "SP": ("纸浆", "纸浆", None, None),
    "SR": ("白糖", "白糖", "SR", "SR"),
    "SS": ("不锈钢", "不锈钢", None, None),
    "TA": ("PTA", "PTA", "PTA", "TA"),
    "UR": ("尿素", "尿素", "UR", "UR"),
    "V": ("PVC", "PVC", "聚氯乙烯小计", "聚氯乙烯"),
    "WH": ("强麦", None, "WH", None),
    "WR": ("线材", None, "线材", None),
    "Y": ("豆油", "豆油", "豆油小计", "豆油"),
    "ZN": ("沪锌", "沪锌", "锌", None),
}

COMMODITY_GROUPS: dict[str, tuple[str, ...]] = {
    "nonferrous": ("CU", "AL", "ZN", "PB", "NI", "SN", "SI", "LC", "PS"),
    "precious": ("AU", "AG"),
    "ferrous": ("RB", "HC", "I", "J", "JM", "SS", "SF", "SM", "WR"),
    "energy_chem": ("FU", "BU", "PG", "MA", "TA", "EG", "PP", "L", "V", "EB", "BZ", "PX", "UR", "SA", "FG", "SH", "PR", "PF", "PL", "BR", "RU"),
}


def commodity_group(code: str) -> str:
    c = code.upper()
    for g, members in COMMODITY_GROUPS.items():
        if c in members:
            return g
    return "agri"


CURATED_US_TICKERS: tuple[str, ...] = (
    "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "MU", "LLY", "CAT",
)
CURATED_HK_CODES: tuple[str, ...] = (
    "00700", "09988", "01810", "03690", "00941", "02318", "00388", "01211", "09999", "02015",
)
CURATED_TARIFF_HS6: tuple[tuple[str, str, str], ...] = (
    ("USA", "854231", "美国 HS854231 集成电路（处理器/控制器）"),
    ("USA", "854239", "美国 HS854239 其他集成电路"),
    ("USA", "850760", "美国 HS850760 锂离子蓄电池"),
    ("USA", "870380", "美国 HS870380 纯电动乘用车"),
    ("EU", "854231", "欧盟 HS854231 集成电路（处理器/控制器）"),
    ("CN", "854231", "中国 HS854231 集成电路（处理器/控制器）"),
)
MACRO_ITEMS: tuple[tuple[str, str, str, str], ...] = (
    ("CN_ERP_300", "沪深300股债ERP", "erp_pct", "%"),
    ("CN_10Y", "中债10Y国债收益率", "cn_10y_yield", "%"),
    ("CN_TERM_SPREAD", "中债期限利差(10Y-1Y)", "cn_term_spread_bp", "bp"),
    ("CN_CREDIT_SPREAD", "AAA信用利差(AAA10Y-国债10Y)", "cn_credit_spread_bp", "bp"),
    ("CN_US_10Y_SPREAD", "中美10Y国债利差", "cn_us_10y_spread_bp", "bp"),
    ("US_10Y_REAL", "美债10Y TIPS实际利率", "us_10y_real_yield", "%"),
    ("US_BEI_10Y", "美债10Y盈亏平衡通胀", "us_breakeven_10y", "%"),
    ("USDCNH", "离岸人民币 USDCNH", "usdcnh_close", ""),
)


def _clean(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _files(root: Path, dataset: str) -> list[str]:
    ds = root / dataset
    if not ds.exists():
        return []
    return [p.as_posix() for p in sorted(ds.rglob("*.parquet"))]


def _pct_rank(values: list[float], cur: float | None) -> float | None:
    if cur is None:
        return None
    sample = [v for v in values if v is not None and math.isfinite(v)]
    if len(sample) < 20:
        return None
    return round(sum(1 for v in sample if v <= cur) / len(sample) * 100.0, 2)


def _chg_pct(cur: float | None, base: float | None) -> float | None:
    if cur is None or base is None or base == 0:
        return None
    return round((cur / base - 1.0) * 100.0, 3)


def _val_on_or_before(points: list[tuple[str, float]], target_day: str) -> float | None:
    """points ascending by iso date; return latest value with date <= target_day."""
    best: float | None = None
    for d, v in points:
        if d <= target_day:
            best = v
        else:
            break
    return best


def _shift_day(iso_day: str, days: int) -> str:
    return (date.fromisoformat(iso_day[:10]) - timedelta(days=days)).isoformat()


def _empty(category: str, key: str, reason: str) -> dict[str, Any]:
    return {
        "category": category,
        "key": key,
        "status": "not_found",
        "reason": reason,
        "label": key,
        "as_of": None,
        "series": [],
        "metrics": {},
        "tables": [],
        "glassbox": None,
        "tone": "flat",
    }


def _item(category: str, key: str, label: str, sub: str = "") -> dict[str, str]:
    return {"category": category, "key": key, "label": label, "sublabel": sub}


# ----------------------------------------------------------------------------
# Catalog
# ----------------------------------------------------------------------------

def search_catalog(
    category: str,
    q: str | None = None,
    *,
    limit: int = 20,
    qdc_root: str | Path | None = None,
) -> list[dict[str, str]]:
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category: {category!r}")
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    needle = str(q or "").strip()
    lim = max(1, min(int(limit), 60))
    low = needle.lower()

    if category == "commodity":
        out = [
            _item(category, code, f"{meta[0]} {code}", "CMES 现货基差 · 库存/仓单/IV")
            for code, meta in COMMODITY_META.items()
            if not low or low in code.lower() or low in meta[0].lower()
        ]
        return out[:lim]

    if category == "macro_rate":
        return [
            _item(category, k, label, f"复用 E1 宏观股债锚 · {unit}".strip(" ·"))
            for k, label, _col, unit in MACRO_ITEMS
            if not low or low in k.lower() or low in label.lower()
        ][:lim]

    con = duckdb.connect()
    try:
        if category == "shipping_energy":
            return _catalog_shipping_energy(con, root, needle, lim)
        if category == "us_equity":
            return _catalog_us(con, root, needle, lim)
        if category == "hk_ccass":
            return _catalog_hk(con, root, needle, lim)
        return _catalog_tariff_sanction(con, root, needle, lim)
    finally:
        con.close()


def _fmt_eia_period(raw: str) -> str:
    s = str(raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) == 6 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}"
    return s[:10]


def _catalog_shipping_energy(con: duckdb.DuckDBPyConnection, root: Path, needle: str, lim: int) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    low = needle.lower()
    ship = _files(root, "imai_shipping")
    if ship:
        rows = con.execute(
            """
            SELECT index_code, MAX(index_name), MAX(CAST(ref_date AS VARCHAR)) AS max_d, COUNT(*) AS cnt
            FROM read_parquet($f, union_by_name=true)
            GROUP BY 1
            ORDER BY max_d DESC, cnt DESC
            """,
            {"f": ship},
        ).fetchall()
        ship_items: list[dict[str, str]] = []
        for code, name, max_d, cnt in rows:
            if int(cnt or 0) < 5:
                continue
            if not needle and str(max_d or "")[:10] < "2020-01-01":
                continue
            if not needle or low == "ship" or low in str(code).lower() or needle in str(name or ""):
                ship_items.append(_item("shipping_energy", f"SHIP:{code}", f"{name} {code}", f"航运运价指数 · 截至 {str(max_d or '')[:10]}"))
        out.extend(ship_items[: (8 if not needle else lim)])

    eia = _files(root, "imai_eia/eia_series")
    eia_obs = _files(root, "imai_eia/eia_obs")
    if eia:
        pat = "%U.S. Ending Stocks%Weekly%" if (not needle or low == "eia") else f"%{needle}%"
        eia_cap = 6 if not needle else min(lim, 12)
        if eia_obs:
            rows = con.execute(
                """
                WITH mx AS (
                    SELECT series_id, MAX(CAST(period AS VARCHAR)) AS max_p, COUNT(*) AS n
                    FROM read_parquet($o, union_by_name=true)
                    WHERE val IS NOT NULL
                    GROUP BY 1
                )
                SELECT s.series_id, s.series_name, s.unit, mx.max_p
                FROM read_parquet($f, union_by_name=true) s
                INNER JOIN mx ON s.series_id = mx.series_id
                WHERE s.series_name ILIKE $p OR s.series_id ILIKE $p
                ORDER BY mx.max_p DESC, mx.n DESC
                LIMIT $cap
                """,
                {"f": eia, "o": eia_obs, "p": pat, "cap": eia_cap},
            ).fetchall()
            for sid, sname, unit, max_p in rows:
                out.append(
                    _item(
                        "shipping_energy",
                        f"EIA:{sid}",
                        str(sname),
                        f"EIA 能源 · {unit or ''} · {_fmt_eia_period(str(max_p or ''))}".strip(" ·"),
                    )
                )
        else:
            rows = con.execute(
                "SELECT series_id, series_name, unit FROM read_parquet($f, union_by_name=true) WHERE series_name ILIKE $p OR series_id ILIKE $p LIMIT $cap",
                {"f": eia, "p": pat, "cap": eia_cap},
            ).fetchall()
            for sid, sname, unit in rows:
                out.append(_item("shipping_energy", f"EIA:{sid}", str(sname), f"EIA 能源 · {unit or ''}".strip(" ·")))

    usda = _files(root, "imai_usda")
    if usda:
        pat = "%" if (not needle or low == "usda") else f"%{needle}%"
        usda_cap = 6 if not needle else min(lim, 10)
        rows = con.execute(
            """
            SELECT CAST(Commodity_Code AS VARCHAR), MAX(Commodity_Description), COUNT(*) AS n
            FROM read_parquet($f, union_by_name=true)
            WHERE Commodity_Description ILIKE $p OR CAST(Commodity_Code AS VARCHAR) ILIKE $p
            GROUP BY 1 ORDER BY n DESC LIMIT $cap
            """,
            {"f": usda, "p": pat, "cap": usda_cap},
        ).fetchall()
        for code, desc, _n in rows:
            out.append(_item("shipping_energy", f"USDA:{code}", f"USDA {desc}", "农产品供需平衡表"))
    return out[:lim]


def _catalog_us(con: duckdb.DuckDBPyConnection, root: Path, needle: str, lim: int) -> list[dict[str, str]]:
    tk = _files(root, "us_fundamentals/tickers")
    if not tk:
        return []
    if needle:
        rows = con.execute(
            """
            SELECT DISTINCT ticker, title FROM read_parquet($f, union_by_name=true)
            WHERE ticker ILIKE $p OR title ILIKE $p2 ORDER BY length(ticker) ASC LIMIT $lim
            """,
            {"f": tk, "p": f"{needle}%", "p2": f"%{needle}%", "lim": lim},
        ).fetchall()
    else:
        rows = con.execute(
            "SELECT DISTINCT ticker, title FROM read_parquet($f, union_by_name=true) WHERE ticker = ANY($t)",
            {"f": tk, "t": list(CURATED_US_TICKERS)},
        ).fetchall()
        order = {t: i for i, t in enumerate(CURATED_US_TICKERS)}
        rows = sorted(rows, key=lambda r: order.get(str(r[0]), 999))
    return [_item("us_equity", str(t), f"{t} · {title}", "美股日K · 财务比率 · 13F") for t, title in rows][:lim]


def _catalog_hk(con: duckdb.DuckDBPyConnection, root: Path, needle: str, lim: int) -> list[dict[str, str]]:
    basic = _files(root, "cn_hk_ccass/hk_basic")
    if not basic:
        return []
    if needle:
        rows = con.execute(
            """
            SELECT ts_code, name, enname FROM read_parquet($f, union_by_name=true)
            WHERE ts_code ILIKE $p OR name ILIKE $p2 OR enname ILIKE $p2 OR cn_spell ILIKE $p
            LIMIT $lim
            """,
            {"f": basic, "p": f"{needle}%", "p2": f"%{needle}%", "lim": lim},
        ).fetchall()
    else:
        wanted = [f"{c}.HK" for c in CURATED_HK_CODES]
        rows = con.execute(
            "SELECT ts_code, name, enname FROM read_parquet($f, union_by_name=true) WHERE ts_code = ANY($t)",
            {"f": basic, "t": wanted},
        ).fetchall()
    out = []
    for ts_code, name, enname in rows:
        code5 = str(ts_code).split(".")[0]
        out.append(_item("hk_ccass", code5, f"{code5} · {name or enname}", "港股日K · CCASS持股 · 财报"))
    return out[:lim]


def _catalog_tariff_sanction(con: duckdb.DuckDBPyConnection, root: Path, needle: str, lim: int) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    cur = _files(root, "intl_tariff/tariff_hs6_current")
    if not needle:
        for eco, hs6, label in CURATED_TARIFF_HS6:
            out.append(_item("tariff_sanction", f"TARIFF:{eco}:{hs6}", label, "HS6 现行关税"))
        return out[:lim]
    if needle.isdigit() and cur:
        rows = con.execute(
            "SELECT economy, hs6 FROM read_parquet($f, union_by_name=true) WHERE hs6 LIKE $p ORDER BY hs6, economy LIMIT $lim",
            {"f": cur, "p": f"{needle}%", "lim": lim},
        ).fetchall()
        for eco, hs6 in rows:
            out.append(_item("tariff_sanction", f"TARIFF:{eco}:{hs6}", f"{eco} HS{hs6}", "HS6 现行关税"))
    sanc = _files(root, "intl_trade_measures/sanction_entity")
    gta = _files(root, "intl_trade_measures/gta_interventions")
    low = needle.lower()
    if gta and low == "gta":
        rows = con.execute(
            "SELECT CAST(intervention_id AS VARCHAR), state_act_title FROM read_parquet($f, union_by_name=true) LIMIT $lim",
            {"f": gta, "lim": lim},
        ).fetchall()
        for iid, title in rows:
            out.append(_item("tariff_sanction", f"GTA:{iid}", str(title)[:90], "GTA 贸易干预措施"))
        return out[:lim]

    sanc_cap = max(1, lim - 6) if (gta and lim > 6) else lim
    if sanc and not needle.isdigit():
        rows = con.execute(
            """
            SELECT CAST(_id AS VARCHAR), name, source FROM read_parquet($f, union_by_name=true)
            WHERE name ILIKE $p OR alt_names ILIKE $p LIMIT $cap
            """,
            {"f": sanc, "p": f"%{needle}%", "cap": sanc_cap},
        ).fetchall()
        for sid, name, source in rows:
            out.append(_item("tariff_sanction", f"SANCTION:{sid}", str(name), f"制裁清单 · {str(source)[:48]}"))
    if gta and not needle.isdigit():
        rows = con.execute(
            "SELECT CAST(intervention_id AS VARCHAR), state_act_title FROM read_parquet($f, union_by_name=true) WHERE state_act_title ILIKE $p LIMIT 6",
            {"f": gta, "p": f"%{needle}%"},
        ).fetchall()
        for iid, title in rows:
            out.append(_item("tariff_sanction", f"GTA:{iid}", str(title)[:90], "GTA 贸易干预措施"))
    return out[:lim]


# ----------------------------------------------------------------------------
# Detail dispatch
# ----------------------------------------------------------------------------

def get_item_detail(
    category: str,
    key: str,
    *,
    qdc_root: str | Path | None = None,
    cockpit_db_path: str | Path | None = None,
    series_limit: int = 260,
) -> dict[str, Any]:
    if category not in CATEGORIES:
        raise ValueError(f"Invalid category: {category!r}")
    k = str(key or "").strip()
    if not k:
        raise ValueError("key is required")
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    if category == "macro_rate":
        return _macro_detail(k, root, cockpit_db_path, series_limit)
    con = duckdb.connect()
    try:
        if category == "commodity":
            return _commodity_detail(con, root, k.upper(), series_limit)
        if category == "shipping_energy":
            if k.startswith("SHIP:"):
                return _shipping_detail(con, root, k[5:], series_limit)
            if k.startswith("EIA:"):
                return _eia_detail(con, root, k[4:], series_limit)
            if k.startswith("USDA:"):
                return _usda_detail(con, root, k[5:])
            return _empty(category, k, "unknown_key_prefix")
        if category == "us_equity":
            return _us_detail(con, root, k.upper(), series_limit)
        if category == "hk_ccass":
            return _hk_detail(con, root, k, series_limit)
        return _tariff_sanction_detail(con, root, k)
    finally:
        con.close()


def _series_pairs(rows: list[tuple[Any, Any]]) -> list[dict[str, Any]]:
    return [{"date": str(d)[:10], "value": _clean(v, 4)} for d, v in rows if v is not None]


# ---- commodity ----

def _commodity_detail(con: duckdb.DuckDBPyConnection, root: Path, code: str, series_limit: int) -> dict[str, Any]:
    meta = COMMODITY_META.get(code)
    spot_files = _files(root, "cn_spot_basis/cmes_spot")
    if not spot_files:
        return _empty("commodity", code, "cmes_spot_missing")
    rows = con.execute(
        """
        SELECT CAST(date AS VARCHAR), CAST(spot_price AS DOUBLE), CAST(main_contract_futures_price AS DOUBLE),
               CAST(main_contract_basis_ratio AS DOUBLE), CAST(main_contract_futures_code AS VARCHAR)
        FROM read_parquet($f, union_by_name=true)
        WHERE contract_code = $c AND main_contract_basis_ratio IS NOT NULL
        ORDER BY date DESC LIMIT 760
        """,
        {"f": spot_files, "c": code},
    ).fetchall()
    if not rows:
        return _empty("commodity", code, "commodity_code_not_found")
    rows.reverse()
    premiums = [-float(r[3]) * 100.0 for r in rows]  # spot premium vs main futures, %
    latest = rows[-1]
    cur_prem = premiums[-1]
    label_cn = meta[0] if meta else code
    metrics: dict[str, Any] = {
        "spot_price": _clean(latest[1], 2),
        "main_futures_price": _clean(latest[2], 2),
        "main_contract": latest[4],
        "basis_ratio_pct": _clean(float(latest[3]) * 100.0, 3),
        "spot_premium_pct": _clean(cur_prem, 3),
        "spot_premium_rank_3y": _pct_rank(premiums, cur_prem),
        "rank_sample_days": len(premiums),
    }
    tables: list[dict[str, Any]] = []
    inv_name = meta[1] if meta else None
    rec_name = meta[2] if meta else None
    iv_name = meta[3] if meta else None
    inv_f = _files(root, "cn_futures_inventory")
    if inv_name and inv_f:
        inv = con.execute(
            "SELECT CAST(date AS VARCHAR), CAST(stock AS DOUBLE), CAST(change AS DOUBLE) FROM read_parquet($f, union_by_name=true) WHERE variety=$v ORDER BY date DESC LIMIT 25",
            {"f": inv_f, "v": inv_name},
        ).fetchall()
        if inv:
            metrics["inventory_latest"] = _clean(inv[0][1], 2)
            metrics["inventory_date"] = inv[0][0]
            if len(inv) > 20 and inv[20][1]:
                metrics["inventory_20d_destock_pct"] = _clean(-(float(inv[0][1]) / float(inv[20][1]) - 1.0) * 100.0, 3)
    rec_f = _files(root, "cn_futures_receipt")
    if rec_name and rec_f:
        rec = con.execute(
            "SELECT CAST(date AS VARCHAR), SUM(CAST(receipt_qty AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE variety=$v GROUP BY 1 ORDER BY 1 DESC LIMIT 25",
            {"f": rec_f, "v": rec_name},
        ).fetchall()
        if rec:
            metrics["receipt_latest"] = _clean(rec[0][1], 2)
            if len(rec) > 20 and rec[20][1]:
                metrics["receipt_20d_destock_pct"] = _clean(-(float(rec[0][1]) / float(rec[20][1]) - 1.0) * 100.0, 3)
    iv_f = _files(root, "cn_opt_commodity_1d/official_contract_iv")
    if iv_name and iv_f:
        ivr = con.execute(
            """
            SELECT CAST(date AS VARCHAR), MEDIAN(CAST(iv AS DOUBLE)), COUNT(*)
            FROM read_parquet($f, union_by_name=true)
            WHERE variety=$v AND iv > 0 AND iv < 300
            GROUP BY 1 ORDER BY 1 DESC LIMIT 1
            """,
            {"f": iv_f[-2:], "v": iv_name},
        ).fetchone()
        if ivr:
            metrics["iv_median"] = _clean(ivr[1], 3)
            metrics["iv_contract_count"] = int(ivr[2])
            metrics["iv_date"] = ivr[0]
    tables.append(
        {
            "title": "近 8 个交易日现货/主力期货明细",
            "columns": ["日期", "现货价", "主力合约价", "基差率(期货-现货)/现货 %", "现货升水 %"],
            "rows": [
                [r[0], _clean(r[1], 2), _clean(r[2], 2), _clean(float(r[3]) * 100.0, 3), _clean(-float(r[3]) * 100.0, 3)]
                for r in reversed(rows[-8:])
            ],
        }
    )
    sub = (
        f"现货升水(%) = -(主力期货价 - 现货价)/现货价×100 = -({_fmt(latest[2])} - {_fmt(latest[1])})/{_fmt(latest[1])}×100 = {_fmt(cur_prem, 3)}%；"
        f"3Y 分位 {_fmt(metrics['spot_premium_rank_3y'], 1)}%"
    )
    if "inventory_20d_destock_pct" in metrics:
        sub += f"；交易所库存 20D 去库率 = -(库存_t/库存_t-20 - 1) = {_fmt(metrics['inventory_20d_destock_pct'], 2)}%"
    return {
        "category": "commodity",
        "key": code,
        "status": "available",
        "label": f"{label_cn} {code}",
        "as_of": rows[-1][0],
        "series": _series_pairs([(r[0], -float(r[3]) * 100.0) for r in rows[-series_limit:]]),
        "series_label": "现货升水 % (现货相对主力期货)",
        "metrics": metrics,
        "tables": tables,
        "tone": "up" if cur_prem > 0 else ("down" if cur_prem < 0 else "flat"),
        "summary_text": f"{label_cn} {code} · 现货升水 {cur_prem:+.2f}%",
        "glassbox": {
            "formula": "现货升水% = -(主力期货价 - 现货价) / 现货价 × 100（QDC 口径：基差 = 期货 - 现货，负值即现货偏紧）；3Y 分位 = 近 760 日 ≤ 当日的占比；去库率 = -(存量_t / 存量_t-20 - 1)",
            "substitution": sub,
            "lineage": {
                "datasets": ["cn_spot_basis/cmes_spot", "cn_futures_inventory", "cn_futures_receipt", "cn_opt_commodity_1d/official_contract_iv"],
                "as_of_date": rows[-1][0],
                "availability_note": "现货基差为盘后日频；库存/仓单依交易所公告日披露，IV 取最新两个分区文件的合约中位数。",
                "limitations": ["库存/仓单/IV 品种名按透明映射表匹配，未映射品种该项显示缺失（不补零）。", "基差分位仅反映近 3 年自身历史位置，不构成交易信号。"],
            },
        },
    }


def _fmt(val: Any, digits: int = 2) -> str:
    if val is None:
        return "缺失"
    try:
        return f"{float(val):.{digits}f}"
    except (TypeError, ValueError):
        return str(val)


# ---- shipping / energy / agriculture ----

def _shipping_detail(con: duckdb.DuckDBPyConnection, root: Path, code: str, series_limit: int) -> dict[str, Any]:
    files = _files(root, "imai_shipping")
    if not files:
        return _empty("shipping_energy", f"SHIP:{code}", "imai_shipping_missing")
    rows = con.execute(
        """
        SELECT CAST(ref_date AS VARCHAR), CAST(value AS DOUBLE), MAX(CAST(index_name AS VARCHAR)) OVER ()
        FROM read_parquet($f, union_by_name=true)
        WHERE index_code=$c AND value IS NOT NULL ORDER BY ref_date DESC LIMIT 800
        """,
        {"f": files, "c": code},
    ).fetchall()
    if not rows:
        return _empty("shipping_energy", f"SHIP:{code}", "shipping_index_not_found")
    rows.reverse()
    pts = [(r[0][:10], float(r[1])) for r in rows]
    cur_d, cur_v = pts[-1]
    last_year = [v for _d, v in pts[-250:]]
    metrics = {
        "value": _clean(cur_v, 2),
        "chg_1w_pct": _chg_pct(cur_v, _val_on_or_before(pts, _shift_day(cur_d, 7))),
        "chg_4w_pct": _chg_pct(cur_v, _val_on_or_before(pts, _shift_day(cur_d, 28))),
        "rank_1y": _pct_rank(last_year, cur_v),
        "rank_sample_obs": len(last_year),
    }
    name = rows[-1][2]
    chg4 = metrics["chg_4w_pct"]
    return {
        "category": "shipping_energy",
        "key": f"SHIP:{code}",
        "status": "available",
        "label": f"{name} {code}",
        "as_of": cur_d,
        "series": _series_pairs(pts[-series_limit:]),
        "series_label": f"{code} 指数点位",
        "metrics": metrics,
        "tables": [],
        "tone": "up" if (chg4 or 0) > 0 else ("down" if (chg4 or 0) < 0 else "flat"),
        "summary_text": f"{code} {cur_v:,.0f}" + (f" · 4周 {chg4:+.1f}%" if chg4 is not None else ""),
        "glassbox": {
            "formula": "4周涨跌幅% = (指数_t / 指数_{t-28自然日} - 1) × 100；1Y 分位 = 近 250 个观测中 ≤ 当前值的占比",
            "substitution": f"{code} 当前 {cur_v:,.2f}；4周涨跌 = {_fmt(chg4, 2)}%；1Y 分位 = {_fmt(metrics['rank_1y'], 1)}%（样本 {len(last_year)} 个观测）",
            "lineage": {
                "datasets": ["imai_shipping"],
                "as_of_date": cur_d,
                "availability_note": "日频/周频指数由数据商盘后抓取；周频指数（如 WCI）的分位按其自身观测数计算。",
                "limitations": ["运价指数仅反映航运市场供需，不直接映射个股盈利。"],
            },
        },
    }


def _eia_detail(con: duckdb.DuckDBPyConnection, root: Path, series_id: str, series_limit: int) -> dict[str, Any]:
    ser = _files(root, "imai_eia/eia_series")
    obs = _files(root, "imai_eia/eia_obs")
    key = f"EIA:{series_id}"
    if not ser or not obs:
        return _empty("shipping_energy", key, "imai_eia_missing")
    meta = con.execute(
        "SELECT series_name, unit, freq FROM read_parquet($f, union_by_name=true) WHERE series_id=$s LIMIT 1",
        {"f": ser, "s": series_id},
    ).fetchone()
    if not meta:
        return _empty("shipping_energy", key, "eia_series_not_found")
    rows = con.execute(
        "SELECT CAST(period AS VARCHAR), CAST(val AS DOUBLE) FROM read_parquet($f, union_by_name=true) WHERE series_id=$s AND val IS NOT NULL ORDER BY period DESC LIMIT 400",
        {"f": obs, "s": series_id},
    ).fetchall()
    if not rows:
        return _empty("shipping_energy", key, "eia_no_observations")
    rows.reverse()
    pts = [(_fmt_eia_period(str(p)), float(v)) for p, v in rows]
    cur_p, cur_v = pts[-1]
    prev_v = pts[-2][1] if len(pts) > 1 else None
    window = [v for _p, v in pts[-260:]]
    chg = _chg_pct(cur_v, prev_v)
    metrics = {
        "value": _clean(cur_v, 2),
        "unit": meta[1],
        "freq": meta[2],
        "chg_prev_pct": chg,
        "rank_window": _pct_rank(window, cur_v),
        "rank_sample_obs": len(window),
    }
    return {
        "category": "shipping_energy",
        "key": key,
        "status": "available",
        "label": str(meta[0]),
        "as_of": cur_p,
        "series": [{"date": p, "value": _clean(v, 2)} for p, v in pts[-series_limit:]],
        "series_label": f"{meta[1] or ''}",
        "metrics": metrics,
        "tables": [],
        "tone": "up" if (chg or 0) > 0 else ("down" if (chg or 0) < 0 else "flat"),
        "summary_text": f"EIA {series_id} {cur_v:,.0f}" + (f" · 环比 {chg:+.2f}%" if chg is not None else ""),
        "glassbox": {
            "formula": "环比% = (当期值 / 上期值 - 1) × 100；窗口分位 = 近 260 个观测中 ≤ 当前值的占比",
            "substitution": f"{series_id} 当期 {cur_v:,.2f}（{cur_p}）, 上期 {_fmt(prev_v, 2)}, 环比 {_fmt(chg, 2)}%, 分位 {_fmt(metrics['rank_window'], 1)}%",
            "lineage": {
                "datasets": ["imai_eia/eia_series", "imai_eia/eia_obs"],
                "as_of_date": cur_p,
                "availability_note": "EIA 周度/月度数据存在官方发布滞后，`period` 为统计期而非发布日。",
                "limitations": ["库存与产量变化需结合季节性自行判断。"],
            },
        },
    }


def _usda_detail(con: duckdb.DuckDBPyConnection, root: Path, code: str) -> dict[str, Any]:
    files = _files(root, "imai_usda")
    key = f"USDA:{code}"
    if not files:
        return _empty("shipping_energy", key, "imai_usda_missing")
    desc = con.execute(
        "SELECT MAX(Commodity_Description) FROM read_parquet($f, union_by_name=true) WHERE CAST(Commodity_Code AS VARCHAR)=$c",
        {"f": files, "c": code},
    ).fetchone()
    if not desc or not desc[0]:
        return _empty("shipping_energy", key, "usda_commodity_not_found")

    has_world_row = con.execute(
        "SELECT COUNT(*) FROM read_parquet($f, union_by_name=true) WHERE CAST(Commodity_Code AS VARCHAR)=$c AND Country_Name='World'",
        {"f": files, "c": code},
    ).fetchone()
    use_world = bool(has_world_row and int(has_world_row[0] or 0) > 0)
    scope_label = "World 官方汇总" if use_world else "全球汇总(分国别聚合)"

    if use_world:
        stock_rows = con.execute(
            """
            SELECT CAST(Market_Year AS VARCHAR), TRY_CAST(Value AS DOUBLE) FROM (
                SELECT
                    Market_Year,
                    Value,
                    ROW_NUMBER() OVER (
                        PARTITION BY Market_Year
                        ORDER BY TRY_CAST(Calendar_Year AS INTEGER) DESC, TRY_CAST(Month AS INTEGER) DESC
                    ) AS rn
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(Commodity_Code AS VARCHAR)=$c AND Country_Name='World' AND Attribute_Description='Ending Stocks'
            ) WHERE rn=1 ORDER BY TRY_CAST(Market_Year AS INTEGER) ASC, Market_Year ASC
            """,
            {"f": files, "c": code},
        ).fetchall()
        latest = con.execute(
            """
            WITH base AS (
                SELECT
                    Attribute_Description,
                    Unit_Description,
                    CAST(Market_Year AS VARCHAR) AS my,
                    TRY_CAST(Market_Year AS INTEGER) AS my_int,
                    COALESCE(TRY_CAST(Calendar_Year AS INTEGER), 0) * 100 + COALESCE(TRY_CAST(Month AS INTEGER), 0) AS cm,
                    TRY_CAST(Value AS DOUBLE) AS val
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(Commodity_Code AS VARCHAR)=$c AND Country_Name='World'
            ),
            mx AS (SELECT MAX(my_int) AS max_my FROM base),
            mm AS (SELECT MAX(cm) AS max_cm FROM base, mx WHERE base.my_int = mx.max_my)
            SELECT Attribute_Description, Unit_Description, my, val
            FROM base, mx, mm
            WHERE base.my_int = mx.max_my AND base.cm = mm.max_cm
            ORDER BY Attribute_Description
            """,
            {"f": files, "c": code},
        ).fetchall()
    else:
        stock_rows = con.execute(
            """
            WITH ranked AS (
                SELECT
                    CAST(Market_Year AS VARCHAR) AS my,
                    TRY_CAST(Market_Year AS INTEGER) AS my_int,
                    Country_Code,
                    TRY_CAST(Value AS DOUBLE) AS val,
                    ROW_NUMBER() OVER (
                        PARTITION BY Market_Year, Country_Code
                        ORDER BY TRY_CAST(Calendar_Year AS INTEGER) DESC, TRY_CAST(Month AS INTEGER) DESC
                    ) AS rn
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(Commodity_Code AS VARCHAR)=$c
                  AND Attribute_Description='Ending Stocks'
                  AND TRY_CAST(Value AS DOUBLE) IS NOT NULL
            )
            SELECT my, SUM(val) AS total_val
            FROM ranked
            WHERE rn = 1
            GROUP BY my, my_int
            ORDER BY my_int ASC, my ASC
            """,
            {"f": files, "c": code},
        ).fetchall()
        latest = con.execute(
            """
            WITH base AS (
                SELECT
                    Attribute_Description,
                    Unit_Description,
                    Country_Code,
                    CAST(Market_Year AS VARCHAR) AS my,
                    TRY_CAST(Market_Year AS INTEGER) AS my_int,
                    COALESCE(TRY_CAST(Calendar_Year AS INTEGER), 0) * 100 + COALESCE(TRY_CAST(Month AS INTEGER), 0) AS cm,
                    TRY_CAST(Value AS DOUBLE) AS val
                FROM read_parquet($f, union_by_name=true)
                WHERE CAST(Commodity_Code AS VARCHAR)=$c
                  AND TRY_CAST(Value AS DOUBLE) IS NOT NULL
            ),
            mx AS (SELECT MAX(my_int) AS max_my FROM base),
            ranked AS (
                SELECT
                    b.*,
                    ROW_NUMBER() OVER (
                        PARTITION BY b.Attribute_Description, b.Country_Code
                        ORDER BY b.cm DESC
                    ) AS rn
                FROM base b, mx
                WHERE b.my_int = mx.max_my
            )
            SELECT Attribute_Description, MAX(Unit_Description), MAX(my), SUM(val)
            FROM ranked
            WHERE rn = 1
            GROUP BY Attribute_Description
            ORDER BY Attribute_Description
            """,
            {"f": files, "c": code},
        ).fetchall()

    series = [{"date": f"{my}", "value": _clean(v, 2)} for my, v in stock_rows if v is not None]
    tables = [
        {
            "title": f"最新市场年度 {scope_label} 平衡表（{latest[0][2] if latest else '--'}）",
            "columns": ["属性", "单位", "市场年度", "数值"],
            "rows": [[r[0], r[1], r[2], _clean(r[3], 2)] for r in latest],
        }
    ]
    chg = None
    if len(series) >= 2 and series[-2]["value"]:
        chg = _chg_pct(series[-1]["value"], series[-2]["value"])
    return {
        "category": "shipping_energy",
        "key": key,
        "status": "available" if latest else "empty",
        "label": f"USDA {desc[0]}",
        "as_of": series[-1]["date"] if series else None,
        "series": series[-40:],
        "series_label": f"{scope_label} 期末库存（各市场年度最新月报）",
        "metrics": {"ending_stocks_latest": series[-1]["value"] if series else None, "ending_stocks_yoy_pct": chg},
        "tables": tables,
        "tone": "down" if (chg or 0) > 0 else ("up" if (chg or 0) < 0 else "flat"),
        "summary_text": f"USDA {desc[0]} 期末库存 {series[-1]['value'] if series else '--'}" + (f" · 同比 {chg:+.1f}%" if chg is not None else ""),
        "glassbox": {
            "formula": "期末库存同比% = (本市场年度期末库存 / 上市场年度期末库存 - 1) × 100（取各年度最近一次 WASDE 月报）",
            "substitution": f"{desc[0]}（{scope_label}）：本年度 {series[-1]['value'] if series else '缺失'}，上年度 {series[-2]['value'] if len(series) > 1 else '缺失'}，同比 {_fmt(chg, 2)}%",
            "lineage": {
                "datasets": ["imai_usda"],
                "as_of_date": series[-1]["date"] if series else None,
                "availability_note": (
                    "USDA PSD 数据按月修订，取每个市场年度最近一次报告值。"
                    + ("" if use_world else "本 QDC 分区为分国别明细，系统按各国最新月报求和汇总为全球口径。")
                ),
                "limitations": ["库存同比上升通常对应供应宽松，反之偏紧；需结合需求端独立判断。"],
            },
        },
    }


# ---- US equity ----

def _issuer_pattern(title: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 ]+", " ", title or "").upper()
    words = [w for w in cleaned.split() if w]
    return (" ".join(words[:2]) + "%") if words else "%"


def _us_detail(con: duckdb.DuckDBPyConnection, root: Path, ticker: str, series_limit: int) -> dict[str, Any]:
    px = _files(root, "us_stocks_1d")
    if not px:
        return _empty("us_equity", ticker, "us_stocks_1d_missing")
    rows = con.execute(
        "SELECT CAST(date AS VARCHAR), CAST(close AS DOUBLE) FROM read_parquet($f, union_by_name=true) WHERE ticker=$t AND close IS NOT NULL ORDER BY date DESC LIMIT 300",
        {"f": px, "t": ticker},
    ).fetchall()
    if not rows:
        return _empty("us_equity", ticker, "us_ticker_not_found")
    rows.reverse()
    pts = [(r[0][:10], float(r[1])) for r in rows]
    cur_d, cur_c = pts[-1]
    metrics: dict[str, Any] = {
        "close": _clean(cur_c, 3),
        "chg_1d_pct": _chg_pct(cur_c, pts[-2][1] if len(pts) > 1 else None),
        "chg_20d_pct": _chg_pct(cur_c, pts[-21][1] if len(pts) > 21 else None),
    }
    tables: list[dict[str, Any]] = []
    title = ""
    cik: int | None = None
    tk = _files(root, "us_fundamentals/tickers")
    if tk:
        tr = con.execute("SELECT CAST(cik AS BIGINT), title FROM read_parquet($f, union_by_name=true) WHERE ticker=$t LIMIT 1", {"f": tk, "t": ticker}).fetchone()
        if tr:
            cik, title = int(tr[0]), str(tr[1] or "")
    ratios = _files(root, "us_fundamentals/us_ratios")
    if ratios and cik is not None:
        rr = con.execute(
            """
            SELECT CAST(period_end AS VARCHAR), period_type, CAST(gross_margin AS DOUBLE), CAST(operating_margin AS DOUBLE), CAST(net_margin AS DOUBLE), CAST(roe AS DOUBLE)
            FROM read_parquet($f, union_by_name=true) WHERE cik=$c ORDER BY period_end DESC LIMIT 6
            """,
            {"f": ratios, "c": cik},
        ).fetchall()
        if rr:
            metrics["gross_margin_latest"] = _clean(rr[0][2], 4)
            metrics["roe_latest"] = _clean(rr[0][5], 4)
            if len(rr) > 1 and rr[1][2] is not None and rr[0][2] is not None:
                metrics["gross_margin_chg_pp"] = _clean((float(rr[0][2]) - float(rr[1][2])) * 100.0, 3)
            tables.append(
                {
                    "title": "最近财务比率（us_ratios）",
                    "columns": ["期末", "类型", "毛利率", "营业利润率", "净利率", "ROE"],
                    "rows": [[r[0], r[1], _clean(r[2], 4), _clean(r[3], 4), _clean(r[4], 4), _clean(r[5], 4)] for r in rr],
                }
            )
    f13 = _us_13f(con, root, title)
    if f13:
        metrics.update(f13["metrics"])
        tables.append(f13["table"])
    chg20 = metrics["chg_20d_pct"]
    sub = f"{ticker} 收盘 {cur_c:.2f}；20日涨跌 = ({cur_c:.2f}/{_fmt(pts[-21][1] if len(pts) > 21 else None, 2)} - 1) = {_fmt(chg20, 2)}%"
    if f13:
        m = f13["metrics"]
        sub += f"；13F 持有机构 {m.get('inst_holder_count')} 家（上期 {m.get('inst_holder_count_prev')}），变动 {_fmt(m.get('inst_holder_count_chg_pct'), 2)}%"
    return {
        "category": "us_equity",
        "key": ticker,
        "status": "available",
        "label": f"{ticker} · {title}" if title else ticker,
        "as_of": cur_d,
        "series": _series_pairs(pts[-series_limit:]),
        "series_label": f"{ticker} 日收盘价 (USD)",
        "metrics": metrics,
        "tables": tables,
        "tone": "up" if (metrics["chg_1d_pct"] or 0) > 0 else ("down" if (metrics["chg_1d_pct"] or 0) < 0 else "flat"),
        "summary_text": f"{ticker} {cur_c:.2f}" + (f" · {metrics['chg_1d_pct']:+.2f}%" if metrics["chg_1d_pct"] is not None else ""),
        "glassbox": {
            "formula": "20日涨跌% = (收盘_t / 收盘_{t-20} - 1) × 100；13F 机构数变动% = (本期持有机构数 / 上期 - 1) × 100（按 CUSIP 名称匹配，仅含普通股）",
            "substitution": sub,
            "lineage": {
                "datasets": ["us_stocks_1d", "us_fundamentals/tickers", "us_fundamentals/us_ratios", "imai_insthold/us_13f_holding"],
                "as_of_date": cur_d,
                "availability_note": (f13 or {}).get("availability_note") or "13F 数据缺失或未匹配到发行人。",
                "limitations": ["13F 为季度持仓披露，滞后至季末后最长 45 天，不代表当前持仓。", "发行人名称匹配可能遗漏别名写法，请对照 accession 原始申报核验。"],
            },
        },
    }


def _us_13f(con: duckdb.DuckDBPyConnection, root: Path, title: str) -> dict[str, Any] | None:
    files = _files(root, "imai_insthold/us_13f_holding")
    if not files or not title:
        return None
    recent = files[-3:]
    periods = [r[0] for r in con.execute(
        "SELECT DISTINCT CAST(period AS VARCHAR) p FROM read_parquet($f, union_by_name=true) ORDER BY p DESC LIMIT 2", {"f": recent}
    ).fetchall()]
    if not periods:
        return None
    pat = _issuer_pattern(title)
    p0 = periods[0][:10]
    p1 = periods[1][:10] if len(periods) > 1 else None
    cusip_row = con.execute(
        """
        SELECT cusip FROM read_parquet($f, union_by_name=true)
        WHERE CAST(period AS VARCHAR) LIKE $p0 AND upper(issuer) LIKE $pat AND putcall IS NULL
        GROUP BY cusip ORDER BY SUM(value_usd_k) DESC LIMIT 1
        """,
        {"f": recent, "p0": f"{p0}%", "pat": pat},
    ).fetchone()
    if not cusip_row:
        return None
    cusip = cusip_row[0]
    agg = con.execute(
        """
        SELECT substr(CAST(period AS VARCHAR), 1, 10) AS p, COUNT(DISTINCT cik), SUM(CAST(shares AS DOUBLE)), SUM(CAST(value_usd_k AS DOUBLE))
        FROM read_parquet($f, union_by_name=true)
        WHERE cusip=$c AND putcall IS NULL AND substr(CAST(period AS VARCHAR), 1, 10) = ANY($ps)
        GROUP BY 1 ORDER BY 1 DESC
        """,
        {"f": recent, "c": cusip, "ps": [p0] + ([p1] if p1 else [])},
    ).fetchall()
    cur_cnt = int(agg[0][1]) if agg else None
    prev_cnt = int(agg[1][1]) if len(agg) > 1 else None
    top = con.execute(
        """
        WITH cur AS (
            SELECT cik, MAX(manager_name) AS mgr, MAX(accession) AS accession, SUM(CAST(shares AS DOUBLE)) AS sh, SUM(CAST(value_usd_k AS DOUBLE)) AS val
            FROM read_parquet($f, union_by_name=true)
            WHERE cusip=$c AND putcall IS NULL AND CAST(period AS VARCHAR) LIKE $p0 GROUP BY cik
        ), prv AS (
            SELECT cik, SUM(CAST(shares AS DOUBLE)) AS sh FROM read_parquet($f, union_by_name=true)
            WHERE cusip=$c AND putcall IS NULL AND CAST(period AS VARCHAR) LIKE $p1 GROUP BY cik
        )
        SELECT cur.mgr, cur.sh, cur.val, cur.sh - COALESCE(prv.sh, 0.0) AS dsh, cur.accession, (prv.cik IS NULL) AS is_new
        FROM cur LEFT JOIN prv USING (cik) ORDER BY cur.val DESC LIMIT 10
        """,
        {"f": recent, "c": cusip, "p0": f"{p0}%", "p1": f"{p1 or '0000'}%"},
    ).fetchall()
    deadline = (date.fromisoformat(p0) + timedelta(days=45)).isoformat()
    metrics = {
        "inst_holder_count": cur_cnt,
        "inst_holder_count_prev": prev_cnt,
        "inst_holder_count_chg_pct": _chg_pct(cur_cnt, prev_cnt),
        "f13_period": p0,
        "f13_disclosure_deadline": deadline,
        "f13_cusip": cusip,
    }
    return {
        "metrics": metrics,
        "availability_note": f"13F 期末 {p0}，法定披露期限为期末后 45 天（{deadline}）；每条持仓均附 SEC accession 申报编号。",
        "table": {
            "title": f"13F 头部机构持仓（期末 {p0} · CUSIP {cusip} · 披露滞后 ≤45 天）",
            "columns": ["机构", "持股数", "市值(千美元)", "较上期持股变动", "新进", "accession 申报号"],
            "rows": [[r[0], _clean(r[1], 0), _clean(r[2], 0), _clean(r[3], 0), "是" if r[5] else "否", r[4]] for r in top],
        },
    }


# ---- HK ----

def _hk_detail(con: duckdb.DuckDBPyConnection, root: Path, code: str, series_limit: int) -> dict[str, Any]:
    code5 = code.split(".")[0].zfill(5)
    daily = _files(root, "hk_daily/full")
    cc = _files(root, "cn_hk_ccass/ccass_hold")
    if not daily and not cc:
        return _empty("hk_ccass", code5, "hk_sources_missing")
    px_rows = []
    if daily:
        px_rows = con.execute(
            "SELECT CAST(trade_date AS VARCHAR), CAST(close AS DOUBLE), CAST(pct_chg AS DOUBLE) FROM read_parquet($f, union_by_name=true) WHERE symbol=$s ORDER BY trade_date DESC LIMIT 300",
            {"f": daily, "s": code5},
        ).fetchall()
        px_rows.reverse()
    cc_rows = []
    cc_name = ""
    if cc:
        cc_rows = con.execute(
            "SELECT CAST(trade_date AS VARCHAR), CAST(hold_ratio AS DOUBLE), CAST(shareholding AS DOUBLE), name FROM read_parquet($f, union_by_name=true) WHERE ts_code=$s ORDER BY trade_date DESC LIMIT 300",
            {"f": cc, "s": f"{code5}.HK"},
        ).fetchall()
        cc_rows.reverse()
        if cc_rows:
            cc_name = str(cc_rows[-1][3] or "")
    if not px_rows and not cc_rows:
        return _empty("hk_ccass", code5, "hk_code_not_found")
    metrics: dict[str, Any] = {}
    tables: list[dict[str, Any]] = []
    as_of = None
    if px_rows:
        metrics["close"] = _clean(px_rows[-1][1], 3)
        metrics["pct_chg_1d"] = _clean(px_rows[-1][2], 3)
        as_of = px_rows[-1][0][:10]
    ratio_pts = [(r[0][:10], float(r[1])) for r in cc_rows if r[1] is not None]
    if ratio_pts:
        cur_d, cur_r = ratio_pts[-1]
        metrics["ccass_hold_ratio"] = _clean(cur_r, 3)
        base5 = _val_on_or_before(ratio_pts, _shift_day(cur_d, 7))
        base20 = _val_on_or_before(ratio_pts, _shift_day(cur_d, 28))
        metrics["ccass_ratio_chg_5d_pp"] = _clean(cur_r - base5, 3) if base5 is not None else None
        metrics["ccass_ratio_chg_20d_pp"] = _clean(cur_r - base20, 3) if base20 is not None else None
        sh_pts = [(r[0][:10], float(r[2])) for r in cc_rows if r[2] is not None]
        if sh_pts:
            sb20 = _val_on_or_before(sh_pts, _shift_day(cur_d, 28))
            metrics["ccass_shareholding_chg_20d_pct"] = _chg_pct(sh_pts[-1][1], sb20)
        as_of = as_of or cur_d
    fin = _files(root, "hk_fin_statements/full")
    if fin:
        fr = con.execute(
            """
            SELECT CAST(report_date AS VARCHAR), statement, item_name, CAST(amount AS DOUBLE)
            FROM read_parquet($f, union_by_name=true) WHERE code=$c
              AND CAST(report_date AS VARCHAR) = (SELECT MAX(CAST(report_date AS VARCHAR)) FROM read_parquet($f, union_by_name=true) WHERE code=$c)
            ORDER BY statement, item_name LIMIT 24
            """,
            {"f": fin, "c": code5},
        ).fetchall()
        if fr:
            tables.append(
                {
                    "title": f"最新财报摘要（{fr[0][0][:10]}）",
                    "columns": ["报表", "科目", "金额"],
                    "rows": [[r[1], r[2], _clean(r[3], 0)] for r in fr],
                }
            )
    c20 = metrics.get("ccass_ratio_chg_20d_pp")
    label = f"{code5} · {cc_name}" if cc_name else code5
    return {
        "category": "hk_ccass",
        "key": code5,
        "status": "available",
        "label": label,
        "as_of": as_of,
        "series": _series_pairs([(r[0], r[1]) for r in px_rows[-series_limit:]]) if px_rows else [],
        "series_label": f"{code5} 日收盘价 (HKD)",
        "series2": [{"date": d, "value": _clean(v, 3)} for d, v in ratio_pts[-series_limit:]],
        "series2_label": "CCASS 持股占比 %",
        "metrics": metrics,
        "tables": tables,
        "tone": "up" if (metrics.get("pct_chg_1d") or 0) > 0 else ("down" if (metrics.get("pct_chg_1d") or 0) < 0 else "flat"),
        "summary_text": f"{code5} " + (f"{metrics['close']:.2f}" if metrics.get("close") is not None else "--") + (f" · CCASS 20D {c20:+.2f}pp" if c20 is not None else ""),
        "glassbox": {
            "formula": "CCASS 持股占比 20D 变动(pp) = 当日占比 - 28 自然日前占比；持股股数 20D 变动% = (股数_t / 股数_{t-28d} - 1) × 100",
            "substitution": f"{code5} CCASS 占比 {_fmt(metrics.get('ccass_hold_ratio'), 3)}%；5D 变动 {_fmt(metrics.get('ccass_ratio_chg_5d_pp'), 3)}pp，20D 变动 {_fmt(c20, 3)}pp",
            "lineage": {
                "datasets": ["hk_daily/full", "cn_hk_ccass/ccass_hold", "hk_fin_statements/full"],
                "as_of_date": as_of,
                "availability_note": "CCASS 为港交所中央结算持股披露，反映托管集中度而非实际受益人；港股财报按报告期披露。",
                "limitations": ["CCASS 持股占比上升可能来自券商托管调仓，需结合其他证据独立判断。"],
            },
        },
    }


# ---- tariff / sanction / GTA ----

def _tariff_sanction_detail(con: duckdb.DuckDBPyConnection, root: Path, key: str) -> dict[str, Any]:
    if key.startswith("TARIFF:"):
        parts = key.split(":")
        if len(parts) != 3:
            return _empty("tariff_sanction", key, "bad_tariff_key")
        return _tariff_detail(con, root, key, parts[1].upper(), parts[2])
    if key.startswith("SANCTION:"):
        return _sanction_detail(con, root, key, key[9:])
    if key.startswith("GTA:"):
        return _gta_detail(con, root, key, key[4:])
    return _empty("tariff_sanction", key, "unknown_key_prefix")


def _tariff_detail(con: duckdb.DuckDBPyConnection, root: Path, key: str, economy: str, hs6: str) -> dict[str, Any]:
    cur = _files(root, "intl_tariff/tariff_hs6_current")
    if not cur:
        return _empty("tariff_sanction", key, "tariff_hs6_current_missing")
    rows = con.execute(
        "SELECT economy, hs6, CAST(rate_avg AS DOUBLE), CAST(n_lines AS BIGINT), CAST(n_rated AS BIGINT), CAST(n_ch99 AS BIGINT), source, CAST(observed_at AS VARCHAR) FROM read_parquet($f, union_by_name=true) WHERE hs6=$h ORDER BY economy",
        {"f": cur, "h": hs6},
    ).fetchall()
    target = next((r for r in rows if r[0] == economy), None)
    if target is None:
        return _empty("tariff_sanction", key, "tariff_hs6_not_found")
    tables: list[dict[str, Any]] = [
        {
            "title": f"HS{hs6} 三经济体现行关税对照",
            "columns": ["经济体", "平均税率(源字段 rate_avg)", "税则行数", "含税率行数", "附加条款(ch99)行数", "出处"],
            "rows": [[r[0], _clean(r[2], 4), r[3], r[4], r[5], r[6]] for r in rows],
        }
    ]
    lines = _files(root, "intl_tariff/tariff_line_official")
    if lines:
        lr = con.execute(
            "SELECT hts, description, duty_general, ch99_refs FROM read_parquet($f, union_by_name=true) WHERE economy=$e AND hs6=$h ORDER BY hts LIMIT 20",
            {"f": lines, "e": economy, "h": hs6},
        ).fetchall()
        if lr:
            tables.append({"title": f"{economy} HS{hs6} 官方税则行（原文）", "columns": ["税则号", "品名", "普通税率", "附加条款引用"], "rows": [[r[0], r[1], r[2], r[3]] for r in lr]})
    barrier = _files(root, "intl_tariff/trade_barrier_hs6")
    if barrier:
        br = con.execute(
            "SELECT importer, CAST(mfn_avg AS DOUBLE), CAST(n_ch99 AS BIGINT), CAST(gta_red AS BIGINT), CAST(gta_amber AS BIGINT), CAST(gta_green AS BIGINT), latest_measure FROM read_parquet($f, union_by_name=true) WHERE hs6=$h LIMIT 6",
            {"f": barrier, "h": hs6},
        ).fetchall()
        if br:
            tables.append({"title": f"HS{hs6} 贸易壁垒汇总（GTA 红/黄/绿）", "columns": ["进口方", "MFN均税", "ch99条数", "GTA红", "GTA黄", "GTA绿", "最新措施"], "rows": [[r[0], _clean(r[1], 4), r[2], r[3], r[4], r[5], r[6]] for r in br]})
    rate = _clean(target[2], 4)
    return {
        "category": "tariff_sanction",
        "key": key,
        "status": "available",
        "label": f"{economy} HS{hs6} 关税",
        "as_of": str(target[7])[:10] if target[7] else None,
        "series": [],
        "series_label": "",
        "metrics": {"rate_avg": rate, "n_lines": int(target[3] or 0), "n_ch99": int(target[5] or 0), "economy": economy, "hs6": hs6, "source": target[6]},
        "tables": tables,
        "tone": "up" if (rate or 0) > 0 else "flat",
        "summary_text": f"{economy} HS{hs6} · 均税率 {rate} · {int(target[3] or 0)} 线",
        "glassbox": {
            "formula": "均税率 = 该 HS6 下各税则行从价税率的简单平均（源字段 rate_avg）；附加条款数 = 含 Chapter 99 等附加关税条目的行数",
            "substitution": f"{economy} HS{hs6}：平均税率 {rate}，共 {int(target[3] or 0)} 个税则行，其中附加条款行 {int(target[5] or 0)} 个；出处：{target[6]}",
            "lineage": {
                "datasets": ["intl_tariff/tariff_hs6_current", "intl_tariff/tariff_line_official", "intl_tariff/trade_barrier_hs6"],
                "as_of_date": str(target[7])[:10] if target[7] else None,
                "availability_note": "关税为官方税则快照（observed_at），实际执行以海关公告与生效日为准。",
                "limitations": ["简单平均税率未按贸易额加权；含特定税/配额的税则行需查看官方原文。"],
            },
        },
    }


def _sanction_detail(con: duckdb.DuckDBPyConnection, root: Path, key: str, sid: str) -> dict[str, Any]:
    files = _files(root, "intl_trade_measures/sanction_entity")
    if not files:
        return _empty("tariff_sanction", key, "sanction_entity_missing")
    cols = [
        "_id", "source", "entity_number", "type", "programs", "name", "title", "addresses", "alt_names",
        "citizenships", "source_list_url", "start_date", "end_date", "remarks", "observed_at",
    ]
    sel = ", ".join(f"CAST({c} AS VARCHAR)" for c in cols)
    row = con.execute(f"SELECT {sel} FROM read_parquet($f, union_by_name=true) WHERE CAST(_id AS VARCHAR)=$i LIMIT 1", {"f": files, "i": sid}).fetchone()
    if not row:
        return _empty("tariff_sanction", key, "sanction_entity_not_found")
    raw = dict(zip(cols, row))
    labels = {
        "name": "名称(name)", "alt_names": "别名(alt_names)", "source": "出处清单(source)", "programs": "制裁计划(programs)",
        "remarks": "条款/备注(remarks)", "type": "类型(type)", "title": "头衔(title)", "addresses": "地址(addresses)",
        "citizenships": "国籍(citizenships)", "entity_number": "实体编号", "start_date": "生效日", "end_date": "失效日",
        "source_list_url": "清单链接", "observed_at": "采集时间",
    }
    table_rows = [[labels[c], raw[c] if raw[c] not in (None, "None") else ""] for c in labels]
    return {
        "category": "tariff_sanction",
        "key": key,
        "status": "available",
        "label": str(raw["name"]),
        "as_of": str(raw["observed_at"] or "")[:10] or None,
        "series": [],
        "series_label": "",
        "metrics": {"source": raw["source"], "programs": raw["programs"], "entity_number": raw["entity_number"]},
        "tables": [{"title": "制裁实体原文字段（原样展示，未做任何改写）", "columns": ["字段", "原文"], "rows": table_rows}],
        "raw_fields": raw,
        "tone": "down",
        "summary_text": f"{str(raw['name'])[:28]} · {str(raw['source'])[:24]}",
        "glassbox": {
            "formula": "清单命中 = 名称/别名与制裁清单实体原文匹配（零模糊改写）；本页逐字段原样展示 name / alt_names / source / programs / remarks",
            "substitution": f"实体 {raw['name']} 出现于清单《{raw['source']}》，制裁计划：{raw['programs'] or '无'}",
            "lineage": {
                "datasets": ["intl_trade_measures/sanction_entity"],
                "as_of_date": str(raw["observed_at"] or "")[:10] or None,
                "availability_note": "清单为官方公开名单采集快照，实际法律效力以发布机构最新公告为准。",
                "limitations": ["同名/近似名实体需用户依据地址、编号人工甄别，系统不做自动关联到 A 股公司。"],
            },
        },
    }


def _gta_detail(con: duckdb.DuckDBPyConnection, root: Path, key: str, iid: str) -> dict[str, Any]:
    files = _files(root, "intl_trade_measures/gta_interventions")
    if not files:
        return _empty("tariff_sanction", key, "gta_interventions_missing")
    cols = ["intervention_id", "state_act_title", "gta_evaluation", "implementing_jurisdictions", "affected_jurisdictions", "intervention_type", "mast_chapter", "affected_sectors", "intervention_url"]
    sel = ", ".join(f"CAST({c} AS VARCHAR)" for c in cols)
    row = con.execute(f"SELECT {sel} FROM read_parquet($f, union_by_name=true) WHERE CAST(intervention_id AS VARCHAR)=$i LIMIT 1", {"f": files, "i": iid}).fetchone()
    if not row:
        return _empty("tariff_sanction", key, "gta_intervention_not_found")
    raw = dict(zip(cols, row))
    return {
        "category": "tariff_sanction",
        "key": key,
        "status": "available",
        "label": str(raw["state_act_title"])[:90],
        "as_of": None,
        "series": [],
        "series_label": "",
        "metrics": {"gta_evaluation": raw["gta_evaluation"], "intervention_type": raw["intervention_type"]},
        "tables": [{"title": "GTA 贸易干预措施原文字段", "columns": ["字段", "原文"], "rows": [[c, raw[c] or ""] for c in cols]}],
        "tone": "down" if str(raw["gta_evaluation"]).lower() == "red" else "flat",
        "summary_text": f"GTA {raw['gta_evaluation']} · {str(raw['state_act_title'])[:40]}",
        "glassbox": {
            "formula": "GTA 评级(Red/Amber/Green) 为 Global Trade Alert 对该措施对外贸易歧视性的原始评估，本页不做二次打分",
            "substitution": f"措施 {raw['intervention_id']}：评级 {raw['gta_evaluation']}，类型 {raw['intervention_type']}，实施方 {raw['implementing_jurisdictions']}",
            "lineage": {
                "datasets": ["intl_trade_measures/gta_interventions"],
                "as_of_date": None,
                "availability_note": "GTA 数据为第三方公开库，更新存在滞后。",
                "limitations": ["受影响产业字段为 HS/部门原文，需用户自行映射到 A 股产业链。"],
            },
        },
    }


# ---- macro ----

def _macro_live_qdc_series(
    root: Path,
    mkey: str,
) -> tuple[list[tuple[str, float]], list[str], str]:
    """Read-only DuckDB fallback for 7 rate/spread/FX series when market_macro_erp_panel is not synced."""
    from app.market_cockpit.macro_erp import CN_AAA_CURVE, CN_GOV_CURVE, _lookup_with_calendar_ffill

    if mkey == "CN_ERP_300":
        return [], [], ""

    con = duckdb.connect()
    try:
        bond_f = _files(root, "cn_rate_cn/bond_yield")
        us_nom_f = _files(root, "cn_rate_cn/us_treasury_yield")
        us_real_f = _files(root, "cn_rate_cn/us_real_yield")
        fx_f = _files(root, "cn_fx_1d")

        if mkey in ("CN_10Y", "CN_TERM_SPREAD", "CN_CREDIT_SPREAD", "CN_US_10Y_SPREAD"):
            if not bond_f:
                return [], [], ""
            b_rows = con.execute(
                """
                SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, curve, tenor, AVG(CAST(yield AS DOUBLE)) AS y
                FROM read_parquet($f, union_by_name=true)
                WHERE (curve = $gov AND tenor IN ('1年', '10年'))
                   OR (curve = $aaa AND tenor = '10年')
                GROUP BY 1, 2, 3
                ORDER BY 1 ASC
                """,
                {"f": bond_f, "gov": CN_GOV_CURVE, "aaa": CN_AAA_CURVE},
            ).fetchall()
            c10: dict[str, float] = {}
            c1: dict[str, float] = {}
            caaa: dict[str, float] = {}
            for d, curve, tenor, y in b_rows:
                if y is None or not math.isfinite(float(y)):
                    continue
                if curve == CN_GOV_CURVE and tenor == "10年":
                    c10[str(d)] = float(y)
                elif curve == CN_GOV_CURVE and tenor == "1年":
                    c1[str(d)] = float(y)
                elif curve == CN_AAA_CURVE and tenor == "10年":
                    caaa[str(d)] = float(y)

            if mkey == "CN_10Y":
                return sorted(c10.items()), ["cn_rate_cn/bond_yield"], "中债10Y国债到期收益率 (%)"
            if mkey == "CN_TERM_SPREAD":
                pts = [(d, (c10[d] - c1[d]) * 100.0) for d in sorted(set(c10) & set(c1))]
                return pts, ["cn_rate_cn/bond_yield"], "期限利差 = (中债10Y - 中债1Y) × 100bp"
            if mkey == "CN_CREDIT_SPREAD":
                pts = [(d, (caaa[d] - c10[d]) * 100.0) for d in sorted(set(caaa) & set(c10))]
                return pts, ["cn_rate_cn/bond_yield"], "AAA 信用利差 = (AAA中票10Y - 国债10Y) × 100bp"
            if mkey == "CN_US_10Y_SPREAD":
                if not us_nom_f:
                    return [], [], ""
                u_rows = con.execute(
                    "SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, AVG(CAST(yield AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE tenor='10年' GROUP BY 1 ORDER BY 1 ASC",
                    {"f": us_nom_f},
                ).fetchall()
                u10 = {str(d): float(y) for d, y in u_rows if y is not None and math.isfinite(float(y))}
                u_days = sorted(u10.keys())
                pts = []
                for d in sorted(c10.keys()):
                    uv = _lookup_with_calendar_ffill(u_days, u10, d)
                    if uv is not None:
                        pts.append((d, (c10[d] - uv) * 100.0))
                return pts, ["cn_rate_cn/bond_yield", "cn_rate_cn/us_treasury_yield"], "中美10Y利差 = (中债10Y - 美债10Y) × 100bp"

        if mkey == "US_10Y_REAL":
            if not us_real_f:
                return [], [], ""
            rows = con.execute(
                "SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, AVG(CAST(yield AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE tenor='10Y' GROUP BY 1 ORDER BY 1 ASC",
                {"f": us_real_f},
            ).fetchall()
            pts = [(str(d), float(y)) for d, y in rows if y is not None and math.isfinite(float(y))]
            return pts, ["cn_rate_cn/us_real_yield"], "美债10Y TIPS 实际利率 (%)"

        if mkey == "US_BEI_10Y":
            if not us_nom_f or not us_real_f:
                return [], [], ""
            n_rows = con.execute(
                "SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, AVG(CAST(yield AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE tenor='10年' GROUP BY 1 ORDER BY 1 ASC",
                {"f": us_nom_f},
            ).fetchall()
            r_rows = con.execute(
                "SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, AVG(CAST(yield AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE tenor='10Y' GROUP BY 1 ORDER BY 1 ASC",
                {"f": us_real_f},
            ).fetchall()
            u10 = {str(d): float(y) for d, y in n_rows if y is not None and math.isfinite(float(y))}
            ur = {str(d): float(y) for d, y in r_rows if y is not None and math.isfinite(float(y))}
            pts = [(d, u10[d] - ur[d]) for d in sorted(set(u10) & set(ur))]
            return pts, ["cn_rate_cn/us_treasury_yield", "cn_rate_cn/us_real_yield"], "美债10Y盈亏平衡通胀 = 美债10Y名义 - 美债10Y TIPS实际"

        if mkey == "USDCNH":
            if not fx_f:
                return [], [], ""
            rows = con.execute(
                "SELECT substr(CAST(date AS VARCHAR), 1, 10) AS d, AVG(CAST(close AS DOUBLE)) FROM read_parquet($f, union_by_name=true) WHERE symbol='USDCNH' GROUP BY 1 ORDER BY 1 ASC",
                {"f": fx_f},
            ).fetchall()
            pts = [(str(d), float(c)) for d, c in rows if c is not None and math.isfinite(float(c))]
            return pts, ["cn_fx_1d"], "离岸人民币 USDCNH 日收盘价"
    finally:
        con.close()
    return [], [], ""


def _macro_detail(
    key: str,
    root: Path,
    cockpit_db_path: str | Path | None,
    series_limit: int,
) -> dict[str, Any]:
    from app.market_cockpit.macro_erp import get_macro_erp_panel

    spec = next((m for m in MACRO_ITEMS if m[0] == key.upper()), None)
    if spec is None:
        return _empty("macro_rate", key, "macro_key_not_found")
    mkey, label, col, unit = spec
    panel = get_macro_erp_panel(limit=2500, db_path=Path(cockpit_db_path) if cockpit_db_path else None)
    series_rows: list[tuple[str, float]] = []
    g: dict[str, Any] = {}
    live_datasets: list[str] = []
    live_formula = ""
    used_live_fallback = False

    if panel.get("status") == "ready":
        series_rows = [(str(r["trade_day"])[:10], float(r[col])) for r in panel["series"] if r.get(col) is not None]
        g = panel.get("glassbox") or {}

    if not series_rows:
        pts_live, live_datasets, live_formula = _macro_live_qdc_series(root, mkey)
        if pts_live:
            series_rows = pts_live[-2500:]
            used_live_fallback = True
        else:
            empty_res = _empty("macro_rate", mkey, panel.get("reason") or "macro_series_empty")
            empty_res["label"] = label
            return empty_res

    vals = [float(v) for _d, v in series_rows]
    cur_d, cur_v = series_rows[-1][0], float(series_rows[-1][1])
    pts = [(d[:10], float(v)) for d, v in series_rows]
    base20 = _val_on_or_before(pts, _shift_day(cur_d, 28))
    metrics = {
        "value": _clean(cur_v, 4),
        "unit": unit,
        "rank_5y": _pct_rank(vals[-1250:], cur_v),
        "rank_10y": _pct_rank(vals[-2500:], cur_v),
        "chg_4w": _clean(cur_v - base20, 4) if base20 is not None else None,
    }
    lineage = (
        {
            "datasets": live_datasets,
            "as_of_date": cur_d,
            "availability_note": "由 QDC 原始利率/汇率分区零拷贝只读直出（market_macro_erp_panel 尚未盘后同步时的透明降级路径）。",
            "limitations": ["仅呈现客观利率/利差/汇率与历史分位，不构成买卖建议。"],
        }
        if used_live_fallback
        else (g.get("lineage") or {"datasets": ["market_macro_erp_panel"], "as_of_date": cur_d, "availability_note": "", "limitations": []})
    )
    return {
        "category": "macro_rate",
        "key": mkey,
        "status": "available",
        "label": label,
        "as_of": cur_d,
        "series": [{"date": d, "value": _clean(v, 4)} for d, v in pts[-series_limit:]],
        "series_label": f"{label} ({unit})".strip(),
        "metrics": metrics,
        "tables": [],
        "tone": "flat",
        "summary_text": f"{label} · {cur_v:.2f}{unit}",
        "glassbox": {
            "formula": live_formula if used_live_fallback else (g.get("formula") or ""),
            "substitution": (
                f"{label} 当前 {cur_v:.4f}{unit}；5Y 分位 {_fmt(metrics['rank_5y'], 1)}%，10Y 分位 {_fmt(metrics['rank_10y'], 1)}%"
                if used_live_fallback
                else (g.get("substitution") or f"{label} 当前 {cur_v:.4f}{unit}；5Y 分位 {_fmt(metrics['rank_5y'], 1)}%，10Y 分位 {_fmt(metrics['rank_10y'], 1)}%")
            ),
            "lineage": lineage,
        },
    }


# ----------------------------------------------------------------------------
# Lightweight snapshots (bubble summaries)
# ----------------------------------------------------------------------------

def get_item_snapshot(
    category: str,
    key: str,
    *,
    qdc_root: str | Path | None = None,
    cockpit_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Lightweight summary for bubble rendering (reuses detail with a tiny series window)."""
    base: dict[str, Any] = {"category": category, "key": key, "status": "not_found", "label": key, "summary_text": key, "tone": "flat", "as_of": None}
    try:
        detail = get_item_detail(category, key, qdc_root=qdc_root, cockpit_db_path=cockpit_db_path, series_limit=2)
    except (ValueError, OSError, duckdb.Error) as exc:
        base["reason"] = str(exc)[:160]
        return base
    if detail.get("status") == "not_found":
        base["reason"] = detail.get("reason")
        return base
    return {
        "category": category,
        "key": key,
        "status": detail.get("status", "available"),
        "label": detail.get("label", key),
        "summary_text": detail.get("summary_text", key),
        "tone": detail.get("tone", "flat"),
        "as_of": detail.get("as_of"),
    }
