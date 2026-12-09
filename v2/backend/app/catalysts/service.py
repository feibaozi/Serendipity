from __future__ import annotations

import re
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain, load_domain_config



EVENT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("policy", ("政策", "规划", "方案", "指导意见", "国务院", "发改", "工信", "监管", "补贴", "关税", "policy", "regulation")),
    ("order", ("订单", "中标", "合同", "采购", "签约", "招标", "order", "contract", "tender")),
    ("earnings", ("业绩", "预告", "财报", "净利", "营收", "盈利", "revenue", "earnings", "profit")),
    ("supply_disruption", ("停产", "减产", "断供", "短缺", "供应紧张", "库存", "产能", "supply", "shortage", "inventory", "capacity")),
    ("price", ("涨价", "降价", "价格", "报价", "成本", "price", "cost")),
    ("technology", ("技术", "研发", "突破", "发布", "量产", "认证", "专利", "technology", "patent")),
    ("capital", ("回购", "增持", "减持", "定增", "融资", "解禁", "buyback", "offering")),
    ("risk", ("处罚", "诉讼", "事故", "亏损", "下滑", "退市", "问询", "lawsuit", "loss", "recall")),
)

POSITIVE_TERMS = ("支持", "获批", "突破", "中标", "签约", "订单", "增持", "回购", "上调", "增长", "改善", "放量", "量产", "利好", "support", "approved", "growth")
NEGATIVE_TERMS = ("处罚", "诉讼", "事故", "亏损", "下滑", "减持", "取消", "停产", "断供", "退市", "问询", "风险", "negative", "loss", "downgrade")

EVENT_LEVEL_SCORES = {
    "policy": 82.0,
    "order": 86.0,
    "earnings": 84.0,
    "supply_disruption": 76.0,
    "price": 70.0,
    "technology": 68.0,
    "capital": 62.0,
    "risk": 78.0,
    "unknown": 35.0,
}

