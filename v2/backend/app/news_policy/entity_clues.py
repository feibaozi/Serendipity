"""Zero-LLM high-quality unmapped frequent entity clues from news_event_profile_v2 (SOP 20 Package N1).

Four quality mechanisms:
1. Generic/stopword/financial-metric/broad-index/anonymous-pronoun filtering + non-[market] weighting.
2. Homonym context clustering by event category + claim n-gram/domain-keyword similarity.
3. Exclusion of existing standard_object_v2 (name + aliases) + merging of similar candidate expressions
   into canonical_name + candidate_aliases.
4. Strictly read-only (never inserts into standard_object_v2); emits structured wizard_seed payload
   for M2 Domain Config Wizard / standard object creation pipeline.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
import re
import sqlite3
from typing import Any

# Mechanism 1: Stopwords, generic corporate/financial/market terms, broad indices, anonymous actors
_STOPWORDS: frozenset[str] = frozenset(
    {
        "公司", "本公司", "上市公司", "母公司", "子公司", "全资子公司", "控股子公司", "参股公司",
        "标的公司", "目标公司", "交易对方", "对手方", "甲方", "乙方", "丙方", "合作方", "相关方",
        "客户", "大客户", "核心客户", "下游客户", "上游客户", "供应商", "核心供应商", "厂商", "企业",
        "股东", "控股股东", "大股东", "实际控制人", "实控人", "一致行动人", "董事会", "监事会", "管理层",
        "高管", "董事长", "总经理", "投资者", "机构", "机构投资者", "外资", "北向资金", "主力资金",
        "券商", "基金", "公募基金", "私募基金", "银行", "保险", "险资", "游资", "股民", "散户",
        "市场", "股市", "A股", "港股", "美股", "中概股", "两市", "大盘", "个股", "龙头", "龙头股",
        "行业", "板块", "概念股", "产业链", "供应链", "上下游", "上游", "中游", "下游", "领域", "赛道",
        "国家", "政府", "部门", "有关部门", "监管部门", "地方政府", "国内", "国外", "海外", "全球",
        "中国", "美国", "欧洲", "日本", "韩国", "全球市场", "国内市场", "海外市场",
        "产品", "项目", "业务", "订单", "合同", "协议", "框架协议", "合作协议", "资金", "资本",
        "股权", "股份", "股票", "股价", "市值", "总市值", "流通市值", "成交额", "成交量", "换手率",
        "涨停", "跌停", "连板", "一字板", "首板", "炸板", "涨幅", "跌幅", "收盘价", "开盘价",
        "营收", "营业收入", "收入", "净利润", "归母净利润", "扣非净利润", "利润", "利润总额",
        "毛利率", "净利率", "毛利", "现金流", "经营现金流", "资产负债率", "总资产", "净资产",
        "每股收益", "eps", "roe", "roa", "pe", "pb", "ps", "ebitda", "同比", "环比", "增速",
        "业绩", "业绩预告", "业绩快报", "财报", "年报", "半年报", "中报", "季报", "一季报", "三季报",
        "公告", "研报", "快讯", "消息", "新闻", "报道", "媒体", "记者", "分析师", "专家", "人士",
        "上证指数", "上证综指", "深证成指", "创业板指", "科创50", "沪深300", "中证500", "中证1000",
        "北证50", "恒生指数", "恒生科技指数", "纳斯达克", "纳指", "道琼斯", "道指", "标普500",
        "对方", "其", "该", "该公司", "该产品", "该项目", "该业务", "上述", "相关", "部分", "多家",
        "多个", "主要", "核心", "重要", "新", "其他", "未知", "匿名", "某公司", "某企业", "某客户",
        "a公司", "b公司", "c公司", "d公司", "g公司", "h公司", "m公司", "n公司", "t公司", "x公司",
    }
)

_NOISE_SURFACE_RE = re.compile(
    r"^(?:[\d.,%+\-—/年月日至亿元万千百十个家台套辆吨克股点倍]+|[A-Za-z]公司|某.+|该.+|其.+|上述.+)$"
)

# Compound financial/accounting/trading metric phrases (e.g. "Q3净利润", "归属于上市公司股东的净利润", "目标价", "公司股份")
_GENERIC_METRIC_PHRASE_RE = re.compile(
    r"(?:"
    r"(?:净利润|营业总收入|营业收入|总营收|营收|毛利率|净利率|毛利|利润总额|营业利润|盈利|亏损|"
    r"目标价|目标股价|发行价|成交价|均价|售价|报价|股价|市盈率|市净率|总市值|流通市值|"
    r"成交额|成交量|换手率|现金流|每股收益|分红|股息|派息|增长率|增速|同比|环比|涨跌幅|"
    r"净流入|净流出|融资余额|公司股份|公司股权|股份|股权|持股比例|减持比例|增持比例|"
    r"回购金额|总投资|投资额|资本开支|资本支出|出货量|销量|产量|装机量|渗透率|市占率|市场份额|"
    r"价格|估值|评级|业绩|财报|年报|中报|季报|公告|研报|指数|板块|概念股)$"
    r"|^(?:Q[1-4]|FY\d+|20\d{2}年|前三季度|上半年|一季度|二季度|三季度|四季度|单季度|归属于|扣除非经常性)"
    r")",
    re.IGNORECASE,
)

_CATEGORY_WEIGHTS: dict[str, float] = {
    "technology": 2.2,
    "order": 2.2,
    "capacity": 2.0,
    "policy": 2.0,
    "price": 1.8,
    "corporate": 1.6,
    "financial": 1.4,
    "risk": 1.5,
    "other": 0.6,
    "market": 0.25,
}

# Semantic context buckets for homonym disambiguation (Mechanism 2)
_CONTEXT_DOMAINS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("科技/AI/电子", ("芯片", "算力", "ai", "人工智能", "模型", "gpu", "光模块", "服务器", "手机", "消费电子", "晶圆", "半导体", "软件", "云", "自动驾驶", "机器人", "科技", "研发", "发布")),
    ("商品/能源/农业", ("期货", "现货", "原油", "天然气", "黄金", "白银", "铜", "铝", "锂", "价格", "涨价", "跌价", "产量", "库存", "种植", "水果", "农产品", "吨", "桶", "大宗")),
    ("宏观/政策/金融", ("央行", "美联储", "利率", "降息", "降准", "关税", "政策", "财政", "汇率", "债券", "国债", "监管", "通胀", "cpi", "gdp")),
    ("制造/新能源/汽车", ("电池", "储能", "光伏", "风电", "电动车", "新能源车", "整车", "产能", "扩产", "装机", "交付", "订单", "中标", "工厂")),
    ("医药/消费/服务", ("药品", "临床", "fda", "医疗", "医院", "白酒", "食品", "饮料", "零售", "电商", "旅游", "消费", "门店")),
)

# Known bilingual / canonical alias groups for Mechanism 3 merging
_KNOWN_EQUIVALENTS: tuple[tuple[str, ...], ...] = (
    ("英伟达", "nvidia", "nvda"),
    ("美光科技", "美光", "micron"),
    ("台积电", "tsmc"),
    ("微软", "microsoft"),
    ("谷歌", "google", "alphabet"),
    ("苹果", "apple"),
    ("特斯拉", "tesla"),
    ("博通", "broadcom"),
    ("超威半导体", "amd"),
    ("阿斯麦", "asml"),
    ("脸书", "meta"),
    ("国际油价", "布伦特原油", "wti原油"),
)

_CORP_SUFFIX_RE = re.compile(r"(?:股份有限公司|有限责任公司|有限公司|集团公司|集团|科技股份|股份|公司|inc\.?|corp\.?|ltd\.?)$", re.IGNORECASE)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _clean_surface(raw: str) -> str:
    s = re.sub(r"^[\s\"'“”‘’《》【】()（）\[\]、，。；：:]+|[\s\"'“”‘’《》【】()（）\[\]、，。；：:]+$", "", str(raw or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _norm_key(surface: str) -> str:
    s = _clean_surface(surface).lower()
    s = re.sub(r"[\s\-_·•.()（）]+", "", s)
    return s


def _strip_corp_suffix(norm: str) -> str:
    stripped = _CORP_SUFFIX_RE.sub("", norm).strip()
    return stripped if len(stripped) >= 2 else norm


def _is_filtered_entity(surface: str) -> bool:
    cleaned = _clean_surface(surface)
    if len(cleaned) < 2 or len(cleaned) > 40:
        return True
    low = cleaned.lower()
    if low in _STOPWORDS or _norm_key(cleaned) in _STOPWORDS:
        return True
    if _NOISE_SURFACE_RE.match(cleaned):
        return True
    if _GENERIC_METRIC_PHRASE_RE.search(cleaned):
        return True
    # Pure ASCII single/two-letter abbreviations except known tech/macro tickers
    if re.fullmatch(r"[a-z]{1,2}", low) and low not in {"ai"}:
        return True
    return False


def _detect_context_domain(category: str, claim: str, peers: list[str]) -> str:
    text = f"{claim or ''} {' '.join(peers)}".lower()
    best_label = "综合产业"
    best_hits = 0
    for label, keywords in _CONTEXT_DOMAINS:
        hits = sum(1 for kw in keywords if kw in text)
        if hits > best_hits:
            best_hits = hits
            best_label = label
    if best_hits == 0:
        if category == "policy":
            return "宏观/政策/金融"
        if category == "price":
            return "商品/能源/农业"
        if category == "technology":
            return "科技/AI/电子"
        if category in {"order", "capacity"}:
            return "制造/新能源/汽车"
    return best_label


def _char_bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"[\s\W_]+", "", (text or "").lower())
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _load_existing_object_keys(conn: sqlite3.Connection) -> set[str]:
    keys: set[str] = set()
    if not _table_exists(conn, "standard_object_v2"):
        return keys
    for row in conn.execute("SELECT name, aliases_json FROM standard_object_v2").fetchall():
        name = str(row["name"] or "").strip()
        if name:
            nk = _norm_key(name)
            keys.add(nk)
            keys.add(_strip_corp_suffix(nk))
        try:
            aliases = json.loads(row["aliases_json"] or "[]")
            if isinstance(aliases, list):
                for a in aliases:
                    if isinstance(a, str) and a.strip():
                        ak = _norm_key(a)
                        keys.add(ak)
                        keys.add(_strip_corp_suffix(ak))
        except (ValueError, TypeError):
            pass
    return keys


def _cluster_homonyms(occurrences: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Mechanism 2: Split occurrences of the same surface form into disjoint semantic context clusters."""
    if len(occurrences) <= 1:
        label = occurrences[0]["context_domain"] if occurrences else "综合产业"
        return [(label, occurrences)]

    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for occ in occurrences:
        by_domain[occ["context_domain"]].append(occ)

    if len(by_domain) == 1:
        only_label, only_items = next(iter(by_domain.items()))
        return [(only_label, only_items)]

    # Keep only genuinely distinct domains; merge generic "综合产业" into the dominant domain if context overlaps
    specific_domains = [d for d in by_domain if d != "综合产业"]
    if not specific_domains:
        return [("综合产业", occurrences)]

    if "综合产业" in by_domain:
        dominant = max(specific_domains, key=lambda d: len(by_domain[d]))
        by_domain[dominant].extend(by_domain.pop("综合产业"))

    # Check bigram similarity across remaining domain buckets; merge if claims strongly overlap (>= 0.15)
    clusters: list[tuple[str, list[dict[str, Any]], set[str]]] = []
    for label, items in sorted(by_domain.items(), key=lambda kv: -len(kv[1])):
        grams: set[str] = set()
        for it in items:
            grams.update(_char_bigrams(it["claim"]))
        merged = False
        for idx, (c_label, c_items, c_grams) in enumerate(clusters):
            if _jaccard(grams, c_grams) >= 0.15:
                c_items.extend(items)
                c_grams.update(grams)
                clusters[idx] = (c_label, c_items, c_grams)
                merged = True
                break
        if not merged:
            clusters.append((label, list(items), grams))

    return [(label, items) for label, items, _ in clusters]


