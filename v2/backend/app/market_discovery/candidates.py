from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_discovery.candidate_chain_builder import build_candidate_chain
from app.market_discovery.snapshots import get_sector_anomaly_snapshot
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


CANDIDATE_RULE_VERSION = "sector_candidate_rule_v1"
DIFFUSION_RULE_VERSION = "sector_diffusion_rule_v1"
JOINT_CANDIDATE_RULE_VERSION = "sector_joint_candidate_rule_v1"
CANDIDATE_MIN_SIGNAL_SCORE = 55.0


def _text(value: Any) -> str:
    return str(value or "").strip()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_date(value: Any) -> str:
    raw = _text(value)
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trigger_date: {value!r}") from exc


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result else None


def _weighted_score(values: list[tuple[str, float | None, float]]) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    weighted_sum = 0.0
    used_weight = 0.0
    missing: list[str] = []
    for factor, value, weight in values:
        if value is None:
            details.append({"factor": factor, "value": None, "weight": weight, "contribution": None, "status": "partial"})
            missing.append(factor)
            continue
        contribution = value * weight
        weighted_sum += contribution
        used_weight += weight
        details.append({"factor": factor, "value": round(value, 4), "weight": weight, "contribution": round(contribution, 4), "status": "passed"})
    return {
        "score": round(weighted_sum / used_weight, 4) if used_weight else None,
        "used_weight": round(used_weight, 4),
        "factor_details": details,
        "missing_items": missing,
    }


def _attribution(snapshot: dict[str, Any]) -> dict[str, Any]:
    components = snapshot.get("components") or {}
    value = components.get("attribution")
    return value if isinstance(value, dict) else {}


def _domain_matches(attribution: dict[str, Any]) -> list[dict[str, Any]]:
    values = attribution.get("domain_matches")
    return values if isinstance(values, list) else []


def _related_stock_codes(attribution: dict[str, Any]) -> list[str]:
    codes: set[str] = set()
    for domain in _domain_matches(attribution):
        for node in domain.get("nodes") or []:
            codes.update(_text(code) for code in node.get("stock_overlap") or [] if _text(code))
    for item in attribution.get("evidence") or []:
        code = _text(item.get("stock_code"))
        if code:
            codes.add(code)
    return sorted(codes)


def _candidate_type(matches: list[dict[str, Any]]) -> str:
    if any(node for item in matches for node in item.get("nodes") or []):
        return "candidate_theme"
    if matches:
        return "candidate_chain"
    return "candidate_domain"


def _calculate_scores(snapshot: dict[str, Any]) -> dict[str, Any]:
    components = snapshot.get("components") or {}
    attribution = _attribution(snapshot)
    attribution_input = components.get("attribution_input_summary") or {}
    matches = _domain_matches(attribution)
    linked_stock_count = int(attribution_input.get("linked_stock_count") or len(_related_stock_codes(attribution)))
    target_member_count = int(attribution_input.get("target_member_count") or 0)
    mapped_node_count = int(attribution_input.get("mapped_node_count") or sum(len(item.get("nodes") or []) for item in matches))
    mapped_domain_count = int(attribution_input.get("mapped_domain_count") or len(matches))

    stock_breadth = min(100.0, linked_stock_count / 5.0 * 100.0) if target_member_count > 0 else None
    candidate_score = _weighted_score(
        [
            ("anomaly_score", _number(snapshot.get("anomaly_score")), 0.45),
            ("capital_score", _number(snapshot.get("capital_score")), 0.25),
            ("cause_confidence", _number(snapshot.get("cause_confidence")), 0.20),
            ("stock_breadth", stock_breadth, 0.10),
        ]
    )

    diffusion_score = _weighted_score(
        [
            ("node_breadth", min(100.0, mapped_node_count / 3.0 * 100.0) if mapped_node_count else None, 0.35),
            ("stock_overlap_breadth", stock_breadth, 0.25),
            ("cause_support", _number(snapshot.get("cause_confidence")), 0.20),
            ("cross_domain", min(100.0, mapped_domain_count / 2.0 * 100.0) if mapped_domain_count else None, 0.20),
        ]
    )
    return {
        "candidate_score": candidate_score,
        "diffusion_score": diffusion_score,
        "preheat_score": None,
        "preheat_status": "deferred_until_time_series",
        "inputs": {
            "anomaly_score": snapshot.get("anomaly_score"),
            "capital_score": snapshot.get("capital_score"),
            "cause_confidence": snapshot.get("cause_confidence"),
            "target_member_count": target_member_count,
            "linked_stock_count": linked_stock_count,
            "mapped_domain_count": mapped_domain_count,
            "mapped_node_count": mapped_node_count,
        },
    }