VERIFICATION_SCORES = {
    "policy": 70.0,
    "order": 88.0,
    "earnings": 92.0,
    "supply_disruption": 78.0,
    "price": 76.0,
    "technology": 68.0,
    "capital": 82.0,
    "risk": 84.0,
    "unknown": 35.0,
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _date_text(value: Any) -> str | None:
    raw = _text(value)
    if not raw:
        return None
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw[:10]
    return None


def _normalize_code(value: Any) -> str | None:
    raw = _text(value).upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else (raw or None)


def _article_date(row: dict[str, Any]) -> str | None:
    return _date_text(row.get("event_date")) or _date_text(row.get("published_at"))


def _as_of_date(value: Any) -> str:
    return _date_text(value) or datetime.now(timezone.utc).date().isoformat()


def _normalized_terms(values: Any) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    result: list[str] = []
    for value in values:
        term = _text(value).lower()
        if len(term) >= 2 and term not in result:
            result.append(term)
    return result


@lru_cache(maxsize=256)
def _domain_relation_map(domain_id: str) -> dict[str, Any]:
    config = load_domain_config(domain_id)
    domain_terms: list[str] = []
    for values in (config.get("keywords") or {}).values():
        domain_terms.extend(_normalized_terms(values))

    nodes: list[dict[str, Any]] = []
    try:
        chain = load_domain_chain(domain_id)
        for node in flatten_chain_nodes(chain):
            raw = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
            node_terms = [node.get("node_id"), node.get("name")]
            for key in ("aliases", "keywords", "tags"):
                if isinstance(raw.get(key), list):
                    node_terms.extend(raw[key])
            terms = _normalized_terms(node_terms)
            nodes.append(
                {
                    "node_id": _text(node.get("node_id")),
                    "name": _text(node.get("name")),
                    "terms": terms,
                    "stock_codes": [_normalize_code(code) for code in (node.get("a_share_tickers") or []) if _normalize_code(code)],
                    "stock_names": [_text(name).lower() for name in (node.get("a_share_names") or []) if _text(name)],
                }
            )
    except (FileNotFoundError, ValueError, OSError):
        nodes = []
    return {
        "domain_id": domain_id,
        "domain_terms": list(dict.fromkeys(domain_terms)),
        "nodes": nodes,
    }


@lru_cache(maxsize=1)
def _all_candidate_domains() -> tuple[str, ...]:
    return tuple(str(item.get("domain_id")) for item in list_domains() if item.get("domain_id"))


def _candidate_domains(domain_id: str | None) -> tuple[str, ...]:
    if domain_id:
        return (domain_id,)
    return _all_candidate_domains()


def _match_relations(article: dict[str, Any], domain_id: str | None) -> list[dict[str, Any]]:
    text = f"{_text(article.get('title'))} {_text(article.get('summary'))} {_text(article.get('content'))}".lower()
    stock_code = _normalize_code(article.get("stock_code"))
    matches: list[dict[str, Any]] = []
    for candidate_domain in _candidate_domains(domain_id):
        relation_map = _domain_relation_map(candidate_domain)
        domain_hit = any(term and term in text for term in relation_map["domain_terms"])
        for node in relation_map["nodes"]:
            matched_terms = [term for term in node["terms"] if term in text]
            stock_hit = bool(stock_code and stock_code in node["stock_codes"])
            if matched_terms or stock_hit:
                matches.append(
                    {
                        "domain_id": candidate_domain,
                        "theme_id": node["node_id"],
                        "chain_node_id": node["node_id"],
                        "matched_terms": list(dict.fromkeys(matched_terms)),
                        "stock_match": stock_hit,
                        "domain_match": domain_hit,
                    }
                )
        if domain_id and not any(item["domain_id"] == candidate_domain for item in matches):
            if domain_hit or not relation_map["domain_terms"]:
                matches.append(
                    {
                        "domain_id": candidate_domain,
                        "theme_id": None,
                        "chain_node_id": None,
                        "matched_terms": [term for term in relation_map["domain_terms"] if term in text],
                        "stock_match": bool(stock_code),
                        "domain_match": domain_hit,
                    }
                )
    return matches


def match_news_relations(article: dict[str, Any], domain_id: str | None = None) -> list[dict[str, Any]]:
    """Expose the deterministic news-to-domain matcher for other V2 stages."""
    return _match_relations(article, domain_id)


def _event_type(text: str) -> tuple[str, list[str]]:
    risk_terms = next(terms for event_type, terms in EVENT_RULES if event_type == "risk")
    risk_matches = [term for term in risk_terms if term.lower() in text]
    if risk_matches:
        return "risk", risk_matches
    for event_type, terms in EVENT_RULES:
        if event_type == "risk":
            continue
        matched = [term for term in terms if term.lower() in text]
        if matched:
            return event_type, matched
    return "unknown", []


def _direction(text: str) -> tuple[str, list[str], list[str]]:
    positive = [term for term in POSITIVE_TERMS if term.lower() in text]
    negative = [term for term in NEGATIVE_TERMS if term.lower() in text]
    if positive and negative:
        return "mixed", positive, negative
    if positive:
        return "positive", positive, negative
    if negative:
        return "negative", positive, negative
    return "neutral", positive, negative


def _source_reliability(source: str, source_id: str) -> float:
    value = f"{source} {source_id}".lower()
    if any(term in value for term in ("政府", "国务院", "工信", "发改", "证监", "交易所", "公告", "official")):
        return 95.0
    if any(term in value for term in ("财联社", "证券时报", "eastmoney", "tushare", "akshare", "reuters")):
        return 78.0
    return 60.0


def _scope_score(scope: str) -> float:
    return {"market": 100.0, "domain": 90.0, "theme": 75.0, "stock": 55.0, "unmapped": 20.0}.get(scope, 20.0)


__all__ = [
    "match_news_relations",
]