def _are_similar_expressions(a: str, b: str) -> bool:
    na, nb = _norm_key(a), _norm_key(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    sa, sb = _strip_corp_suffix(na), _strip_corp_suffix(nb)
    if sa == sb and len(sa) >= 2:
        return True
    for grp in _KNOWN_EQUIVALENTS:
        norm_grp = {_norm_key(x) for x in grp}
        if (na in norm_grp or sa in norm_grp) and (nb in norm_grp or sb in norm_grp):
            return True
    # Substring containment for close length variants (e.g. "美光" vs "美光科技")
    shorter, longer = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    if len(shorter) >= 2 and shorter in longer and (len(shorter) / max(len(longer), 1)) >= 0.5 and len(longer) - len(shorter) <= 4:
        return True
    return _jaccard(_char_bigrams(sa), _char_bigrams(sb)) >= 0.72


def _infer_suggested_kind(canonical_name: str, context_label: str, categories: Counter[str]) -> str:
    low = canonical_name.lower()
    if any(k in low for k in ("油价", "原油", "黄金", "铜价", "锂", "天然气", "稀土", "玉米", "大豆", "铁矿石", "煤炭")):
        return "commodity"
    if context_label == "商品/能源/农业" and categories.get("price", 0) > 0:
        return "commodity"
    if any(k in low for k in ("利率", "汇率", "cpi", "ppi", "pmi", "gdp", "关税", "收益率")):
        return "economic_variable"
    if any(k in low for k in ("模型", "芯片", "gpu", "hbm", "光模块", "cpo", "电池", "算法", "系统", "架构", "技术", "协议")):
        return "product_technology"
    if any(k in low for k in ("行业", "产业", "赛道", "集群")):
        return "industry_segment"
    return "organization"


def extract_unmapped_entity_clues(
    conn: sqlite3.Connection,
    *,
    min_news_count: int = 2,
    exclude_market_only: bool = True,
    limit: int = 30,
) -> dict[str, Any]:
    """Read-only scan of news_event_profile_v2 returning structured unmapped entity clues (0 LLM)."""
    if not _table_exists(conn, "news_event_profile_v2"):
        return {
            "items": [],
            "total": 0,
            "scanned_profiles": 0,
            "min_news_count": int(min_news_count),
            "exclude_market_only": bool(exclude_market_only),
            "llm_calls": 0,
            "writes_performed": False,
        }

    existing_keys = _load_existing_object_keys(conn)
    rows = conn.execute(
        "SELECT news_id, profile_json FROM news_event_profile_v2 WHERE status='succeeded' AND profile_json IS NOT NULL"
    ).fetchall()

    # Collect occurrences grouped by normalized surface form
    surface_occurrences: dict[str, list[dict[str, Any]]] = defaultdict(list)
    surface_display_counts: dict[str, Counter[str]] = defaultdict(Counter)

    for row in rows:
        nid = str(row["news_id"] or "")
        try:
            profile = json.loads(str(row["profile_json"]))
        except (ValueError, TypeError):
            continue
        events = profile.get("events") if isinstance(profile, dict) else None
        if not isinstance(events, list):
            continue
        for ev in events:
            if not isinstance(ev, dict):
                continue
            category = str(ev.get("category") or "other").strip().lower()
            claim = str(ev.get("claim") or "").strip()
            actors = [str(x) for x in (ev.get("actors") or []) if isinstance(x, str)]
            objs = [str(x) for x in (ev.get("objects") or []) if isinstance(x, str)]
            all_mentions = actors + objs
            seen_in_event: set[str] = set()
            for raw_ent in all_mentions:
                cleaned = _clean_surface(raw_ent)
                if _is_filtered_entity(cleaned):
                    continue
                nk = _norm_key(cleaned)
                if not nk or nk in seen_in_event:
                    continue
                seen_in_event.add(nk)
                # Mechanism 3a: exclude already-mapped standard_object_v2
                if nk in existing_keys or _strip_corp_suffix(nk) in existing_keys:
                    continue
                peers = [m for m in all_mentions if m != raw_ent][:5]
                ctx_dom = _detect_context_domain(category, claim, peers)
                surface_display_counts[nk][cleaned] += 1
                surface_occurrences[nk].append(
                    {
                        "news_id": nid,
                        "surface": cleaned,
                        "category": category,
                        "claim": claim,
                        "context_domain": ctx_dom,
                    }
                )

    # Mechanism 2: Homonym context clustering per surface form
    raw_clusters: list[dict[str, Any]] = []
    for nk, occs in surface_occurrences.items():
        primary_surface = surface_display_counts[nk].most_common(1)[0][0]
        for ctx_label, ctx_occs in _cluster_homonyms(occs):
            raw_clusters.append(
                {
                    "primary_surface": primary_surface,
                    "context_label": ctx_label,
                    "occurrences": ctx_occs,
                    "surface_counter": Counter(o["surface"] for o in ctx_occs),
                }
            )

    # Mechanism 3b: Merge similar expressions within the same context_label using indexed candidate lookup (fast O(N))
    raw_clusters.sort(key=lambda c: (-len({o["news_id"] for o in c["occurrences"]}), c["primary_surface"]))
    merged_clusters: list[dict[str, Any]] = []
    # Inverted index: (context_label, key_token) -> list of merged_cluster indices
    merge_index: dict[tuple[str, str], list[int]] = defaultdict(list)

    def _merge_keys(surface: str) -> set[str]:
        nk = _norm_key(surface)
        sk = _strip_corp_suffix(nk)
        keys = {nk, sk}
        for grp in _KNOWN_EQUIVALENTS:
            norm_grp = {_norm_key(x) for x in grp}
            if nk in norm_grp or sk in norm_grp:
                keys.add(f"eq:{grp[0]}")
                break
        if len(sk) >= 2:
            keys.add(f"p2:{sk[:2]}")
            keys.add(f"s2:{sk[-2:]}")
        return keys

    for cand in raw_clusters:
        ctx = cand["context_label"]
        ckeys = _merge_keys(cand["primary_surface"])
        candidate_indices: set[int] = set()
        for k in ckeys:
            for idx in merge_index.get((ctx, k), ()):
                candidate_indices.add(idx)

        attached = False
        for idx in sorted(candidate_indices):
            target = merged_clusters[idx]
            if _are_similar_expressions(target["primary_surface"], cand["primary_surface"]):
                target["occurrences"].extend(cand["occurrences"])
                target["surface_counter"].update(cand["surface_counter"])
                target["primary_surface"] = target["surface_counter"].most_common(1)[0][0]
                for k in ckeys:
                    merge_index[(ctx, k)].append(idx)
                attached = True
                break
        if not attached:
            new_idx = len(merged_clusters)
            merged_clusters.append(cand)
            for k in ckeys:
                merge_index[(ctx, k)].append(new_idx)

    # Build final ranked clues with Mechanism 1 weighting & Mechanism 4 wizard_seed
    clues: list[dict[str, Any]] = []
    for cl in merged_clusters:
        occs = cl["occurrences"]
        distinct_news = {o["news_id"] for o in occs}
        if len(distinct_news) < int(min_news_count):
            continue

        cat_counts: Counter[str] = Counter(o["category"] for o in occs)
        non_market_count = sum(1 for o in occs if o["category"] != "market")
        market_count = sum(1 for o in occs if o["category"] == "market")
        if exclude_market_only and non_market_count == 0:
            continue

        # Score: sum of max category weight per distinct news article (prevents one spammy article dominating)
        per_news_weight: dict[str, float] = {}
        for o in occs:
            w = _CATEGORY_WEIGHTS.get(o["category"], 0.6)
            nid = o["news_id"]
            if w > per_news_weight.get(nid, 0.0):
                per_news_weight[nid] = w
        weighted_score = round(sum(per_news_weight.values()), 3)

        canonical = cl["primary_surface"]
        aliases = [
            surf
            for surf, _ in cl["surface_counter"].most_common()
            if surf != canonical
        ][:8]

        # Representative sample claims (up to 3 distinct news, preferring non-market)
        sorted_occs = sorted(
            occs,
            key=lambda o: (0 if o["category"] != "market" else 1, -_CATEGORY_WEIGHTS.get(o["category"], 0.6), o["news_id"]),
        )
        samples: list[dict[str, str]] = []
        seen_sample_news: set[str] = set()
        for o in sorted_occs:
            if o["news_id"] in seen_sample_news or not o["claim"]:
                continue
            seen_sample_news.add(o["news_id"])
            samples.append(
                {
                    "news_id": o["news_id"],
                    "category": o["category"],
                    "claim": o["claim"][:240],
                }
            )
            if len(samples) >= 3:
                break

        suggested_kind = _infer_suggested_kind(canonical, cl["context_label"], cat_counts)
        clue_id = "clue_" + hashlib.sha256(f"{canonical}|{cl['context_label']}".encode("utf-8")).hexdigest()[:16]

        clues.append(
            {
                "clue_id": clue_id,
                "canonical_name": canonical,
                "context_label": cl["context_label"],
                "suggested_kind": suggested_kind,
                "candidate_aliases": aliases,
                "distinct_news_count": len(distinct_news),
                "non_market_event_count": non_market_count,
                "market_event_count": market_count,
                "weighted_score": weighted_score,
                "top_categories": [c for c, _ in cat_counts.most_common(3)],
                "sample_claims": samples,
                "wizard_seed": {
                    "name": canonical,
                    "kind": suggested_kind,
                    "aliases": aliases,
                    "context_label": cl["context_label"],
                    "evidence_news_ids": [s["news_id"] for s in samples],
                    "sample_claims": [s["claim"] for s in samples],
                    "target_route": "/?view=domain&section=config",
                },
            }
        )

    clues.sort(key=lambda c: (-c["weighted_score"], -c["distinct_news_count"], c["canonical_name"]))
    total = len(clues)
    return {
        "items": clues[: int(limit)],
        "total": total,
        "scanned_profiles": len(rows),
        "min_news_count": int(min_news_count),
        "exclude_market_only": bool(exclude_market_only),
        "llm_calls": 0,
        "writes_performed": False,
    }
