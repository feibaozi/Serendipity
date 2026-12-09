"""Deterministic target relevance for reviewed evidence relations.

Review status answers whether a relation was reviewed.  This module answers a
different question: whether the source text actually addresses that target.
Only direct relations may feed formal consumers.
"""

from __future__ import annotations

import re
from typing import Any

from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config


RELEVANCE_RULE_VERSION = "relation_relevance_v1"
RELEVANCE_CLASSES = {"direct", "context", "unmatched"}
AUTO_CONFIRM_TARGET_TYPES = {"theme", "chain_node", "stock"}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _source_text(evidence: dict[str, Any], source_article: dict[str, Any] | None) -> str:
    source = source_article if isinstance(source_article, dict) else {}
    return " ".join(
        _text(value)
        for value in (
            source.get("title"),
            source.get("summary"),
            source.get("content"),
            evidence.get("title"),
            evidence.get("summary"),
        )
        if _text(value)
    )


def _useful_terms(values: Any) -> set[str]:
    if not isinstance(values, list):
        return set()
    return {value for item in values if len(value := _text(item)) >= 2}


def _domain_terms(domain_id: str) -> set[str]:
    try:
        config = load_domain_config(domain_id)
    except (FileNotFoundError, TypeError, ValueError):
        return set()
    terms = {_text((config.get("domain") or {}).get("name")), _text(domain_id)}
    for group in (config.get("keywords") or {}).values():
        if isinstance(group, list):
            terms.update(_text(value) for value in group)
    return {term for term in terms if len(term) >= 2}


def _chain_node_terms(node_id: str) -> set[str]:
    terms = {_text(node_id), _text(node_id).replace("_", " ")}
    if "/" in node_id:
        domain_id, local_id = node_id.split("/", 1)
        try:
            for node in flatten_chain_nodes(load_domain_chain(domain_id)):
                if _text(node.get("node_id")) == local_id:
                    terms.add(_text(node.get("name")))
                    terms.update(_text(value) for value in node.get("aliases") or [])
        except (FileNotFoundError, KeyError, OSError, TypeError, ValueError):
            pass
        return {term for term in terms if len(term) >= 2}
    try:
        from app.domains.catalog import list_domains

        for domain in list_domains():
            domain_id = _text(domain.get("domain_id"))
            if not domain_id:
                continue
            for node in flatten_chain_nodes(load_domain_chain(domain_id)):
                if _text(node.get("node_id")) == node_id:
                    terms.add(_text(node.get("name")))
                    terms.update(_text(value) for value in node.get("aliases") or [])
    except (FileNotFoundError, KeyError, OSError, TypeError, ValueError):
        pass
    return {term for term in terms if len(term) >= 2}


def _target_terms(relation: dict[str, Any]) -> set[str]:
    target_type = _text(relation.get("target_type"))
    target_id = _text(relation.get("target_id"))
    if target_type == "domain":
        return _domain_terms(target_id)
    if target_type in {"theme", "chain_node"}:
        return _chain_node_terms(target_id)
    if target_type == "stock":
        code = re.search(r"\d{6}", target_id)
        terms = {code.group(0)} if code else set()
        stock_name = _text(relation.get("stock_name"))
        if len(stock_name) >= 2:
            terms.add(stock_name)
        return terms
    if target_type == "fact" and target_id == _text(relation.get("evidence_id")):
        return {target_id}
    return set()


def _canonical_target_terms(relation: dict[str, Any]) -> set[str]:
    """Return only names that identify one concrete target without broad aliases."""

    target_type = _text(relation.get("target_type"))
    target_id = _text(relation.get("target_id"))
    if target_type == "stock":
        code = re.search(r"\d{6}", target_id)
        terms = {code.group(0)} if code else set()
        stock_name = _text(relation.get("stock_name"))
        if len(stock_name) >= 2:
            terms.add(stock_name)
        return terms
    if target_type not in {"theme", "chain_node"}:
        return set()

    if "/" in target_id:
        domain_id, local_id = target_id.split("/", 1)
        try:
            return {target_id} | {
                _text(node.get("name"))
                for node in flatten_chain_nodes(load_domain_chain(domain_id))
                if _text(node.get("node_id")) == local_id and len(_text(node.get("name"))) >= 2
            }
        except (FileNotFoundError, KeyError, OSError, TypeError, ValueError):
            return {target_id}

    terms = {target_id, target_id.replace("_", " ")}
    try:
        from app.domains.catalog import list_domains

        for domain in list_domains():
            domain_id = _text(domain.get("domain_id"))
            if not domain_id:
                continue
            for node in flatten_chain_nodes(load_domain_chain(domain_id)):
                if _text(node.get("node_id")) == target_id:
                    terms.add(_text(node.get("name")))
    except (FileNotFoundError, KeyError, OSError, TypeError, ValueError):
        pass
    return {term for term in terms if len(term) >= 2}