def calculate_candidate_draft(snapshot: dict[str, Any]) -> dict[str, Any]:
    trigger_date = _normalize_date(snapshot.get("trade_date"))
    snapshot_id = _text(snapshot.get("snapshot_id"))
    if not snapshot_id:
        raise ValueError("source snapshot_id is required")
    if bool(snapshot.get("future_data_used")):
        return {
            "status": "blocked",
            "eligible": False,
            "blocking_reasons": ["source_snapshot_future_data_used"],
            "future_data_used": True,
            "writes_performed": False,
        }

    anomaly_score = _number(snapshot.get("anomaly_score"))
    capital_score = _number(snapshot.get("capital_score"))
    quality_status = _text(snapshot.get("quality_status")) or "blocked"
    blocking_reasons: list[str] = []
    if quality_status == "blocked":
        blocking_reasons.append("source_snapshot_quality_blocked")
    if anomaly_score is None and capital_score is None:
        blocking_reasons.append("no_scored_signal_available")
    if max(anomaly_score or 0.0, capital_score or 0.0) < CANDIDATE_MIN_SIGNAL_SCORE:
        blocking_reasons.append("signal_score_below_candidate_threshold")
    scores = _calculate_scores(snapshot)
    attribution = _attribution(snapshot)
    matches = _domain_matches(attribution)
    candidate_type = _candidate_type(matches)
    sector_name = _text(snapshot.get("sector_name")) or _text(snapshot.get("sector_code"))
    candidate_name = {
        "candidate_theme": sector_name,
        "candidate_chain": f"{sector_name}产业链候选",
        "candidate_domain": f"{sector_name}领域候选",
    }[candidate_type]
    related_codes = _related_stock_codes(attribution)
    missing_items = sorted({
        _text(item)
        for item in (snapshot.get("missing_items") or []) + (attribution.get("missing_items") or [])
        if _text(item)
    })
    if not attribution.get("evidence"):
        missing_items.append("candidate_cause_evidence_insufficient")
    if not matches:
        missing_items.append("candidate_existing_domain_mapping_missing")
    missing_items = sorted(set(missing_items))
    eligible = not blocking_reasons
    candidate_id = f"mdc-{hashlib.sha256(f'{snapshot_id}|{candidate_type}|{CANDIDATE_RULE_VERSION}'.encode('utf-8')).hexdigest()[:24]}"
    domain_ids = sorted({_text(item.get("domain_id")) for item in matches if _text(item.get("domain_id"))})
    domain_id = domain_ids[0] if len(domain_ids) == 1 else None
    source_sectors = [
        {
            "snapshot_id": snapshot_id,
            "sector_id": snapshot.get("sector_id"),
            "sector_type": snapshot.get("sector_type"),
            "sector_code": snapshot.get("sector_code"),
            "sector_name": snapshot.get("sector_name"),
            "sector_source_id": snapshot.get("sector_source_id") or (snapshot.get("components") or {}).get("sector_source_id"),
        }
    ]
    chain_bundle = build_candidate_chain(
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        trigger_date=trigger_date,
        source_sectors=source_sectors,
        domain_matches=matches,
        related_stock_codes=related_codes,
    )
    chain_refs = chain_bundle["chain_generation"]["source_refs"]
    return {
        "candidate_id": candidate_id,
        "candidate_type": candidate_type,
        "candidate_name": candidate_name,
        "trigger_date": trigger_date,
        "sector_id": _text(snapshot.get("sector_id")),
        "sector_type": _text(snapshot.get("sector_type")),
        "sector_code": _text(snapshot.get("sector_code")),
        "sector_source_id": _text(snapshot.get("sector_source_id") or (snapshot.get("components") or {}).get("sector_source_id")) or None,
        "domain_id": domain_id,
        "status": "draft" if eligible else "blocked",
        "candidate_version": 1,
        "candidate_score": scores["candidate_score"]["score"],
        "diffusion_score": scores["diffusion_score"]["score"],
        "preheat_score": scores["preheat_score"],
        "source_snapshot_id": snapshot_id,
        "source_snapshot_ids": [snapshot_id],
        "candidate": {
            "schema_version": "market_discovery_candidate_v1",
            "candidate_type": candidate_type,
            "candidate_name": candidate_name,
            "trigger_date": trigger_date,
            "source_sector": {
                "sector_id": snapshot.get("sector_id"),
                "sector_type": snapshot.get("sector_type"),
                "sector_code": snapshot.get("sector_code"),
                "sector_name": snapshot.get("sector_name"),
                "sector_source_id": snapshot.get("sector_source_id") or (snapshot.get("components") or {}).get("sector_source_id"),
            },
            "source_snapshot_ids": [snapshot_id],
            "domain_matches": matches,
            "related_stock_codes": related_codes,
            "scores": scores,
            "unknowns": missing_items,
            **chain_bundle,
        },
        "evidence": {
            "source_refs": _unique_items(
                [*((snapshot.get("evidence") or {}).get("source_refs") or []), *chain_refs],
                ("table", "method", "selection_rule"),
            ),
            "attribution_evidence": attribution.get("evidence") or [],
            "future_data_used": False,
        },
        "validation": {
            "status": "pending_review" if eligible else "blocked",
            "eligible": eligible,
            "blocking_reasons": blocking_reasons,
            "missing_items": missing_items,
            "candidate_rule_version": CANDIDATE_RULE_VERSION,
            "diffusion_rule_version": DIFFUSION_RULE_VERSION,
            "preheat_status": scores["preheat_status"],
            "chain_generation_rule_version": chain_bundle["chain_generation"]["rule_version"],
            "formal_readiness": chain_bundle["formal_readiness"],
        },
        "chain_generation": chain_bundle["chain_generation"],
        "formal_readiness": chain_bundle["formal_readiness"],
        "missing_items": missing_items,
        "blocking_reasons": blocking_reasons,
        "future_data_used": False,
        "writes_performed": False,
    }


