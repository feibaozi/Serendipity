from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

from app.data_sources.router import get_news_policy
from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain, load_domain_config

NewsReader = Callable[..., dict[str, Any]]


def _text(value: Any) -> str:
    return str(value or "").strip()


def _stock_code(value: Any) -> str:
    match = re.search(r"(\d{6})", _text(value))
    return match.group(1) if match else _text(value)


def _normalize_article(row: dict[str, Any]) -> dict[str, Any]:
    title = _text(row.get("title"))
    summary = _text(row.get("summary"))
    content = _text(row.get("content"))
    stock_code = _text(row.get("stock_code")) or None
    return {
        "published_at": _text(row.get("published_at")) or None,
        "title": title,
        "summary": summary,
        "content": content,
        "url": row.get("url"),
        "source": _text(row.get("source")) or "unknown",
        "stock_code": stock_code,
        "stock_name": row.get("stock_name"),
        "raw_row": row.get("raw_row") or row,
    }


def _domain_terms(domain_id: str) -> tuple[list[str], dict[str, str], dict[str, str]]:
    terms: list[str] = []
    theme_terms: dict[str, str] = {}
    stock_themes: dict[str, str] = {}
    try:
        cfg = load_domain_config(domain_id)
    except Exception:
        return terms, theme_terms, stock_themes
    for values in (cfg.get("keywords") or {}).values():
        if isinstance(values, list):
            for item in values:
                value = _text(item)
                if value and value not in terms:
                    terms.append(value)
    try:
        for node in flatten_chain_nodes(load_domain_chain(domain_id)):
            node_id = _text(node.get("node_id"))
            name = _text(node.get("name"))
            if name:
                theme_terms[name] = node_id
                if name not in terms:
                    terms.append(name)
            for ticker in node.get("a_share_tickers") or []:
                code = _stock_code(ticker)
                if code:
                    stock_themes[code] = node_id
    except Exception:
        pass
    return terms, theme_terms, stock_themes


def _match_article(article: dict[str, Any], domain_id: str | None) -> dict[str, Any]:
    text = f"{article.get('title') or ''} {article.get('summary') or ''} {article.get('content') or ''}"
    if domain_id:
        candidate_domains = [domain_id]
    else:
        candidate_domains = [str(item.get("domain_id")) for item in list_domains() if item.get("domain_id")]
    matched_domains: list[str] = []
    matched_themes: list[str] = []
    matched_terms: list[str] = []
    for candidate in candidate_domains:
        terms, theme_terms, stock_themes = _domain_terms(candidate)
        stock_code = _stock_code(article.get("stock_code"))
        for term in terms:
            if term and term in text:
                if candidate not in matched_domains:
                    matched_domains.append(candidate)
                if term not in matched_terms:
                    matched_terms.append(term)
                node_id = theme_terms.get(term)
                if node_id and node_id not in matched_themes:
                    matched_themes.append(node_id)
        stock_theme = stock_themes.get(stock_code)
        if stock_theme:
            if candidate not in matched_domains:
                matched_domains.append(candidate)
            if stock_theme not in matched_themes:
                matched_themes.append(stock_theme)
    return {
        "related_domain_ids": matched_domains,
        "related_themes": matched_themes,
        "matched_terms": matched_terms,
        "relevance_score": min(100, len(matched_terms) * 20) if matched_terms else 0,
    }


def build_news_policy_feed(
    domain_id: str | None = None,
    symbol: str | None = None,
    limit: int = 20,
    news_reader: NewsReader = get_news_policy,
) -> dict[str, Any]:
    result = news_reader(symbol=symbol, limit=max(1, min(limit, 100)))
    if not result.get("ok"):
        return {"ok": False, "data": None, "error": result.get("error") or "No usable news policy source"}
    data = result.get("data") or {}
    records = data.get("records") or []
    articles = []
    for row in records[:limit]:
        article = _normalize_article(row)
        match = _match_article(article, domain_id)
        article.update(match)
        articles.append(article)
    raw_article_count = len(articles)
    if domain_id:
        articles = [article for article in articles if article["related_domain_ids"]]
    relevant_article_count = len(articles)
    source = data.get("source") or {}
    quality_flags = list(data.get("quality_flags") or [])
    if domain_id and raw_article_count and not relevant_article_count:
        quality_flags.append("domain_relation_empty")
    if domain_id and relevant_article_count < raw_article_count:
        quality_flags.append("domain_relation_filtered")
    return {
        "ok": True,
        "data": {
            "feed_at": datetime.now(timezone.utc).isoformat(),
            "domain_id": domain_id,
            "symbol": symbol,
            "articles": articles,
            "article_count": len(articles),
            "raw_article_count": raw_article_count,
            "relevant_article_count": relevant_article_count,
            "source_summary": [
                {
                    "label": "news_policy",
                    "ok": bool(result.get("ok")),
                    "source_id": source.get("source_id"),
                    "latest_date": source.get("latest_date"),
                    "source_score": source.get("source_score"),
                    "is_fallback": bool(source.get("is_fallback")),
                    "quality_flags": quality_flags,
                    "error": result.get("error"),
                }
            ],
            "quality_flags": quality_flags,
        },
        "error": None,
    }