def classify_relation_relevance(
    *,
    relation: dict[str, Any],
    evidence: dict[str, Any],
    source_article: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify a relation without inferring a direction or investment view."""

    target_type = _text(relation.get("target_type"))
    target_id = _text(relation.get("target_id"))
    text = _source_text(evidence, source_article)
    if target_type == "fact" and target_id == _text(relation.get("evidence_id")):
        return {
            "relevance_class": "direct",
            "reason_code": "self_evidence_fact",
            "evidence_terms": [],
            "rule_version": RELEVANCE_RULE_VERSION,
        }
    if not text:
        return {
            "relevance_class": "unmatched",
            "reason_code": "source_text_missing",
            "evidence_terms": [],
            "rule_version": RELEVANCE_RULE_VERSION,
        }

    target_terms = _target_terms(relation)
    matched_terms = _useful_terms(relation.get("matched_terms"))
    target_hits = sorted(term for term in target_terms if term in text)
    matched_hits = sorted(term for term in matched_terms if term in text)

    # A direct relation needs a target-specific expression in the source.  For
    # domains/nodes, an incidental generic quote is not sufficient.
    if target_hits:
        evidence_terms = sorted(set(target_hits) | set(matched_hits))
        return {
            "relevance_class": "direct",
            "reason_code": "target_term_present",
            "evidence_terms": evidence_terms,
            "rule_version": RELEVANCE_RULE_VERSION,
        }
    if matched_hits:
        return {
            "relevance_class": "context",
            "reason_code": "generic_context_only",
            "evidence_terms": matched_hits,
            "rule_version": RELEVANCE_RULE_VERSION,
        }
    return {
        "relevance_class": "unmatched",
        "reason_code": "target_term_absent",
        "evidence_terms": [],
        "rule_version": RELEVANCE_RULE_VERSION,
    }


def evaluate_rule_auto_confirmation(
    *,
    relation: dict[str, Any],
    evidence: dict[str, Any],
    relevance: dict[str, Any] | None,
    source_article: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check auto-confirmation eligibility using the frozen first classification."""

    if not relevance:
        return {"eligible": False, "reason_code": "relation_relevance_missing", "relevance": None, "evidence_terms": []}
    frozen_relevance = dict(relevance)
    target_type = _text(relation.get("target_type"))
    if _text(relation.get("match_method")) != "rule":
        return {"eligible": False, "reason_code": "match_method_not_rule", "relevance": frozen_relevance, "evidence_terms": []}
    if target_type not in AUTO_CONFIRM_TARGET_TYPES:
        return {"eligible": False, "reason_code": "target_type_not_supported", "relevance": frozen_relevance, "evidence_terms": []}
    if frozen_relevance.get("relevance_class") != "direct":
        return {"eligible": False, "reason_code": "relation_not_direct", "relevance": frozen_relevance, "evidence_terms": []}

    text = _source_text(evidence, source_article)
    canonical_hits = sorted(term for term in _canonical_target_terms(relation) if term in text)
    stock_code = re.search(r"\d{6}", _text(relation.get("target_id")))
    source_code = re.search(r"\d{6}", _text((source_article or {}).get("stock_code")))
    if stock_code and source_code and stock_code.group(0) == source_code.group(0):
        canonical_hits = sorted(set(canonical_hits) | {stock_code.group(0)})
    if not canonical_hits:
        return {"eligible": False, "reason_code": "canonical_target_term_absent", "relevance": frozen_relevance, "evidence_terms": []}
    return {
        "eligible": True,
        "reason_code": "rule_canonical_target_term_present",
        "relevance": frozen_relevance,
        "evidence_terms": canonical_hits,
    }
