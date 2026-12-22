"""Zero-LLM QDC imai_news pre-cleaning, four-bucket triage, and daily import (SOP 20 Package N1).

Guarantees:
1. Strictly 0 LLM calls (`llm_calls == 0`) — never triggers screening or light navigation.
2. Strictly read-only on `D:\\数据\\QDCData` (`imai_news/full` and `imai_infolayer/news_security_link_scored`).
3. Graceful degradation when `news_security_link_scored` parquet files are absent (falls back to title/body matching).
4. Four buckets preserve all valid cleaned articles without hard Top-20 truncation:
   - `direct`: hits user watchlist (`user_watchlist_item_v1`) or configured domain constituent stocks (`rel_tier in {'high','mid'}`).
   - `graph`: local standard-object dictionary/alias + lightweight TF-IDF hit on latest published `matching_network_snapshot_v2`.
   - `macro`: macro / policy / central bank / commodities / overseas tech giant catalyst whitelist.
   - `rest`: remaining cleaned valid financial articles.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import Any

import pyarrow.dataset as ds
import pyarrow.parquet as pq

from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain
from app.platform_data.market_store import _read_partition
from app.platform_data.news_import import (
    ingest_prepared_news,
    initialize_news_intake,
    select_news_from_partitions,
)
from app.platform_data.sync_engine import default_qdc_root

DEFAULT_TRIAGE_NEWS_SOURCES: tuple[str, ...] = ("cls", "em", "ths", "cctv")
BUCKET_ORDER: tuple[str, ...] = ("direct", "graph", "macro", "rest")

# Pre-cleaning patterns
_CEREMONIAL_RE = re.compile(
    r"(?:致贺电|致唁电|发去贺信|致贺信|致唁函|致慰问电|国事访问|正式友好访问|"
    r"举行欢迎仪式|向.+敬献花篮|会见.+总统|会见.+总理|会见.+国王|会见.+议长|"
    r"通电话.+祝贺|出席.+开幕式致辞|致电祝贺.+当选|应邀出席.+庆典)"
)
_ECONOMIC_OVERRIDE_RE = re.compile(
    r"(?:央行|降准|降息|财政|关税|制裁|出口管制|芯片|半导体|算力|人工智能|AI|"
    r"新能源|锂电|光伏|原油|黄金|利率|通胀|CPI|PPI|GDP|IPO|证监会|并购|重组|"
    r"财报|营收|净利润|订单|扩产|涨价|价格|供需|产能|美联储|贸易协定|经贸)"
)
_INTRADAY_TICKER_RE = re.compile(
    r"(?:异动拉升|直线拉升|快速拉升|震荡走高|震荡走低|触及涨停|封住涨停|封板|"
    r"炸板|翻红|翻绿|跌超\d|涨超\d|涨幅扩大|跌幅扩大|成交额突破|主力资金净|"
    r"板块领涨|板块领跌|个股掀涨停潮|盘中跳水|尾盘拉升|竞价涨停|高开低走|低开高走)"
)
_TICKER_FUNDAMENTAL_OVERRIDE_RE = re.compile(
    r"(?:财报|营收|净利润|业绩预告|订单|中标|签约|扩产|并购|重组|公告|央行|降准|降息|财政|关税|制裁|出口管制|美联储|发布会)"
)
_STOCK_CODE_RE = re.compile(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|688\d{3}|8[2378]\d{4}|43\d{4}|92\d{4})(?!\d)")

_MACRO_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("美联储", "美联储"),
    ("fomc", "美联储"),
    ("央行", "央行"),
    ("人民银行", "央行"),
    ("降准", "货币政策"),
    ("降息", "货币政策"),
    ("lpr", "货币政策"),
    ("mlf", "货币政策"),
    ("逆回购", "货币政策"),
    ("国常会", "宏观政策"),
    ("政治局会议", "宏观政策"),
    ("财政部", "财政政策"),
    ("发改委", "产业政策"),
    ("工信部", "产业政策"),
    ("证监会", "资本市场"),
    ("关税", "贸易关税"),
    ("出口管制", "贸易关税"),
    ("制裁", "地缘政策"),
    ("cpi", "宏观数据"),
    ("ppi", "宏观数据"),
    ("非农", "宏观数据"),
    ("pmi", "宏观数据"),
    ("gdp", "宏观数据"),
    ("美债收益率", "利率汇率"),
    ("人民币汇率", "利率汇率"),
    ("原油", "大宗商品"),
    ("布伦特", "大宗商品"),
    ("wti", "大宗商品"),
    ("opec", "大宗商品"),
    ("黄金", "大宗商品"),
    ("铜价", "大宗商品"),
    ("碳酸锂", "大宗商品"),
    ("稀土", "大宗商品"),
    ("英伟达", "海外科技"),
    ("nvidia", "海外科技"),
    ("openai", "海外科技"),
    ("anthropic", "海外科技"),
    ("meta", "海外科技"),
    ("微软", "海外科技"),
    ("microsoft", "海外科技"),
    ("谷歌", "海外科技"),
    ("google", "海外科技"),
    ("苹果", "海外科技"),
    ("apple", "海外科技"),
    ("特斯拉", "海外科技"),
    ("tesla", "海外科技"),
    ("台积电", "海外科技"),
    ("tsmc", "海外科技"),
    ("博通", "海外科技"),
    ("broadcom", "海外科技"),
    ("amd", "海外科技"),
    ("美光", "海外科技"),
    ("micron", "海外科技"),
    ("asml", "海外科技"),
    ("lumentum", "海外科技"),
)


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _normalize_code6(symbol: str | None) -> str | None:
    raw = str(symbol or "").strip().upper()
    if not raw:
        return None
    head = raw.split(".", 1)[0]
    if re.fullmatch(r"\d{6}", head):
        return head
    return None


def classify_noise_reason(
    *,
    title: str,
    body: str,
    source: str,
    is_repost: bool = False,
    has_security_link: bool = False,
) -> str | None:
    """Return noise filter reason string if article should be filtered out, else None."""
    if is_repost:
        return "repost"
    title_s = (title or "").strip()
    body_s = (body or "").strip()
    combined = f"{title_s} {body_s}".strip()
    if not combined:
        return "empty"

    if _CEREMONIAL_RE.search(combined) and not _ECONOMIC_OVERRIDE_RE.search(combined):
        return "ceremonial_protocol"

    text_len = len(body_s) if len(body_s) >= len(title_s) else len(title_s)
    if text_len < 120 and _INTRADAY_TICKER_RE.search(combined) and not _TICKER_FUNDAMENTAL_OVERRIDE_RE.search(combined):
        return "short_intraday_ticker"

    if str(source or "").strip().lower() == "sina" and text_len < 60 and not has_security_link:
        return "short_sina_fragment"

    return None


def _load_tracked_stocks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Load union of user watchlist stocks and configured domain constituent stocks."""
    tracked: dict[str, dict[str, Any]] = {}

    if _table_exists(conn, "user_watchlist_item_v1"):
        for row in conn.execute(
            "SELECT stock_code, stock_name FROM user_watchlist_item_v1"
        ).fetchall():
            code = _normalize_code6(row["stock_code"])
            if not code:
                continue
            entry = tracked.setdefault(
                code,
                {"stock_code": code, "stock_name": "", "in_watchlist": False, "domain_ids": []},
            )
            entry["in_watchlist"] = True
            if row["stock_name"] and not entry["stock_name"]:
                entry["stock_name"] = str(row["stock_name"]).strip()

    try:
        domains = list_domains()
    except Exception:
        domains = []

    for dom in domains:
        domain_id = str(dom.get("domain_id") or "").strip()
        if not domain_id:
            continue
        try:
            chain = load_domain_chain(domain_id)
            nodes = flatten_chain_nodes(chain)
        except Exception:
            continue
        for node in nodes:
            raw_stocks: list[str] = []
            for s in (node.get("stocks") or []):
                if isinstance(s, str):
                    raw_stocks.append(s)
            weights = node.get("stock_weights")
            if isinstance(weights, dict):
                raw_stocks.extend(str(k) for k in weights.keys())
            for s in raw_stocks:
                code = _normalize_code6(s)
                if not code:
                    continue
                entry = tracked.setdefault(
                    code,
                    {"stock_code": code, "stock_name": "", "in_watchlist": False, "domain_ids": []},
                )
                if domain_id not in entry["domain_ids"]:
                    entry["domain_ids"].append(domain_id)

    # Enrich missing stock names from QDC instrument_identity (strictly read-only), falling back to legacy stock_basic_v2
    missing_names = [c for c, info in tracked.items() if not info["stock_name"]]
    if missing_names:
        try:
            from app.platform_data.query_facade import resolve_instrument

            for code in list(missing_names):
                try:
                    inst = resolve_instrument(code)
                    if inst and inst.get("name"):
                        tracked[code]["stock_name"] = str(inst["name"]).strip()
                except Exception:
                    continue
        except Exception:
            pass
    missing_names = [c for c, info in tracked.items() if not info["stock_name"]]
    if missing_names and _table_exists(conn, "stock_basic_v2"):
        placeholders = ",".join("?" for _ in missing_names)
        for row in conn.execute(
            f"SELECT stock_code, stock_name FROM stock_basic_v2 WHERE stock_code IN ({placeholders})",
            missing_names,
        ).fetchall():
            code = _normalize_code6(row["stock_code"])
            if code and code in tracked and row["stock_name"]:
                tracked[code]["stock_name"] = str(row["stock_name"]).strip()

    return tracked


