from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.catalysts.repository import list_catalyst_events
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain, load_domain_config
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    resolve_business_sector_source,
)


ATTRIBUTION_RULE_VERSION = "sector_attribution_rule_v1"
STRICT_QUALITY = {"passed", "verified"}
POSITIVE_TERMS = ("支持", "获批", "突破", "中标", "签约", "订单", "增持", "回购", "增长", "改善", "量产", "利好")
NEGATIVE_TERMS = ("处罚", "诉讼", "事故", "亏损", "下滑", "减持", "取消", "停产", "断供", "退市", "风险", "利空")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _normalize_date(value: Any) -> str:
    raw = _text(value)
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _normalize_code(value: Any) -> str | None:
    match = re.search(r"(\d{6})", _text(value))
    return match.group(1) if match else None


def _terms(values: Any) -> list[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        return []
    result: list[str] = []
    for value in values:
        term = _text(value).lower()
        if len(term) >= 2 and term not in result:
            result.append(term)
    return result


def _strict(value: Any) -> bool:
    return _text(value).lower() in STRICT_QUALITY


def _published_date(value: Any) -> str | None:
    raw = _text(value)
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw[:10]
    return None


def _domain_relations() -> list[dict[str, Any]]:
    relations: list[dict[str, Any]] = []
    for item in list_domains():
        domain_id = _text(item.get("domain_id"))
        if not domain_id:
            continue
        try:
            config = load_domain_config(domain_id)
            chain = load_domain_chain(domain_id)
        except (FileNotFoundError, OSError, ValueError):
            continue
        domain_terms = _terms([item.get("name"), config.get("description")])
        keywords = config.get("keywords") or {}
        if isinstance(keywords, dict):
            for values in keywords.values():
                domain_terms.extend(_terms(values))
        nodes: list[dict[str, Any]] = []
        for node in flatten_chain_nodes(chain):
            raw = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
            node_terms = _terms([node.get("node_id"), node.get("name")])
            for key in ("aliases", "keywords", "tags"):
                node_terms.extend(_terms(raw.get(key)))
            codes = {_normalize_code(value) for value in (node.get("a_share_tickers") or [])}
            nodes.append(
                {
                    "node_id": _text(node.get("node_id")),
                    "name": _text(node.get("name")),
                    "terms": sorted(set(node_terms)),
                    "stock_codes": sorted(code for code in codes if code),
                }
            )
            domain_terms.extend(node_terms)
        relations.append(
            {
                "domain_id": domain_id,
                "domain_name": _text(item.get("name")) or domain_id,
                "terms": sorted(set(domain_terms)),
                "nodes": nodes,
            }
        )
    return relations


def build_attribution_context(trade_date: str) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    init_db()
    conn = get_conn()
    try:
        news_rows = conn.execute(
            """
            SELECT news_id, event_date, published_at, title, summary, source,
                   source_id, url, stock_code, stock_name, quality_status
            FROM news_policy_raw_v2
            WHERE event_date=? AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
            ORDER BY published_at DESC, news_id LIMIT 2000
            """,
            (selected_date,),
        ).fetchall()
    finally:
        conn.close()
    news = []
    for row in news_rows:
        item = dict(row)
        published = _published_date(item.get("published_at"))
        if published and published > selected_date:
            continue
        news.append(item)
    catalysts = []
    for item in list_catalyst_events(
        start_date=selected_date,
        end_date=selected_date,
        as_of=selected_date,
        limit=2000,
    ):
        if not _strict(item.get("quality_status")):
            continue
        published = _published_date(item.get("published_at"))
        if published and published > selected_date:
            continue
        catalysts.append(item)
    return {
        "trade_date": selected_date,
        "news": news,
        "catalysts": catalysts,
        "domains": _domain_relations(),
    }


def _target_members(
    trade_date: str,
    sector_type: str,
    sector_code: str,
    sector_source_id: str | None = None,
) -> set[str]:
    init_db()
    sector_source_id = resolve_business_sector_source(sector_source_id)
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT stock_code
            FROM choice_sector_membership_v2
            WHERE sector_type=? AND sector_code=? AND as_of_date=? AND is_member=1
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
              AND source_id=?
            """,
            (sector_type, sector_code, trade_date)
            + (CHOICE_SECTOR_SOURCE_ID,),
        ).fetchall()
    finally:
        conn.close()
    return {_text(row["stock_code"]) for row in rows if _text(row["stock_code"])}


def _article_text(item: dict[str, Any]) -> str:
    return f"{_text(item.get('title'))} {_text(item.get('summary'))}".lower()


def _source_key(item: dict[str, Any]) -> str:
    return _text(item.get("source_id")) or _text(item.get("source")) or "unknown"


def _calculate_confidence(
    *,
    evidence_count: int,
    source_count: int,
    linked_stock_count: int,
    member_count: int,
    relation_count: int,
    conflict_count: int,
) -> dict[str, Any]:
    if evidence_count <= 0:
        return {"score": None, "status": "blocked", "components": {}}
    components = {
        "date_match": min(100.0, evidence_count * 40.0),
        "multi_source": min(100.0, source_count * 50.0),
        "stock_consistency": min(100.0, linked_stock_count / max(1, member_count) * 100.0),
        "chain_relation": min(100.0, relation_count * 100.0),
        "counter_evidence": max(0.0, 100.0 - conflict_count * 50.0),
    }
    weights = {
        "date_match": 0.30,
        "multi_source": 0.20,
        "stock_consistency": 0.20,
        "chain_relation": 0.20,
        "counter_evidence": 0.10,
    }
    score = sum(components[key] * weights[key] for key in components)
    return {
        "score": round(score, 4),
        "status": "passed" if evidence_count >= 2 and source_count >= 2 else "partial",
        "components": components,
        "weights": weights,
    }


def calculate_sector_attribution(
    trade_date: str,
    *,
    sector_type: str,
    sector_code: str,
    sector_name: str | None = None,
    context: dict[str, Any] | None = None,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    sector_source_id = resolve_business_sector_source(sector_source_id)
    if context is None:
        context = build_attribution_context(selected_date)
    members = _target_members(selected_date, sector_type, sector_code, sector_source_id)
    # Sector codes are identifiers, not natural-language evidence terms.
    sector_terms = _terms([sector_name])
    relations: list[dict[str, Any]] = []
    for domain in context.get("domains") or []:
        domain_hits = [term for term in domain.get("terms") or [] if any(term in value or value in term for value in sector_terms)]
        node_hits: list[dict[str, Any]] = []
        for node in domain.get("nodes") or []:
            overlap = sorted(members.intersection(set(node.get("stock_codes") or [])))
            term_hits = [term for term in node.get("terms") or [] if any(term in value or value in term for value in sector_terms)]
            if overlap or term_hits:
                node_hits.append({"node_id": node.get("node_id"), "name": node.get("name"), "matched_terms": term_hits, "stock_overlap": overlap})
        if domain_hits or node_hits:
            relations.append(
                {
                    "domain_id": domain.get("domain_id"),
                    "domain_name": domain.get("domain_name"),
                    "matched_terms": sorted(set(domain_hits)),
                    "nodes": node_hits[:12],
                    "match_type": "stock_overlap" if any(item.get("stock_overlap") for item in node_hits) else "name_term",
                }
            )

    evidence: list[dict[str, Any]] = []
    linked_stocks: set[str] = set()
    conflict_count = 0
    relation_domain_ids = {str(item.get("domain_id")) for item in relations}
    relation_terms = {
        term
        for item in relations
        for term in item.get("matched_terms") or []
    }
    relation_terms.update(
        term
        for item in relations
        for node in item.get("nodes") or []
        for term in node.get("matched_terms") or []
    )
    for article in context.get("news") or []:
        text = _article_text(article)
        stock_code = _normalize_code(article.get("stock_code"))
        matched_terms = [term for term in [*sector_terms, *sorted(relation_terms)] if term and term in text]
        if stock_code and stock_code in members:
            linked_stocks.add(stock_code)
        if not matched_terms and not (stock_code and stock_code in members):
            continue
        positive = any(term in text for term in POSITIVE_TERMS)
        negative = any(term in text for term in NEGATIVE_TERMS)
        conflict_count += int(positive and negative)
        evidence.append(
            {
                "evidence_type": "news",
                "news_id": _text(article.get("news_id")),
                "event_date": _text(article.get("event_date")),
                "published_at": article.get("published_at"),
                "title": _text(article.get("title")),
                "summary": _text(article.get("summary")),
                "source": _text(article.get("source")) or _source_key(article),
                "source_id": _source_key(article),
                "url": article.get("url"),
                "stock_code": stock_code,
                "matched_terms": sorted(set(matched_terms)),
            }
        )

    for event in context.get("catalysts") or []:
        stock_code = _normalize_code(event.get("stock_code"))
        domain_hit = _text(event.get("domain_id")) in relation_domain_ids
        node_hit = any(_text(event.get("chain_node_id")) == _text(node.get("node_id")) for item in relations for node in item.get("nodes") or [])
        if not (domain_hit or node_hit or (stock_code and stock_code in members)):
            continue
        if stock_code and stock_code in members:
            linked_stocks.add(stock_code)
        text = _article_text(event)
        positive = any(term in text for term in POSITIVE_TERMS)
        negative = any(term in text for term in NEGATIVE_TERMS)
        conflict_count += int(positive and negative)
        evidence.append(
            {
                "evidence_type": "catalyst",
                "event_id": _text(event.get("event_id")),
                "news_id": _text(event.get("news_id")),
                "event_date": _text(event.get("event_date")),
                "published_at": event.get("published_at"),
                "title": _text(event.get("title")),
                "summary": _text(event.get("summary")),
                "source": _text(event.get("source")) or _source_key(event),
                "source_id": _source_key(event),
                "url": event.get("url"),
                "stock_code": stock_code,
                "event_type": _text(event.get("event_type")),
                "direction": _text(event.get("direction")),
            }
        )
    evidence.sort(key=lambda item: (_text(item.get("published_at")), _text(item.get("event_id")) or _text(item.get("news_id"))), reverse=True)
    confidence = _calculate_confidence(
        evidence_count=len(evidence),
        source_count=len({_source_key(item) for item in evidence}),
        linked_stock_count=len(linked_stocks),
        member_count=len(members),
        relation_count=len(relations),
        conflict_count=conflict_count,
    )
    missing_items: list[str] = []
    if not evidence:
        missing_items.append("target_date_news_or_catalyst_evidence_missing")
    if not relations:
        missing_items.append("existing_domain_chain_mapping_missing")
    status = "passed" if confidence["status"] == "passed" and relations else "partial" if evidence or relations else "blocked"
    return {
        "trade_date": selected_date,
        "sector_type": sector_type,
        "sector_code": sector_code,
        "sector_source_id": sector_source_id,
        "rule_version": ATTRIBUTION_RULE_VERSION,
        "status": status,
        "quality_status": status,
        "cause_confidence": confidence["score"],
        "cause_confidence_status": confidence["status"],
        "cause_confidence_components": confidence.get("components") or {},
        "cause_confidence_weights": confidence.get("weights") or {},
        "domain_matches": relations,
        "evidence": evidence[:20],
        "input_summary": {
            "target_member_count": len(members),
            "evidence_count": len(evidence),
            "news_evidence_count": sum(item.get("evidence_type") == "news" for item in evidence),
            "catalyst_evidence_count": sum(item.get("evidence_type") == "catalyst" for item in evidence),
            "linked_stock_count": len(linked_stocks),
            "mapped_domain_count": len(relations),
            "mapped_node_count": sum(len(item.get("nodes") or []) for item in relations),
        },
        "calculation": {
            "formula": "30% date match + 20% multi-source + 20% stock consistency + 20% existing chain relation + 10% counter-evidence check",
            "evidence_rule": "原始新闻按目标事件日读取；正式催化事件只读取已确认关系物化记录，且 published_at 晚于目标日时排除。",
            "membership_rule": "exact target trade_date strict point-in-time members",
            "source_tables": [
                "news_policy_raw_v2",
                "catalyst_event_v2",
                "choice_sector_membership_v2",
                "config/domains",
                "config/chains",
            ],
        },
        "source_refs": [
            {"table": "news_policy_raw_v2", "trade_dates": [selected_date], "row_count": sum(item.get("evidence_type") == "news" for item in evidence)},
            {"table": "catalyst_event_v2", "trade_dates": [selected_date], "row_count": sum(item.get("evidence_type") == "catalyst" for item in evidence)},
            {"table": "choice_sector_membership_v2", "trade_dates": [selected_date], "quality_status": "passed/verified"},
            {"path": "config/domains + config/chains", "mapping_count": len(relations)},
        ],
        "missing_items": missing_items,
        "future_data_used": False,
        "writes_performed": False,
    }
