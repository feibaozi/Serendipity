"""0-LLM transparent rule glass-box interpretation & local news evidence (Package E5).

Strict Glass-Box Constitution:
- Zero black-box scores or buy/sell signals.
- Every rule explicitly exposes:
  1. `rule_id` & `triggered_condition` (exact threshold & observed numeric values)
  2. `objective_reading` (factual market-structure characterization)
  3. `affected_sectors` (transparent category -> A-share sector / industry chain dictionary)
- Local news corroboration performs 0-LLM keyword matching against read-only
  `serendipity_app.sqlite` (`news_policy_raw_v2`) and/or QDC `imai_news` (top 5 recent).
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any

import duckdb

from app.db import connection as db_connection
from app.global_ref.queries import COMMODITY_META, commodity_group
from app.platform_data.sync_engine import default_qdc_root

# Transparent category / symbol -> A-share sector & chain mapping dictionary
COMMODITY_SECTOR_DICT: dict[str, list[str]] = {
    "CU": ["上游铜矿/冶炼", "电力设备与特高压", "AI算力高速铜缆", "新能源线束"],
    "AL": ["电解铝与铝加工", "新能源汽车轻量化", "光伏边框"],
    "AU": ["黄金采掘与冶炼", "珠宝消费"],
    "AG": ["白银冶炼", "光伏银浆"],
    "LC": ["锂矿与锂盐加工", "动力与储能电池"],
    "SI": ["工业硅与有机硅", "光伏多晶硅上游"],
    "PS": ["光伏多晶硅与硅片"],
    "I": ["铁矿石贸易", "普钢与特钢冶炼"],
    "RB": ["建筑钢材", "基建与地产链"],
    "HC": ["板材钢铁", "工程机械与造船"],
    "J": ["焦炭与煤化工", "钢铁冶炼成本端"],
    "JM": ["炼焦煤开采", "钢铁冶炼成本端"],
    "SC": ["油气开采", "油服装备", "炼化与煤化工替代"],
    "FU": ["航运燃料成本端", "炼化"],
    "MA": ["煤化工/甲醇", "烯烃产业链"],
    "TA": ["聚酯与化纤"],
    "SA": ["纯碱化工", "光伏玻璃与浮法玻璃成本端"],
    "FG": ["建筑与光伏玻璃"],
    "LH": ["生猪养殖", "饲料与动保"],
    "M": ["饲料加工", "养殖成本端"],
    "NI": ["镍矿与三元正极材料", "不锈钢"],
    "SN": ["锡矿冶炼", "电子焊料与半导体封装"],
}

COMMODITY_GROUP_SECTORS: dict[str, list[str]] = {
    "nonferrous": ["有色金属采掘与冶炼", "新能源与电力设备材料"],
    "precious": ["贵金属矿业", "避险与利率敏感资产"],
    "ferrous": ["黑色冶炼与煤焦矿", "基建与工程机械"],
    "energy_chem": ["基础化工与石油石化", "下游制造业成本端"],
    "agri": ["农林牧渔与饲料加工", "食品饮料成本端"],
}

SHIPPING_ENERGY_SECTORS: dict[str, list[str]] = {
    "BDI": ["干散货航运", "铁矿/煤炭大宗贸易", "船舶制造"],
    "BCI": ["好望角型干散货航运", "铁矿石进口链"],
    "BPI": ["煤炭与粮食海运"],
    "BDTI": ["油运(VLCC)", "炼化与能源贸易"],
    "BCTI": ["成品油轮航运", "炼化出口"],
    "WCI": ["集装箱航运(中远/出口链)", "港口与跨境电商物流"],
    "EIA": ["油气开采与油服", "炼化与煤化工", "航空与物流成本端"],
    "USDA": ["农业种植与种业", "饲料养殖与油脂加工"],
}

US_EQUITY_SECTORS: dict[str, list[str]] = {
    "NVDA": ["AI算力服务器与光模块", "PCB/覆铜板与液冷", "国产算力芯片映射"],
    "AAPL": ["果链消费电子组装与精密零组件", "端侧AI硬件"],
    "MSFT": ["云计算与数据中心(IDC)", "企业级AI软件与SaaS"],
    "TSLA": ["新能源汽车与电池链", "人形机器人与自动驾驶"],
    "AMD": ["AI服务器与先进封装", "CPU/GPU国产替代映射"],
    "AVGO": ["高速交换机/ASIC芯片", "光通信与铜缆互连"],
    "MU": ["存储芯片(HBM/DRAM)与模组", "半导体封测"],
    "LLY": ["GLP-1减肥药多肽原料药", "CXO与创新药"],
    "CAT": ["工程机械出口链", "矿山与基建装备"],
    "META": ["AI数据中心资本开支", "AI眼镜与端侧硬件"],
    "GOOGL": ["AI基础设施与光网络", "大模型应用生态"],
    "AMZN": ["跨境电商与出海链", "云基础设施"],
}

HK_SECTOR_HINTS: dict[str, list[str]] = {
    "00700": ["港股互联网龙头", "游戏/传媒与AI应用", "南向资金风向标"],
    "09988": ["港股电商与云计算", "AI服务器资本开支链"],
    "01810": ["消费电子与智能汽车链", "AIoT硬件生态"],
    "03690": ["本地生活与港股互联网", "消费景气度风向标"],
    "00941": ["高股息红利央企", "运营商算力资本开支"],
    "01211": ["新能源汽车整车与电池链"],
    "00388": ["港股流动性与券商情绪风向标"],
}

TARIFF_HS6_SECTORS: dict[str, list[str]] = {
    "854231": ["半导体芯片设计与制造", "半导体设备与材料国产替代"],
    "854239": ["集成电路与模拟/功率半导体"],
    "850760": ["锂离子动力与储能电池出海链"],
    "870380": ["新能源汽车整车出海链"],
}

MACRO_SECTORS: dict[str, list[str]] = {
    "CN_ERP_300": ["宽基指数估值锚(沪深300)", "红利与核心资产定价"],
    "CN_10Y": ["高股息红利/公用事业", "银行保险与长久期成长股"],
    "CN_TERM_SPREAD": ["银行净息差预期", "顺周期与宽信用敏感板块"],
    "CN_CREDIT_SPREAD": ["高评级信用债与城投", "地产与民营融资敏感板块"],
    "CN_US_10Y_SPREAD": ["北向/外资审美核心资产", "出口链与汇率敏感板块"],
    "US_10Y_REAL": ["黄金与贵金属", "全球科技成长股贴现率锚"],
    "US_BEI_10Y": ["上游资源品与通胀交易链", "有色/油气/化工"],
    "USDCNH": ["出口制造(家电/机械/纺服)", "航空/造纸外币负债板块", "港股流动性"],
}


def _sectors_for(category: str, key: str) -> list[str]:
    k = key.upper()
    if category == "commodity":
        return COMMODITY_SECTOR_DICT.get(k) or COMMODITY_GROUP_SECTORS.get(commodity_group(k), ["大宗商品周期链"])
    if category == "shipping_energy":
        if k.startswith("SHIP:"):
            return SHIPPING_ENERGY_SECTORS.get(k[5:], ["航运与国际贸易物流"])
        if k.startswith("EIA:"):
            return SHIPPING_ENERGY_SECTORS["EIA"]
        if k.startswith("USDA:"):
            return SHIPPING_ENERGY_SECTORS["USDA"]
        return ["航运/能源/农产品大宗链"]
    if category == "us_equity":
        return US_EQUITY_SECTORS.get(k, ["美股同业映射板块", "全球供应链出海标的"])
    if category == "hk_ccass":
        code5 = k.split(".")[0].zfill(5)
        return HK_SECTOR_HINTS.get(code5, ["港股通与A+H估值联动板块", "外资/南向资金托管风向"])
    if category == "tariff_sanction":
        if k.startswith("TARIFF:"):
            parts = k.split(":")
            hs6 = parts[2] if len(parts) == 3 else ""
            return TARIFF_HS6_SECTORS.get(hs6, ["对应 HS6 出口制造链", "国产替代与转口贸易链"])
        if k.startswith("SANCTION:"):
            return ["自主可控与国产替代产业链", "跨境供应链合规核查（请人工甄别，系统不自动挂股）"]
        return ["跨境贸易与出海产业链"]
    if category == "macro_rate":
        return MACRO_SECTORS.get(k, ["全市场利率与估值定价锚"])
    return []


def _news_keywords_for(category: str, key: str, label: str) -> list[str]:
    k = key.upper()
    if category == "commodity":
        cn = (COMMODITY_META.get(k) or (k,))[0]
        clean_cn = cn.replace("沪", "").replace("郑", "")
        return list(dict.fromkeys([cn, clean_cn, k]))
    if category == "shipping_energy":
        if k.startswith("SHIP:"):
            code = k[5:]
            return [code, "航运", "运价"]
        if k.startswith("EIA:"):
            return ["原油", "EIA", "石油"]
        return ["USDA", "农产品", "大豆", "玉米"]
    if category == "us_equity":
        alias_map = {
            "NVDA": ["英伟达", "NVDA", "算力"],
            "AAPL": ["苹果", "AAPL", "果链"],
            "MSFT": ["微软", "MSFT"],
            "TSLA": ["特斯拉", "TSLA"],
            "AMD": ["AMD", "超威"],
            "AVGO": ["博通", "AVGO"],
            "MU": ["美光", "存储芯片"],
            "LLY": ["礼来", "减肥药"],
            "META": ["Meta", "AI眼镜"],
            "GOOGL": ["谷歌", "Google"],
            "AMZN": ["亚马逊", "AWS"],
        }
        return alias_map.get(k, [k])
    if category == "hk_ccass":
        base = label.split("·")[-1].strip() if "·" in label else key
        return [w for w in (base[:6], key) if len(w) >= 2]
    if category == "tariff_sanction":
        if k.startswith("TARIFF:"):
            parts = k.split(":")
            return ["关税", parts[2] if len(parts) == 3 else "贸易", "进出口"]
        if k.startswith("SANCTION:"):
            first_word = (label.split() or [label])[0][:16]
            return [w for w in (first_word, "制裁", "实体清单") if len(w) >= 2]
        return ["贸易", "关税"]
    if category == "macro_rate":
        macro_kw = {
            "CN_ERP_300": ["股债", "沪深300", "国债收益率"],
            "CN_10Y": ["国债收益率", "十年期国债", "央行"],
            "CN_TERM_SPREAD": ["收益率曲线", "期限利差", "国债"],
            "CN_CREDIT_SPREAD": ["信用债", "信用利差", "中票"],
            "CN_US_10Y_SPREAD": ["中美利差", "美债", "国债收益率"],
            "US_10Y_REAL": ["美债", "实际利率", "美联储"],
            "US_BEI_10Y": ["美国通胀", "美联储", "CPI"],
            "USDCNH": ["人民币汇率", "离岸人民币", "美元"],
        }
        return macro_kw.get(k, ["利率", "宏观"])
    return []


def evaluate_rule_reading(detail: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 0-LLM rule-based glass-box interpretation for any external reference detail."""
    cat = str(detail.get("category") or "")
    key = str(detail.get("key") or "")
    m = detail.get("metrics") or {}
    sectors = _sectors_for(cat, key)
    rules: list[dict[str, Any]] = []

    if detail.get("status") != "available":
        return {
            "mode": "0_llm_deterministic_rules",
            "llm_calls": 0,
            "affected_sectors": sectors,
            "rules": [
                {
                    "rule_id": "data_unavailable",
                    "triggered_condition": f"数据源状态 = {detail.get('status')}（原因：{detail.get('reason') or '无'}）",
                    "objective_reading": "当前标的在本地 QDC 源中暂无有效观测，按 ADR-02 透明降级，不做推测。",
                    "severity": "muted",
                }
            ],
        }

    if cat == "commodity":
        prem = m.get("spot_premium_pct")
        rk = m.get("spot_premium_rank_3y")
        inv_d = m.get("inventory_20d_destock_pct")
        rec_d = m.get("receipt_20d_destock_pct")
        destock = inv_d if inv_d is not None else rec_d
        if rk is not None and rk >= 80.0 and (destock is not None and destock >= 10.0):
            rules.append({
                "rule_id": "commodity_tight_spot_and_destock",
                "triggered_condition": f"现货升水 3Y 分位 {rk:.1f}% ≥ 80% 且 20日去库率 {destock:.1f}% ≥ 10%",
                "objective_reading": "现货升水处于近 3 年高位并伴随显著去库，呈现典型的现货偏紧结构特征。",
                "severity": "high",
            })
        elif rk is not None and rk >= 80.0:
            rules.append({
                "rule_id": "commodity_high_spot_premium",
                "triggered_condition": f"现货升水 {prem:+.2f}%（3Y 分位 {rk:.1f}% ≥ 80%）",
                "objective_reading": "现货相对主力期货呈高位升水（期货贴水），近端供给偏紧或远月悲观贴水较深。",
                "severity": "medium",
            })
        elif rk is not None and rk <= 20.0:
            rules.append({
                "rule_id": "commodity_low_spot_premium",
                "triggered_condition": f"现货升水 {prem:+.2f}%（3Y 分位 {rk:.1f}% ≤ 20%）",
                "objective_reading": "现货相对期货处于近 3 年低位（深升水结构/Contango），现货端供应相对宽松。",
                "severity": "info",
            })
        if destock is not None and destock <= -15.0:
            rules.append({
                "rule_id": "commodity_rapid_restock",
                "triggered_condition": f"20日库存/仓单去库率 {destock:.1f}% ≤ -15%（即累库 ≥ 15%）",
                "objective_reading": "近 20 日显性库存/仓单快速累积，需留意现货承压与下游需求消化节奏。",
                "severity": "warn",
            })
    elif cat == "shipping_energy":
        rk = m.get("rank_1y") if "rank_1y" in m else m.get("rank_window")
        chg4 = m.get("chg_4w_pct")
        yoy = m.get("ending_stocks_yoy_pct")
        if chg4 is not None and chg4 >= 15.0:
            rules.append({
                "rule_id": "shipping_4w_surge",
                "triggered_condition": f"4周涨幅 {chg4:+.1f}% ≥ +15%",
                "objective_reading": "运价指数近 4 周快速走高，反映航线运力趋紧或旺季抢运特征。",
                "severity": "high",
            })
        elif chg4 is not None and chg4 <= -15.0:
            rules.append({
                "rule_id": "shipping_4w_drop",
                "triggered_condition": f"4周跌幅 {chg4:+.1f}% ≤ -15%",
                "objective_reading": "运价指数近 4 周显著回落，海运供需趋松。",
                "severity": "warn",
            })
        if rk is not None and rk >= 80.0:
            rules.append({
                "rule_id": "shipping_energy_high_percentile",
                "triggered_condition": f"历史窗口分位 {rk:.1f}% ≥ 80%",
                "objective_reading": "当前观测点位位于近 1 年/窗口高位区间。",
                "severity": "medium",
            })
        elif rk is not None and rk <= 20.0:
            rules.append({
                "rule_id": "shipping_energy_low_percentile",
                "triggered_condition": f"历史窗口分位 {rk:.1f}% ≤ 20%",
                "objective_reading": "当前观测点位位于近 1 年/窗口低位区间。",
                "severity": "info",
            })
        if yoy is not None and abs(yoy) >= 10.0:
            rules.append({
                "rule_id": "usda_stock_yoy_shift",
                "triggered_condition": f"USDA World 期末库存同比 {yoy:+.1f}%（|同比| ≥ 10%）",
                "objective_reading": "全球期末库存同比变动显著：" + ("库存去化偏紧。" if yoy < 0 else "库存累积偏宽松。"),
                "severity": "medium",
            })
    elif cat == "us_equity":
        chg20 = m.get("chg_20d_pct")
        inst_chg = m.get("inst_holder_count_chg_pct")
        gm_chg = m.get("gross_margin_chg_pp")
        if chg20 is not None and abs(chg20) >= 10.0:
            rules.append({
                "rule_id": "us_equity_20d_move",
                "triggered_condition": f"近20交易日涨跌 {chg20:+.2f}%（|涨跌| ≥ 10%）",
                "objective_reading": "美股标的近 1 月出现显著趋势波动，可作为对应 A 股产业链映射情绪与景气参照。",
                "severity": "high" if chg20 > 0 else "warn",
            })
        if inst_chg is not None and abs(inst_chg) >= 3.0:
            rules.append({
                "rule_id": "us_13f_holder_shift",
                "triggered_condition": f"13F 持有机构家数环比 {inst_chg:+.2f}%（期末 {m.get('f13_period')}，45天披露滞后）",
                "objective_reading": "最近季度 13F 机构覆盖广度" + ("扩散。" if inst_chg > 0 else "收缩。") + "（注意 45 天披露滞后，不代表当前持仓。）",
                "severity": "info",
            })
        if gm_chg is not None and abs(gm_chg) >= 1.5:
            rules.append({
                "rule_id": "us_gross_margin_shift",
                "triggered_condition": f"最新财报毛利率环比变动 {gm_chg:+.2f} 个百分点",
                "objective_reading": "头部海外龙头的盈利能力边际" + ("改善。" if gm_chg > 0 else "承压。"),
                "severity": "info",
            })
    elif cat == "hk_ccass":
        c20 = m.get("ccass_ratio_chg_20d_pp")
        c5 = m.get("ccass_ratio_chg_5d_pp")
        if c20 is not None and abs(c20) >= 0.5:
            rules.append({
                "rule_id": "hk_ccass_20d_shift",
                "triggered_condition": f"CCASS 持股占比 20D 变动 {c20:+.2f}pp（|变动| ≥ 0.50pp）",
                "objective_reading": "港交所中央结算托管比例近 20 日" + ("显著抬升，筹码托管趋向集中。" if c20 > 0 else "显著回落，存在托管转出或减持可能。"),
                "severity": "medium",
            })
        elif c5 is not None and abs(c5) >= 0.3:
            rules.append({
                "rule_id": "hk_ccass_5d_shift",
                "triggered_condition": f"CCASS 持股占比 5D 变动 {c5:+.2f}pp",
                "objective_reading": "近 5 日 CCASS 托管比例出现短期异动。",
                "severity": "info",
            })
    elif cat == "tariff_sanction":
        if key.upper().startswith("TARIFF:"):
            n_ch99 = int(m.get("n_ch99") or 0)
            rate = m.get("rate_avg")
            if n_ch99 > 0:
                rules.append({
                    "rule_id": "tariff_ch99_extra_duty",
                    "triggered_condition": f"存在 Chapter 99 / 附加关税条目（n_ch99 = {n_ch99} > 0），基础均税率 {rate}",
                    "objective_reading": "该 HS6 税目命中附加关税条款，实际进口综合税率可能显著高于基础 MFN 税率，需查阅下方官方税则行原文。",
                    "severity": "high",
                })
            else:
                rules.append({
                    "rule_id": "tariff_baseline_snapshot",
                    "triggered_condition": f"基础均税率 rate_avg = {rate}，税则行 {m.get('n_lines')} 条，附加条款行 {n_ch99} 条",
                    "objective_reading": "当前税则快照未见 ch99 附加条目，请对照三经济体对照表与 GTA 壁垒记录综合核查。",
                    "severity": "info",
                })
        elif key.upper().startswith("SANCTION:"):
            rules.append({
                "rule_id": "sanction_verbatim_record",
                "triggered_condition": f"命中公开制裁清单《{m.get('source')}》（计划：{m.get('programs') or '见原文'}）",
                "objective_reading": "原样披露官方制裁清单记录，系统绝不做自动关联到 A 股实体，请由研究员结合地址/股权人工核验。",
                "severity": "high",
            })
        else:
            rules.append({
                "rule_id": "gta_intervention_record",
                "triggered_condition": f"GTA 原始评估 = {m.get('gta_evaluation')} · 类型 = {m.get('intervention_type')}",
                "objective_reading": "原样披露 Global Trade Alert 贸易干预措施记录。",
                "severity": "medium",
            })
    elif cat == "macro_rate":
        r5 = m.get("rank_5y")
        r10 = m.get("rank_10y")
        rk = r10 if r10 is not None else r5
        if rk is not None and rk >= 80.0:
            rules.append({
                "rule_id": "macro_high_percentile",
                "triggered_condition": f"历史分位 = {rk:.1f}% ≥ 80%（当前值 {m.get('value')}{m.get('unit', '')}）",
                "objective_reading": "该宏观指标处于历史高位分位带，对利率敏感/股债比价定价具有较强参考意义。",
                "severity": "medium",
            })
        elif rk is not None and rk <= 20.0:
            rules.append({
                "rule_id": "macro_low_percentile",
                "triggered_condition": f"历史分位 = {rk:.1f}% ≤ 20%（当前值 {m.get('value')}{m.get('unit', '')}）",
                "objective_reading": "该宏观指标处于历史低位分位带。",
                "severity": "info",
            })

    if not rules:
        rules.append({
            "rule_id": "neutral_observation",
            "triggered_condition": "未触发极端分位或大幅异动阈值（当前处于常态观察区间）",
            "objective_reading": "各项观测指标位于常态区间，请结合下方曲线、算式与明细表独立研判。",
            "severity": "muted",
        })

    return {
        "mode": "0_llm_deterministic_rules",
        "llm_calls": 0,
        "affected_sectors": sectors,
        "rules": rules,
    }