def _load_security_links_for_news(
    source_root: Path | None,
    external_ids: set[str],
    *,
    dates: set[str] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    """Read-only lookup in QDC imai_infolayer/news_security_link_scored.

    Returns (links_by_external_id, degraded). Never raises on missing directory/files.
    """
    if source_root is None or not external_ids:
        return {}, True
    try:
        root = Path(source_root).resolve()
        link_dir = root / "imai_infolayer" / "news_security_link_scored"
        if not link_dir.exists():
            return {}, True
        files = sorted((link_dir / "full").glob("*.parquet")) if (link_dir / "full").exists() else []
        if not files:
            files = sorted(link_dir.glob("*.parquet"))
        if not files:
            return {}, True

        # Narrow files by YYYY-MM prefix if dates are provided and filenames match YYYY-MM.parquet
        if dates:
            months = {d[:7] for d in dates if len(d) >= 7}
            narrowed = [f for f in files if any(f.stem.startswith(m) for m in months)]
            if narrowed:
                files = narrowed

        id_list = sorted(external_ids)
        links: dict[str, list[dict[str, Any]]] = {}
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                continue
            schema_names = pq.read_schema(path).names
            want_cols = [c for c in ("news_id", "symbol", "matched_name", "rel_tier", "relevance") if c in schema_names]
            if "news_id" not in want_cols or "symbol" not in want_cols:
                continue
            expr = ds.field("news_id").isin(id_list)
            if "rel_tier" in want_cols:
                expr = expr & ds.field("rel_tier").isin(["high", "mid"])
            rows, _ = _read_partition(path, want_cols, expr)
            for row in rows:
                nid = str(row.get("news_id") or "").strip()
                code = _normalize_code6(row.get("symbol"))
                if not nid or not code:
                    continue
                links.setdefault(nid, []).append(
                    {
                        "stock_code": code,
                        "stock_name": str(row.get("matched_name") or "").strip(),
                        "rel_tier": str(row.get("rel_tier") or "mid").strip().lower(),
                        "relevance": int(row.get("relevance") or 0),
                    }
                )
        return links, False
    except Exception:
        return {}, True


def _char_ngrams(text: str) -> Counter[str]:
    cleaned = re.sub(r"[\s\W_]+", "", (text or "").lower())
    if not cleaned:
        return Counter()
    grams: Counter[str] = Counter()
    n = len(cleaned)
    for size in (2, 3):
        if n >= size:
            for i in range(n - size + 1):
                grams[cleaned[i : i + size]] += 1
    if not grams and cleaned:
        grams[cleaned] = 1
    return grams


class _GraphObjectIndex:
    """In-memory local dictionary + lightweight char-ngram TF-IDF index over published standard objects."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.objects: dict[str, dict[str, Any]] = {}
        self.idf: dict[str, float] = {}
        self.obj_vecs: dict[str, tuple[dict[str, float], float]] = {}
        self.ngram_postings: dict[str, list[str]] = {}
        self._build(conn)

    def _build(self, conn: sqlite3.Connection) -> None:
        if not _table_exists(conn, "standard_object_v2"):
            return

        # Restrict to latest published matching network if present, else all standard_object_v2
        published_ids: set[str] | None = None
        if _table_exists(conn, "matching_network_snapshot_v2"):
            snap = conn.execute(
                "SELECT payload_json FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1"
            ).fetchone()
            if snap and snap["payload_json"]:
                try:
                    payload = json.loads(snap["payload_json"])
                    nodes = (payload.get("graph") or {}).get("profiles") or []
                    ids = {str(n["id"]) for n in nodes if isinstance(n, dict) and n.get("id")}
                    if ids:
                        published_ids = ids
                except (ValueError, TypeError):
                    pass

        domain_map: dict[str, list[str]] = {}
        if _table_exists(conn, "domain_node_binding_v2"):
            for r in conn.execute(
                "SELECT DISTINCT object_id, domain_id FROM domain_node_binding_v2 WHERE ended_at IS NULL"
            ).fetchall():
                oid = str(r["object_id"] or "")
                did = str(r["domain_id"] or "")
                if oid and did:
                    domain_map.setdefault(oid, []).append(did)

        rows = conn.execute(
            "SELECT object_id, kind, name, definition, aliases_json FROM standard_object_v2"
        ).fetchall()

        doc_freq: Counter[str] = Counter()
        raw_grams: dict[str, Counter[str]] = {}

        for r in rows:
            oid = str(r["object_id"])
            if published_ids is not None and oid not in published_ids:
                continue
            name = str(r["name"] or "").strip()
            if not name:
                continue
            aliases: list[str] = []
            try:
                parsed_aliases = json.loads(r["aliases_json"] or "[]")
                if isinstance(parsed_aliases, list):
                    aliases = [str(a).strip() for a in parsed_aliases if isinstance(a, str) and len(str(a).strip()) >= 2]
            except (ValueError, TypeError):
                pass

            terms = [name] + [a for a in aliases if a != name]
            terms_lower = [t.lower() for t in terms if len(t) >= 2]
            self.objects[oid] = {
                "object_id": oid,
                "name": name,
                "kind": str(r["kind"] or ""),
                "terms_lower": terms_lower,
                "domain_ids": sorted(set(domain_map.get(oid, []))),
            }
            doc_text = f"{name} {' '.join(aliases)} {str(r['definition'] or '')[:120]}"
            grams = _char_ngrams(doc_text)
            raw_grams[oid] = grams
            for g in grams:
                doc_freq[g] += 1

        total_docs = max(len(self.objects), 1)
        for g, df in doc_freq.items():
            self.idf[g] = math.log((total_docs + 1.0) / (df + 1.0)) + 1.0

        for oid, grams in raw_grams.items():
            vec: dict[str, float] = {}
            norm_sq = 0.0
            for g, cnt in grams.items():
                w = (1.0 + math.log(cnt)) * self.idf[g]
                vec[g] = w
                norm_sq += w * w
            norm = math.sqrt(norm_sq) or 1.0
            self.obj_vecs[oid] = (vec, norm)
            # Index top 20 highest-weight ngrams per object for fast candidate pruning
            top_grams = sorted(vec.items(), key=lambda kv: kv[1], reverse=True)[:20]
            for g, _ in top_grams:
                self.ngram_postings.setdefault(g, []).append(oid)

    def predict(self, title: str, body: str, *, top_k: int = 3) -> list[dict[str, Any]]:
        if not self.objects:
            return []
        title_l = (title or "").lower()
        body_l = (body or "")[:1200].lower()
        text_l = f"{title_l} {body_l}"

        scores: dict[str, tuple[float, str]] = {}

        # 1. Exact name / alias hit (fast and high precision)
        for oid, meta in self.objects.items():
            best_exact = 0.0
            for term in meta["terms_lower"]:
                if term in title_l:
                    best_exact = max(best_exact, 1.0)
                    break
                if term in body_l:
                    best_exact = max(best_exact, 0.78)
            if best_exact > 0.0:
                scores[oid] = (best_exact, "dictionary")

        # 2. Lightweight TF-IDF fallback / boost via inverted ngram postings
        q_grams = _char_ngrams(f"{title_l} {body_l[:400]}")
        if q_grams:
            cand_hits: Counter[str] = Counter()
            q_vec: dict[str, float] = {}
            q_norm_sq = 0.0
            for g, cnt in q_grams.items():
                idf = self.idf.get(g)
                if idf is None:
                    continue
                w = (1.0 + math.log(cnt)) * idf
                q_vec[g] = w
                q_norm_sq += w * w
                for oid in self.ngram_postings.get(g, ()):
                    cand_hits[oid] += 1
            q_norm = math.sqrt(q_norm_sq) or 1.0
            for oid, overlap in cand_hits.most_common(12):
                if overlap < 2 and oid not in scores:
                    continue
                o_vec, o_norm = self.obj_vecs[oid]
                dot = sum(w * o_vec[g] for g, w in q_vec.items() if g in o_vec)
                cos = dot / (q_norm * o_norm)
                if cos >= 0.16:
                    prev_score, prev_type = scores.get(oid, (0.0, "tfidf"))
                    if cos > prev_score:
                        scores[oid] = (round(cos, 4), "tfidf")
                    elif prev_type == "dictionary":
                        scores[oid] = (round(min(1.0, prev_score + cos * 0.15), 4), "dictionary")

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1][0], kv[0]))[:top_k]
        return [
            {
                "object_id": oid,
                "name": self.objects[oid]["name"],
                "kind": self.objects[oid]["kind"],
                "score": round(float(sc), 4),
                "match_type": mtype,
                "domain_ids": self.objects[oid]["domain_ids"],
            }
            for oid, (sc, mtype) in ranked
        ]


def _match_macro_tags(title: str, body: str) -> list[str]:
    text = f"{title or ''} {(body or '')[:800]}".lower()
    tags: list[str] = []
    for kw, label in _MACRO_KEYWORDS:
        if kw in text and label not in tags:
            tags.append(label)
    return tags[:4]


def _match_direct_stocks_for_item(
    *,
    external_id: str | None,
    title: str,
    body: str,
    tracked_stocks: dict[str, dict[str, Any]],
    security_links: dict[str, list[dict[str, Any]]],
    degraded_links: bool,
) -> list[dict[str, Any]]:
    if not tracked_stocks:
        return []
    hits: dict[str, dict[str, Any]] = {}

    if external_id and external_id in security_links:
        for link in security_links[external_id]:
            code = link["stock_code"]
            if code not in tracked_stocks:
                continue
            tracked = tracked_stocks[code]
            source_kind = (
                "both"
                if tracked["in_watchlist"] and tracked["domain_ids"]
                else ("watchlist" if tracked["in_watchlist"] else "domain")
            )
            hits[code] = {
                "stock_code": code,
                "stock_name": link["stock_name"] or tracked["stock_name"] or code,
                "rel_tier": link["rel_tier"],
                "source": source_kind,
                "domain_ids": list(tracked["domain_ids"]),
            }

    # Safe fallback when parquet is absent (or non-QDC article without external_id)
    if degraded_links or not external_id or external_id not in security_links:
        combined = f"{title or ''} {(body or '')[:1200]}"
        for code in _STOCK_CODE_RE.findall(combined):
            if code in tracked_stocks and code not in hits:
                tracked = tracked_stocks[code]
                source_kind = (
                    "both"
                    if tracked["in_watchlist"] and tracked["domain_ids"]
                    else ("watchlist" if tracked["in_watchlist"] else "domain")
                )
                hits[code] = {
                    "stock_code": code,
                    "stock_name": tracked["stock_name"] or code,
                    "rel_tier": "mid",
                    "source": source_kind,
                    "domain_ids": list(tracked["domain_ids"]),
                }
        for code, tracked in tracked_stocks.items():
            if code in hits:
                continue
            sname = tracked["stock_name"]
            if sname and len(sname) >= 2 and sname in combined:
                source_kind = (
                    "both"
                    if tracked["in_watchlist"] and tracked["domain_ids"]
                    else ("watchlist" if tracked["in_watchlist"] else "domain")
                )
                hits[code] = {
                    "stock_code": code,
                    "stock_name": sname,
                    "rel_tier": "mid",
                    "source": source_kind,
                    "domain_ids": list(tracked["domain_ids"]),
                }

    return sorted(hits.values(), key=lambda x: (0 if x["rel_tier"] == "high" else 1, x["stock_code"]))


def triage_inbox_records(
    conn: sqlite3.Connection,
    rows: list[dict[str, Any]],
    *,
    source_root: Path | None = None,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Fast read-only 0-LLM four-bucket triage for already-ingested news rows."""
    if not rows:
        return {}, False

    tracked_stocks = _load_tracked_stocks(conn)
    graph_index = _GraphObjectIndex(conn)

    ext_by_news_id: dict[str, str] = {}
    origin_counts: Counter[str] = Counter()
    dates: set[str] = set()
    for r in rows:
        nid = str(r.get("news_id") or "")
        raw_meta: dict[str, Any] = {}
        if r.get("raw_json"):
            try:
                parsed = json.loads(str(r["raw_json"]))
                if isinstance(parsed, dict):
                    raw_meta = parsed
            except (ValueError, TypeError):
                pass
        ext_id = str(raw_meta.get("news_id") or "").strip()
        if ext_id:
            ext_by_news_id[nid] = ext_id
        origin_id = str(raw_meta.get("origin_news_id") or "").strip()
        if origin_id and raw_meta.get("is_repost"):
            origin_counts[origin_id] += 1
        avail = str(r.get("available_date") or r.get("event_date") or "").strip()[:10]
        if len(avail) == 10:
            dates.add(avail)

    resolved_root = source_root if source_root is not None else default_qdc_root()
    sec_links, degraded_links = _load_security_links_for_news(
        resolved_root,
        set(ext_by_news_id.values()),
        dates=dates,
    )

    result: dict[str, dict[str, Any]] = {}
    for r in rows:
        nid = str(r.get("news_id") or "")
        title = str(r.get("title") or "")
        body = str(r.get("content") or r.get("summary") or "")
        ext_id = ext_by_news_id.get(nid)

        direct_stocks = _match_direct_stocks_for_item(
            external_id=ext_id,
            title=title,
            body=body,
            tracked_stocks=tracked_stocks,
            security_links=sec_links,
            degraded_links=degraded_links,
        )
        predicted_objects = graph_index.predict(title, body, top_k=3)
        macro_tags = _match_macro_tags(title, body)

        if direct_stocks:
            bucket = "direct"
        elif predicted_objects:
            bucket = "graph"
        elif macro_tags:
            bucket = "macro"
        else:
            bucket = "rest"

        result[nid] = {
            "bucket": bucket,
            "repost_count": int(origin_counts.get(ext_id or "", 0)),
            "direct_linked_stocks": direct_stocks,
            "predicted_objects": predicted_objects,
            "macro_tags": macro_tags,
        }

    return result, degraded_links


def select_and_triage_qdc_news(
    conn: sqlite3.Connection,
    source_root: Path | str,
    *,
    target_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    sources: list[str] | tuple[str, ...] | None = None,
    limit: int = 300,
    exclude_reposts: bool = True,
    apply_noise_filter: bool = True,
) -> dict[str, Any]:
    """Read-only QDC imai_news selection + pre-cleaning + four-bucket priority ordering (0 LLM)."""
    eff_start = target_date or start_date
    eff_end = target_date or end_date
    eff_sources = list(sources) if sources is not None else list(DEFAULT_TRIAGE_NEWS_SOURCES)

    # Read all candidate records for the date window without repost filtering first if we want repost counts
    raw_prepared = select_news_from_partitions(
        source_root,
        sources=eff_sources,
        exclude_reposts=False,
        start_date=eff_start,
        end_date=eff_end,
        limit=None,
    )
    all_records: list[dict[str, Any]] = raw_prepared.get("records") or []
    raw_manifest: dict[str, Any] = dict(raw_prepared.get("manifest") or {})

    # Count reposts per origin_news_id
    repost_counts: Counter[str] = Counter()
    for rec in all_records:
        if rec.get("is_repost"):
            origin = str(rec.get("origin_news_id") or "").strip()
            if origin:
                repost_counts[origin] += 1

    ext_ids = {str(rec.get("news_id") or "").strip() for rec in all_records if rec.get("news_id")}
    dates = {
        str(rec.get("available_date") or str(rec.get("publish_time") or "")[:10])[:10]
        for rec in all_records
    }
    dates = {d for d in dates if len(d) == 10}
    sec_links, degraded_links = _load_security_links_for_news(Path(source_root), ext_ids, dates=dates)
    tracked_stocks = _load_tracked_stocks(conn)
    graph_index = _GraphObjectIndex(conn)

    noise_breakdown: Counter[str] = Counter()
    skipped_reposts = 0
    cleaned_entries: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
    bucket_counts: dict[str, int] = {b: 0 for b in BUCKET_ORDER}
    bucket_priority = {b: idx for idx, b in enumerate(BUCKET_ORDER)}

    for rec in all_records:
        ext_id = str(rec.get("news_id") or "").strip()
        is_repost = bool(rec.get("is_repost"))
        if exclude_reposts and is_repost:
            skipped_reposts += 1
            noise_breakdown["repost"] += 1
            continue

        title = str(rec.get("title") or "")
        body = str(rec.get("body") or "")
        src = str(rec.get("source") or "")
        has_link = bool(sec_links.get(ext_id))

        if apply_noise_filter:
            reason = classify_noise_reason(
                title=title,
                body=body,
                source=src,
                is_repost=False,
                has_security_link=has_link,
            )
            if reason is not None:
                noise_breakdown[reason] += 1
                continue

        direct_stocks = _match_direct_stocks_for_item(
            external_id=ext_id,
            title=title,
            body=body,
            tracked_stocks=tracked_stocks,
            security_links=sec_links,
            degraded_links=degraded_links,
        )
        predicted_objects = graph_index.predict(title, body, top_k=3)
        macro_tags = _match_macro_tags(title, body)

        if direct_stocks:
            bucket = "direct"
        elif predicted_objects:
            bucket = "graph"
        elif macro_tags:
            bucket = "macro"
        else:
            bucket = "rest"

        bucket_counts[bucket] += 1
        triage_info = {
            "bucket": bucket,
            "repost_count": int(repost_counts.get(ext_id, 0)),
            "direct_linked_stocks": direct_stocks,
            "predicted_objects": predicted_objects,
            "macro_tags": macro_tags,
        }
        cleaned_entries.append((bucket_priority[bucket], rec, triage_info))

    # Priority order: direct -> graph -> macro -> rest, then newest publish_time / deterministic news_id
    cleaned_entries.sort(
        key=lambda item: (
            item[0],
            -item[2]["repost_count"],
            str(item[1].get("publish_time") or ""),
            str(item[1].get("news_id") or ""),
        )
    )
    if limit is not None and limit > 0:
        selected_entries = cleaned_entries[: int(limit)]
    else:
        selected_entries = cleaned_entries

    selected_records = [item[1] for item in selected_entries]
    selected_bucket_counts: dict[str, int] = {b: 0 for b in BUCKET_ORDER}
    for _, _, tinfo in selected_entries:
        selected_bucket_counts[tinfo["bucket"]] += 1

    filtered_noise_non_repost = sum(v for k, v in noise_breakdown.items() if k != "repost")
    manifest = {
        **raw_manifest,
        "exclude_reposts": bool(exclude_reposts),
        "skipped_reposts": skipped_reposts,
        "filtered_noise": filtered_noise_non_repost,
        "noise_breakdown": dict(noise_breakdown),
        "matched_ids": [str(r.get("news_id") or "") for r in selected_records],
        "missing_ids": [],
        "limit": limit,
        "bucket_counts": selected_bucket_counts,
        "cleaned_bucket_counts": bucket_counts,
        "degraded_security_links": degraded_links,
    }
    return {
        "records": selected_records,
        "manifest": manifest,
        "triage_stats": {
            "total_scanned": len(all_records),
            "skipped_reposts": skipped_reposts,
            "filtered_noise": filtered_noise_non_repost,
            "noise_breakdown": dict(noise_breakdown),
            "cleaned_count": len(cleaned_entries),
            "selected_count": len(selected_records),
            "bucket_counts": selected_bucket_counts,
            "cleaned_bucket_counts": bucket_counts,
            "degraded_security_links": degraded_links,
            "llm_calls": 0,
        },
    }


def import_qdc_news_day(
    conn: sqlite3.Connection,
    *,
    source_root: Path | str | None = None,
    target_date: str | None = None,
    sources: list[str] | tuple[str, ...] | None = None,
    limit: int = 300,
    apply_noise_filter: bool = True,
) -> dict[str, Any]:
    """Explicit 0-LLM daily QDC news intake with pre-cleaning and four-bucket prioritization."""
    if target_date is not None:
        cleaned_date = str(target_date).strip()
        if cleaned_date:
            date.fromisoformat(cleaned_date)
            target_date = cleaned_date
        else:
            target_date = None

    resolved_root = Path(source_root).resolve() if source_root is not None else default_qdc_root().resolve()
    eff_sources = list(sources) if sources else list(DEFAULT_TRIAGE_NEWS_SOURCES)

    # If target_date is omitted, default to latest available_date in imai_news/full or today
    if target_date is None:
        directory = resolved_root / "imai_news" / "full"
        files = sorted(directory.glob("*.parquet"))
        if not files:
            raise ValueError("Unified news partitions unavailable")
        latest_dates: list[str] = []
        for path in files[-2:]:
            cols = pq.read_schema(path).names
            col = "available_date" if "available_date" in cols else "publish_time"
            rows, _ = _read_partition(path, [col], None)
            for row in rows:
                val = str(row.get(col) or "").strip()[:10]
                if len(val) == 10:
                    latest_dates.append(val)
        if not latest_dates:
            raise ValueError("No available_date found in QDC imai_news partitions")
        target_date = max(latest_dates)

    prepared = select_and_triage_qdc_news(
        conn,
        resolved_root,
        target_date=target_date,
        sources=eff_sources,
        limit=limit,
        exclude_reposts=True,
        apply_noise_filter=apply_noise_filter,
    )
    records = prepared["records"]
    stats = prepared["triage_stats"]

    if not records:
        return {
            "status": "empty",
            "target_date": target_date,
            "sources": eff_sources,
            "limit": int(limit),
            "apply_noise_filter": bool(apply_noise_filter),
            "received": 0,
            "inserted": 0,
            "reused": 0,
            "metadata_updated": 0,
            "replaced": 0,
            **stats,
            "llm_calls": 0,
        }

    initialize_news_intake(conn)
    observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ingest_res = ingest_prepared_news(
        conn,
        prepared,
        observed_at=observed_at,
        historical_backfill=False,
    )
    return {
        "status": "succeeded",
        "target_date": target_date,
        "sources": eff_sources,
        "limit": int(limit),
        "apply_noise_filter": bool(apply_noise_filter),
        "received": int(ingest_res.get("received") or 0),
        "inserted": int(ingest_res.get("inserted") or 0),
        "reused": int(ingest_res.get("reused") or 0),
        "metadata_updated": int(ingest_res.get("metadata_updated") or 0),
        "replaced": int(ingest_res.get("replaced") or 0),
        **stats,
        "llm_calls": 0,
    }