def persist_candidate_draft(draft: dict[str, Any]) -> dict[str, Any]:
    if draft.get("status") != "draft":
        return {"created": False, "write_action": "skipped", "writes_performed": False}
    candidate_id = _text(draft.get("candidate_id"))
    if not candidate_id:
        raise ValueError("candidate_id is required")
    now = _now()
    params = (
        candidate_id,
        _text(draft.get("candidate_type")),
        _text(draft.get("candidate_name")),
        _text(draft.get("trigger_date")),
        _text(draft.get("sector_id")),
        _text(draft.get("sector_type")),
        _text(draft.get("sector_code")),
        _text(draft.get("domain_id")) or None,
        _text(draft.get("status")),
        int(draft.get("candidate_version") or 1),
        draft.get("candidate_score"),
        draft.get("diffusion_score"),
        draft.get("preheat_score"),
        _text(draft.get("source_snapshot_id")),
        _json(draft.get("source_snapshot_ids") or []),
        _json(draft.get("candidate") or {}),
        _json(draft.get("evidence") or {}),
        _json(draft.get("validation") or {}),
        int(bool(draft.get("future_data_used"))),
        now,
        now,
    )
    init_db()
    conn = get_conn()
    try:
        existing = conn.execute("SELECT candidate_id FROM market_discovery_candidate_v2 WHERE candidate_id=?", (candidate_id,)).fetchone()
        conn.execute(
            """
            INSERT INTO market_discovery_candidate_v2
                (candidate_id, candidate_type, candidate_name, trigger_date,
                 sector_id, sector_type, sector_code, domain_id, status,
                 candidate_version, candidate_score, diffusion_score, preheat_score,
                 source_snapshot_id, source_snapshot_ids_json, candidate_json,
                 evidence_json, validation_json, future_data_used, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(candidate_id) DO UPDATE SET
                candidate_type=excluded.candidate_type,
                candidate_name=excluded.candidate_name,
                trigger_date=excluded.trigger_date,
                sector_id=excluded.sector_id,
                sector_type=excluded.sector_type,
                sector_code=excluded.sector_code,
                domain_id=excluded.domain_id,
                status=excluded.status,
                candidate_version=excluded.candidate_version,
                candidate_score=excluded.candidate_score,
                diffusion_score=excluded.diffusion_score,
                preheat_score=excluded.preheat_score,
                source_snapshot_ids_json=excluded.source_snapshot_ids_json,
                candidate_json=excluded.candidate_json,
                evidence_json=excluded.evidence_json,
                validation_json=excluded.validation_json,
                future_data_used=excluded.future_data_used,
                updated_at=excluded.updated_at
            """,
            params,
        )
        conn.commit()
    finally:
        conn.close()
    return {"created": not existing, "write_action": "updated" if existing else "inserted", "writes_performed": True, "candidate_id": candidate_id}


def create_candidate_from_snapshot(snapshot_id: str) -> dict[str, Any]:
    snapshot = get_sector_anomaly_snapshot(_text(snapshot_id))
    if snapshot is None:
        raise ValueError("source anomaly snapshot not found")
    draft = calculate_candidate_draft(snapshot)
    if draft.get("status") != "draft":
        return draft
    write_result = persist_candidate_draft(draft)
    draft["writes_performed"] = True
    draft["write_action"] = write_result["write_action"]
    return draft