def search_related_local_news(
    category: str,
    key: str,
    label: str,
    *,
    limit: int = 5,
    app_db_path: str | Path | None = None,
    qdc_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """0-LLM read-only keyword search for up to `limit` recent corroborating local news items."""
    raw_kws = [kw for kw in _news_keywords_for(category, key, label) if kw and len(kw) >= 2]
    # Avoid 2-char ASCII ticker false matches inside unrelated English words (e.g. "CU" inside "Securities")
    filtered_kws = [kw for kw in raw_kws if not (kw.isascii() and len(kw) <= 2)]
    keywords = filtered_kws or raw_kws
    if not keywords:
        return []
    lim = max(1, min(int(limit), 10))
    results: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    # 1. Read-only search in serendipity_app.sqlite (news_policy_raw_v2) if present
    db_path = Path(app_db_path).resolve() if app_db_path else db_connection.get_v2_db_path()
    if db_path.is_file():
        try:
            conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='news_policy_raw_v2'"
                ).fetchone()
                if has_tbl:
                    where = " OR ".join("title LIKE ?" for _ in keywords[:3])
                    params = [f"%{kw}%" for kw in keywords[:3]] + [lim]
                    rows = conn.execute(
                        f"""
                        SELECT news_id, title, source, published_at, available_date
                        FROM news_policy_raw_v2
                        WHERE {where}
                        ORDER BY COALESCE(available_date, published_at) DESC
                        LIMIT ?
                        """,
                        params,
                    ).fetchall()
                    for r in rows:
                        t = str(r["title"] or "").strip()
                        if t and t not in seen_titles:
                            seen_titles.add(t)
                            results.append({
                                "news_id": str(r["news_id"]),
                                "title": t,
                                "source": str(r["source"] or "app_db"),
                                "available_date": str(r["available_date"] or r["published_at"] or "")[:10],
                                "origin": "serendipity_app",
                            })
            finally:
                conn.close()
        except Exception:
            pass

    if len(results) >= lim:
        return results[:lim]

    # 2. Fallback / supplement: read-only DuckDB scan of latest 2 weekly/monthly QDC imai_news partitions
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    news_dir = root / "imai_news"
    if news_dir.exists():
        pq = sorted(news_dir.rglob("*.parquet"))
        # Prefer recent weekly/monthly files (small & fast)
        recent = [p.as_posix() for p in pq if "week" in p.name or len(p.stem) == 7][-2:]
        if not recent and pq:
            recent = [pq[-1].as_posix()]
        if recent:
            con = duckdb.connect()
            try:
                pats = [f"%{kw}%" for kw in keywords[:3]]
                conds = " OR ".join(f"title ILIKE $p{i}" for i in range(len(pats)))
                bind: dict[str, Any] = {"f": recent, "lim": lim}
                for i, p in enumerate(pats):
                    bind[f"p{i}"] = p
                rows = con.execute(
                    f"""
                    SELECT CAST(news_id AS VARCHAR), title, source, CAST(available_date AS VARCHAR)
                    FROM read_parquet($f, union_by_name=true)
                    WHERE title IS NOT NULL AND ({conds})
                    ORDER BY available_date DESC
                    LIMIT $lim
                    """,
                    bind,
                ).fetchall()
                for nid, title, src, adate in rows:
                    t = str(title or "").strip()
                    if t and t not in seen_titles:
                        seen_titles.add(t)
                        results.append({
                            "news_id": str(nid),
                            "title": t,
                            "source": str(src or "imai_news"),
                            "available_date": str(adate or "")[:10],
                            "origin": "qdc_imai_news",
                        })
                        if len(results) >= lim:
                            break
            except Exception:
                pass
            finally:
                con.close()

    return results[:lim]