def _unique_items(items: list[dict[str, Any]], keys: tuple[str, ...]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        identity = "|".join(_text(item.get(key)) for key in keys)
        if not identity or identity in seen:
            continue
        seen.add(identity)
        result.append(item)
    return result


def _snapshot_related_codes(snapshot: dict[str, Any]) -> list[str]:
    return _related_stock_codes(_attribution(snapshot))


def _merge_domain_matches(snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    domains: dict[str, dict[str, Any]] = {}
    for snapshot in snapshots:
        snapshot_id = _text(snapshot.get("snapshot_id"))
        for relation in _domain_matches(_attribution(snapshot)):
            domain_id = _text(relation.get("domain_id"))
            if not domain_id:
                continue
            current = domains.setdefault(
                domain_id,
                {
                    "domain_id": domain_id,
                    "domain_name": _text(relation.get("domain_name")),
                    "match_types": [],
                    "source_snapshot_ids": [],
                    "nodes": {},
                },
            )
            match_type = _text(relation.get("match_type"))
            if match_type and match_type not in current["match_types"]:
                current["match_types"].append(match_type)
            if snapshot_id and snapshot_id not in current["source_snapshot_ids"]:
                current["source_snapshot_ids"].append(snapshot_id)
            for node in relation.get("nodes") or []:
                node_id = _text(node.get("node_id"))
                if not node_id:
                    continue
                merged_node = current["nodes"].setdefault(
                    node_id,
                    {
                        "node_id": node_id,
                        "name": _text(node.get("name")),
                        "source_snapshot_ids": [],
                        "stock_overlap": [],
                    },
                )
                if snapshot_id and snapshot_id not in merged_node["source_snapshot_ids"]:
                    merged_node["source_snapshot_ids"].append(snapshot_id)
                for code in node.get("stock_overlap") or []:
                    normalized = _text(code)
                    if normalized and normalized not in merged_node["stock_overlap"]:
                        merged_node["stock_overlap"].append(normalized)
    return [
        {
            **{key: value for key, value in relation.items() if key != "nodes"},
            "nodes": [
                {**node, "stock_overlap": sorted(node["stock_overlap"])}
                for node in relation["nodes"].values()
            ],
        }
        for relation in sorted(domains.values(), key=lambda item: item["domain_id"])
    ]


def _merge_attribution_evidence(snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    for snapshot in snapshots:
        snapshot_id = _text(snapshot.get("snapshot_id"))
        for item in (_attribution(snapshot).get("evidence") or []):
            identity = _text(item.get("source_id")) or _text(item.get("event_id")) or _text(item.get("news_id"))
            if not identity:
                continue
            evidence.append({**item, "source_snapshot_id": snapshot_id})
    merged: dict[str, dict[str, Any]] = {}
    for item in evidence:
        identity = _text(item.get("source_id")) or _text(item.get("event_id")) or _text(item.get("news_id"))
        current = merged.setdefault(identity, dict(item))
        source_ids = current.setdefault("source_snapshot_ids", [])
        source_id = _text(item.get("source_snapshot_id"))
        if source_id and source_id not in source_ids:
            source_ids.append(source_id)
        current.pop("source_snapshot_id", None)
    return list(merged.values())


def _mean_score(snapshots: list[dict[str, Any]], key: str) -> float | None:
    values = [_number(snapshot.get(key)) for snapshot in snapshots]
    available = [value for value in values if value is not None]
    return round(sum(available) / len(available), 4) if available else None


def _joint_diffusion_view(
    snapshots: list[dict[str, Any]],
    domain_matches: list[dict[str, Any]],
    stock_codes: list[str],
) -> dict[str, Any]:
    sectors = [
        {
            "snapshot_id": _text(snapshot.get("snapshot_id")),
            "sector_type": _text(snapshot.get("sector_type")),
            "sector_code": _text(snapshot.get("sector_code")),
            "sector_name": _text(snapshot.get("sector_name")) or _text(snapshot.get("sector_code")),
            "anomaly_score": snapshot.get("anomaly_score"),
            "capital_score": snapshot.get("capital_score"),
        }
        for snapshot in snapshots
    ]
    domains = [
        {
            "domain_id": relation["domain_id"],
            "domain_name": relation.get("domain_name"),
            "source_snapshot_ids": relation.get("source_snapshot_ids") or [],
        }
        for relation in domain_matches
    ]
    nodes = [
        {
            "node_id": node["node_id"],
            "name": node.get("name"),
            "domain_id": relation["domain_id"],
            "source_snapshot_ids": node.get("source_snapshot_ids") or [],
            "stock_overlap": node.get("stock_overlap") or [],
        }
        for relation in domain_matches
        for node in relation.get("nodes") or []
    ]
    edges: list[dict[str, Any]] = []
    for sector in sectors:
        for relation in domain_matches:
            source_ids = relation.get("source_snapshot_ids") or []
            if sector["snapshot_id"] in source_ids:
                edges.append({"from": sector["snapshot_id"], "to": relation["domain_id"], "type": "sector_to_domain"})
        for node in nodes:
            if sector["snapshot_id"] in node["source_snapshot_ids"]:
                edges.append({"from": sector["snapshot_id"], "to": node["node_id"], "type": "sector_to_node"})
    for node in nodes:
        for code in node["stock_overlap"]:
            edges.append({"from": node["node_id"], "to": code, "type": "node_to_stock"})
    return {
        "layers": [
            {"layer": "source_sectors", "items": sectors},
            {"layer": "domains", "items": domains},
            {"layer": "nodes", "items": nodes},
            {"layer": "stocks", "items": [{"stock_code": code} for code in stock_codes]},
        ],
        "edges": _unique_items(edges, ("from", "to", "type")),
        "legend": {
            "source_sectors": "目标日发生异动的市场板块",
            "domains": "已有领域映射",
            "nodes": "已有产业链节点映射",
            "stocks": "节点或证据关联的 A 股代码",
        },
    }


def calculate_joint_candidate_draft(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    if len(snapshots) < 2:
        raise ValueError("联合候选至少需要选择两条异动快照")
    snapshot_ids = [_text(snapshot.get("snapshot_id")) for snapshot in snapshots]
    if any(not snapshot_id for snapshot_id in snapshot_ids):
        raise ValueError("source snapshot_id is required")
    if len(set(snapshot_ids)) != len(snapshot_ids):
        raise ValueError("联合候选不能重复选择同一条异动快照")
    dates = {_normalize_date(snapshot.get("trade_date")) for snapshot in snapshots}
    profiles = {_text(snapshot.get("profile_id")) for snapshot in snapshots}
    universes = {_text(snapshot.get("universe_snapshot_id")) for snapshot in snapshots}
    blocking_reasons: list[str] = []
    if len(dates) != 1:
        blocking_reasons.append("source_snapshot_trade_date_mismatch")
    if len(profiles) != 1:
        blocking_reasons.append("source_snapshot_profile_mismatch")
    if len(universes) != 1:
        blocking_reasons.append("source_snapshot_universe_mismatch")
    sector_sources = {
        _text(snapshot.get("sector_source_id") or (snapshot.get("components") or {}).get("sector_source_id"))
        for snapshot in snapshots
    }
    if len(sector_sources) > 1:
        blocking_reasons.append("source_snapshot_sector_source_mismatch")
    if sector_sources - {"", CHOICE_SECTOR_SOURCE_ID}:
        blocking_reasons.append("source_snapshot_sector_source_unsupported")
    if any(bool(snapshot.get("future_data_used")) for snapshot in snapshots):
        blocking_reasons.append("source_snapshot_future_data_used")
    if any(_text(snapshot.get("quality_status")) == "blocked" for snapshot in snapshots):
        blocking_reasons.append("source_snapshot_quality_blocked")

    domain_matches = _merge_domain_matches(snapshots)
    related_codes = sorted({code for snapshot in snapshots for code in _snapshot_related_codes(snapshot)})
    source_code_sets = [set(_snapshot_related_codes(snapshot)) for snapshot in snapshots]
    non_empty_sets = [codes for codes in source_code_sets if codes]
    stock_intersection = sorted(set.intersection(*non_empty_sets)) if non_empty_sets else []
    evidence = _merge_attribution_evidence(snapshots)
    target_member_count = sum(int((_attribution(snapshot).get("input_summary") or {}).get("target_member_count") or 0) for snapshot in snapshots)
    mapped_node_count = sum(len(relation.get("nodes") or []) for relation in domain_matches)
    mapped_domain_count = len(domain_matches)
    sector_breadth = min(100.0, len(snapshots) / 3.0 * 100.0)
    stock_breadth = min(100.0, len(related_codes) / 5.0 * 100.0) if related_codes else None
    evidence_consistency = min(100.0, len({
        _text(snapshot.get("snapshot_id"))
        for snapshot in snapshots
        if _attribution(snapshot).get("evidence")
    }) / len(snapshots) * 100.0)
    scores = {
        "candidate_score": _weighted_score(
            [
                ("anomaly_consensus", _mean_score(snapshots, "anomaly_score"), 0.35),
                ("capital_consensus", _mean_score(snapshots, "capital_score"), 0.20),
                ("cause_consensus", _mean_score(snapshots, "cause_confidence"), 0.15),
                ("sector_breadth", sector_breadth, 0.20),
                ("evidence_consistency", evidence_consistency, 0.10),
            ]
        ),
        "diffusion_score": _weighted_score(
            [
                ("node_breadth", min(100.0, mapped_node_count / max(3.0, len(snapshots)) * 100.0) if mapped_node_count else None, 0.30),
                ("sector_breadth", sector_breadth, 0.20),
                ("stock_overlap_breadth", stock_breadth, 0.15),
                ("cause_support", _mean_score(snapshots, "cause_confidence"), 0.15),
                ("cross_domain", min(100.0, mapped_domain_count / 2.0 * 100.0) if mapped_domain_count else None, 0.20),
            ]
        ),
    }
    max_signal = max(_mean_score(snapshots, "anomaly_score") or 0.0, _mean_score(snapshots, "capital_score") or 0.0)
    if max_signal < CANDIDATE_MIN_SIGNAL_SCORE:
        blocking_reasons.append("joint_signal_score_below_candidate_threshold")
    candidate_type = _candidate_type(domain_matches)
    primary_domain = domain_matches[0] if len(domain_matches) == 1 else None
    sector_names = [_text(snapshot.get("sector_name")) or _text(snapshot.get("sector_code")) for snapshot in snapshots]
    if candidate_type == "candidate_theme":
        candidate_name = f"{_text(primary_domain.get('domain_name')) if primary_domain else sector_names[0]}联合题材候选"
    elif candidate_type == "candidate_chain":
        candidate_name = f"{sector_names[0]}联合产业链候选"
    else:
        candidate_name = f"{sector_names[0]}联合领域候选"
    missing_items = sorted({
        _text(item)
        for snapshot in snapshots
        for item in (snapshot.get("missing_items") or []) + (_attribution(snapshot).get("missing_items") or [])
        if _text(item)
    })
    if not evidence:
        missing_items.append("joint_candidate_cause_evidence_insufficient")
    if not domain_matches:
        missing_items.append("joint_candidate_existing_domain_mapping_missing")
    missing_items = sorted(set(missing_items))
    source_token = f"group-{hashlib.sha256('|'.join(sorted(snapshot_ids)).encode('utf-8')).hexdigest()[:24]}"
    candidate_id = f"mdc-{hashlib.sha256(f'{source_token}|{candidate_type}|{JOINT_CANDIDATE_RULE_VERSION}'.encode('utf-8')).hexdigest()[:24]}"
    domain_ids = sorted({_text(item.get("domain_id")) for item in domain_matches if _text(item.get("domain_id"))})
    domain_id = domain_ids[0] if len(domain_ids) == 1 else None
    eligible = not blocking_reasons
    trigger_date = sorted(dates)[0] if dates else ""
    source_sectors = [
        {
            "snapshot_id": _text(snapshot.get("snapshot_id")),
            "sector_id": snapshot.get("sector_id"),
            "sector_type": snapshot.get("sector_type"),
            "sector_code": snapshot.get("sector_code"),
            "sector_name": snapshot.get("sector_name"),
            "sector_source_id": snapshot.get("sector_source_id") or (snapshot.get("components") or {}).get("sector_source_id"),
            "anomaly_score": snapshot.get("anomaly_score"),
            "capital_score": snapshot.get("capital_score"),
            "cause_confidence": snapshot.get("cause_confidence"),
            "quality_status": snapshot.get("quality_status"),
        }
        for snapshot in snapshots
    ]
    chain_bundle = build_candidate_chain(
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        trigger_date=trigger_date,
        source_sectors=source_sectors,
        domain_matches=domain_matches,
        related_stock_codes=related_codes,
    )
    chain_refs = chain_bundle["chain_generation"]["source_refs"]
    candidate = {
        "schema_version": "market_discovery_candidate_v1",
        "candidate_mode": "joint",
        "candidate_type": candidate_type,
        "candidate_name": candidate_name,
        "trigger_date": trigger_date,
        "source_snapshot_ids": sorted(snapshot_ids),
        "source_sectors": source_sectors,
        "domain_matches": domain_matches,
        "related_stock_codes": related_codes,
        "stock_intersection_codes": stock_intersection,
        "target_member_count": target_member_count,
        "scores": {
            **scores,
            "joint_input": {
                "source_snapshot_count": len(snapshots),
                "sector_breadth": sector_breadth,
                "mapped_domain_count": mapped_domain_count,
                "mapped_node_count": mapped_node_count,
                "related_stock_count": len(related_codes),
                "stock_intersection_count": len(stock_intersection),
                "evidence_count": len(evidence),
            },
        },
        "diffusion_view": _joint_diffusion_view(snapshots, domain_matches, related_codes),
        "unknowns": missing_items,
        **chain_bundle,
    }
    return {
        "candidate_id": candidate_id,
        "candidate_type": candidate_type,
        "candidate_name": candidate_name,
        "trigger_date": trigger_date,
        "sector_id": source_token,
        "sector_type": "joint",
        "sector_code": source_token,
        "domain_id": domain_id,
        "status": "draft" if eligible else "blocked",
        "candidate_version": 1,
        "candidate_score": scores["candidate_score"]["score"],
        "diffusion_score": scores["diffusion_score"]["score"],
        "preheat_score": None,
        "source_snapshot_id": source_token,
        "source_snapshot_ids": sorted(snapshot_ids),
        "candidate": candidate,
        "evidence": {
            "source_refs": _unique_items(
                [
                    source
                    for snapshot in snapshots
                    for source in ((snapshot.get("evidence") or {}).get("source_refs") or [])
                ] + chain_refs,
                ("table", "method", "selection_rule"),
            ),
            "attribution_evidence": evidence,
            "future_data_used": False,
        },
        "validation": {
            "status": "pending_review" if eligible else "blocked",
            "eligible": eligible,
            "blocking_reasons": blocking_reasons,
            "missing_items": missing_items,
            "candidate_rule_version": JOINT_CANDIDATE_RULE_VERSION,
            "diffusion_rule_version": DIFFUSION_RULE_VERSION,
            "preheat_status": "deferred_until_time_series",
            "source_snapshot_count": len(snapshots),
            "chain_generation_rule_version": chain_bundle["chain_generation"]["rule_version"],
            "formal_readiness": chain_bundle["formal_readiness"],
        },
        "chain_generation": chain_bundle["chain_generation"],
        "formal_readiness": chain_bundle["formal_readiness"],
        "missing_items": missing_items,
        "blocking_reasons": blocking_reasons,
        "future_data_used": False,
        "writes_performed": False,
    }


def create_candidate_from_snapshots(snapshot_ids: list[str]) -> dict[str, Any]:
    normalized_ids = [_text(snapshot_id) for snapshot_id in snapshot_ids if _text(snapshot_id)]
    if len(normalized_ids) < 2:
        raise ValueError("联合候选至少需要选择两条异动快照")
    snapshots: list[dict[str, Any]] = []
    for snapshot_id in normalized_ids:
        snapshot = get_sector_anomaly_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError(f"source anomaly snapshot not found: {snapshot_id}")
        snapshots.append(snapshot)
    draft = calculate_joint_candidate_draft(snapshots)
    if draft.get("status") != "draft":
        return draft
    write_result = persist_candidate_draft(draft)
    draft["writes_performed"] = True
    draft["write_action"] = write_result["write_action"]
    return draft


def _decode_row(row: Any) -> dict[str, Any]:
    result = dict(row)
    for field, fallback in (("source_snapshot_ids_json", []), ("candidate_json", {}), ("evidence_json", {}), ("validation_json", {})):
        try:
            result[field.removesuffix("_json")] = json.loads(result.pop(field) or "")
        except (TypeError, json.JSONDecodeError):
            result[field.removesuffix("_json")] = fallback
    result["future_data_used"] = bool(result.get("future_data_used"))
    return result


def list_candidate_drafts(*, trigger_date: str | None = None, status: str = "all", limit: int = 100) -> dict[str, Any]:
    selected_date = _normalize_date(trigger_date) if trigger_date else None
    allowed_statuses = {"all", "draft", "blocked", "in_review", "approved", "rejected", "merged"}
    if status not in allowed_statuses:
        raise ValueError(f"Unsupported candidate status: {status}")
    clauses: list[str] = []
    params: list[Any] = []
    if selected_date:
        clauses.append("trigger_date=?")
        params.append(selected_date)
    if status != "all":
        clauses.append("status=?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit), 500))
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM market_discovery_candidate_v2 {where} ORDER BY candidate_score IS NULL, candidate_score DESC, updated_at DESC LIMIT ?",
            [*params, safe_limit],
        ).fetchall()
    finally:
        conn.close()
    return {"trigger_date": selected_date, "status": status, "count": len(rows), "candidates": [_decode_row(row) for row in rows]}


def get_candidate_draft(candidate_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM market_discovery_candidate_v2 WHERE candidate_id=?", (_text(candidate_id),)).fetchone()
    finally:
        conn.close()
    return _decode_row(row) if row else None


def create_candidate_from_qdc_boards(
    *,
    trade_date: str,
    board_codes: list[str],
    note: str | None = None,
    store_path: str | None = None,
) -> dict[str, Any]:
    """Create a reverse-discovery candidate draft directly from 1-3 QDC Eastmoney boards (zero Choice dependency)."""
    from app.platform_data.query_facade import get_board_observations, get_qdc_sector_rotation

    trigger_date = _normalize_date(trade_date)
    cleaned_codes: list[str] = []
    for raw in board_codes:
        code = _text(raw).upper()
        if code and code not in cleaned_codes:
            cleaned_codes.append(code)
    if not cleaned_codes:
        raise ValueError("At least one Eastmoney board_code is required")
    if len(cleaned_codes) > 3:
        raise ValueError("At most 3 Eastmoney boards can be merged into one candidate")

    rotation = get_qdc_sector_rotation(
        trade_date=trigger_date,
        sector_type="all",
        limit=1500,
        store_path=store_path,
    )
    rotation_by_code = {item["board_code"]: item for item in (rotation.get("items") or [])}

    board_entries: list[dict[str, Any]] = []
    related_codes: list[str] = []
    seen_stocks: set[str] = set()
    for code in cleaned_codes:
        obs_list = get_board_observations(
            trigger_date,
            system="eastmoney",
            board_code=code,
            include_members=True,
            store_path=store_path,
        )
        obs = obs_list[0] if obs_list else None
        rot = rotation_by_code.get(code)
        if obs is None and rot is None:
            raise ValueError(f"Eastmoney board not found on {trigger_date}: {code}")
        name = _text((rot or {}).get("name")) or _text((obs or {}).get("name")) or code
        classification = _text((rot or {}).get("classification")) or _text((obs or {}).get("classification")) or "concept"
        cls_lower = classification.lower()
        sector_type = "industry" if ("industry" in cls_lower or "行业" in cls_lower) else "concept"
        board_entries.append(
            {
                "board_code": code,
                "name": name,
                "sector_type": sector_type,
                "classification": classification,
                "ret_1d": (rot or {}).get("ret_1d"),
                "ret_5d": (rot or {}).get("ret_5d"),
                "advance_ratio_pct": (rot or {}).get("advance_ratio_pct"),
                "main_net_amount_1d": (rot or {}).get("main_net_amount_1d"),
                "observed_member_count": (rot or {}).get("observed_member_count")
                if rot is not None
                else ((obs or {}).get("observed_member_count") or 0),
                "top_leaders": (rot or {}).get("top_leaders") or [],
            }
        )
        for leader in (rot or {}).get("top_leaders") or []:
            sym = _text(leader.get("symbol"))
            if sym and sym not in seen_stocks:
                seen_stocks.add(sym)
                related_codes.append(sym)
        for mem in ((obs or {}).get("members") or [])[:25]:
            sym = _text(mem)
            if sym and sym not in seen_stocks:
                seen_stocks.add(sym)
                related_codes.append(sym)
            if len(related_codes) >= 30:
                break

    primary = board_entries[0]
    is_joint = len(board_entries) > 1
    candidate_type = "candidate_chain" if is_joint else "candidate_theme"
    joined_names = " + ".join(entry["name"] for entry in board_entries)
    candidate_name = f"{joined_names} 联合候选" if is_joint else f"{joined_names}（东财）"

    source_snapshot_ids = [f"qdc-em:{trigger_date}:{entry['board_code']}" for entry in board_entries]
    key_material = f"qdc-em|{trigger_date}|{','.join(cleaned_codes)}|{candidate_type}|{CANDIDATE_RULE_VERSION}"
    candidate_id = f"mdc-{hashlib.sha256(key_material.encode('utf-8')).hexdigest()[:24]}"

    ret1_vals = [float(e["ret_1d"]) for e in board_entries if e.get("ret_1d") is not None]
    adv_vals = [float(e["advance_ratio_pct"]) for e in board_entries if e.get("advance_ratio_pct") is not None]
    avg_ret1 = sum(ret1_vals) / len(ret1_vals) if ret1_vals else None
    avg_adv = sum(adv_vals) / len(adv_vals) if adv_vals else None

    if avg_ret1 is not None or avg_adv is not None:
        base_score = 55.0 + (max(-5.0, min(10.0, avg_ret1 or 0.0)) * 3.0) + (((avg_adv or 50.0) - 50.0) * 0.2)
        candidate_score: float | None = round(max(45.0, min(95.0, base_score)), 2)
    else:
        candidate_score = None
    diffusion_score = round(avg_adv, 2) if avg_adv is not None else None

    source_sectors = [
        {
            "snapshot_id": f"qdc-em:{trigger_date}:{entry['board_code']}",
            "sector_id": f"eastmoney:{entry['board_code']}",
            "sector_type": entry["sector_type"],
            "sector_code": entry["board_code"],
            "sector_name": entry["name"],
            "sector_source_id": "eastmoney",
            "anomaly_score": candidate_score,
            "capital_score": None,
            "ret_1d": entry["ret_1d"],
            "ret_5d": entry["ret_5d"],
            "main_net_amount_1d": entry["main_net_amount_1d"],
            "observed_member_count": entry["observed_member_count"],
            "expected_member_count": None,
        }
        for entry in board_entries
    ]

    chain_bundle = build_candidate_chain(
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        trigger_date=trigger_date,
        source_sectors=source_sectors,
        domain_matches=[],
        related_stock_codes=related_codes[:30],
    )
    chain_refs = chain_bundle["chain_generation"]["source_refs"]

    missing_items = ["expected_member_count_unknown_adr02"]
    if not related_codes:
        missing_items.append("observed_member_stocks_empty")

    draft: dict[str, Any] = {
        "candidate_id": candidate_id,
        "candidate_type": candidate_type,
        "candidate_name": candidate_name,
        "trigger_date": trigger_date,
        "sector_id": f"eastmoney:{primary['board_code']}",
        "sector_type": primary["sector_type"],
        "sector_code": primary["board_code"],
        "sector_source_id": "eastmoney",
        "domain_id": None,
        "status": "draft",
        "candidate_version": 1,
        "candidate_score": candidate_score,
        "diffusion_score": diffusion_score,
        "preheat_score": None,
        "source_snapshot_id": source_snapshot_ids[0],
        "source_snapshot_ids": source_snapshot_ids,
        "candidate": {
            "schema_version": "market_discovery_candidate_v1",
            "candidate_mode": "joint" if is_joint else "single",
            "candidate_type": candidate_type,
            "candidate_name": candidate_name,
            "trigger_date": trigger_date,
            "source_sector": source_sectors[0],
            "source_sectors": source_sectors,
            "source_snapshot_ids": source_snapshot_ids,
            "domain_matches": [],
            "related_stock_codes": related_codes[:30],
            "user_note": _text(note) or None,
            "scores": {
                "candidate_score": {"score": candidate_score, "method": "qdc_eastmoney_rotation_v1"},
                "diffusion_score": {"score": diffusion_score, "method": "observed_member_advance_ratio"},
                "preheat_score": None,
                "preheat_status": "not_applicable",
            },
            "unknowns": missing_items,
            **chain_bundle,
        },
        "evidence": {
            "source_refs": _unique_items(
                [
                    {
                        "table": "qdc_market.board_daily",
                        "method": "read_only_qdc_eastmoney_rotation",
                        "selection_rule": f"trade_day={trigger_date},boards={','.join(cleaned_codes)}",
                    },
                    *chain_refs,
                ],
                ("table", "method", "selection_rule"),
            ),
            "attribution_evidence": [],
            "future_data_used": False,
        },
        "validation": {
            "status": "pending_review",
            "eligible": True,
            "blocking_reasons": [],
            "missing_items": missing_items,
            "candidate_rule_version": CANDIDATE_RULE_VERSION,
            "diffusion_rule_version": DIFFUSION_RULE_VERSION,
            "preheat_status": "not_applicable",
            "chain_generation_rule_version": chain_bundle["chain_generation"]["rule_version"],
            "formal_readiness": chain_bundle["formal_readiness"],
        },
        "chain_generation": chain_bundle["chain_generation"],
        "formal_readiness": chain_bundle["formal_readiness"],
        "missing_items": missing_items,
        "blocking_reasons": [],
        "future_data_used": False,
        "writes_performed": False,
    }
    write_result = persist_candidate_draft(draft)
    draft["writes_performed"] = True
    draft["write_action"] = write_result["write_action"]
    return draft
