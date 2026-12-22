"""Edge role classification (heuristic & LLM) and read-only quantitative diffusion matrix (SOP 19 K1).

Guarantees:
1. ``classify_network_edges(mode='llm')`` requires explicit ``confirm_paid_llm=True`` (otherwise raises ``PermissionError``).
2. ``mode='heuristic'`` and ``build_diffusion_matrix()`` strictly incur ``llm_calls == 0``.
3. Read-only operations never mutate ``matching_network_snapshot_v2``; write mode republishes via ``publish_network``.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from app.db.connection import get_conn
from app.domains.catalog import (
    flatten_chain_nodes,
    get_stock_exposure,
    list_domains,
    load_domain_chain,
    normalize_stock_weights,
)
from app.llm.prompts import get_prompt_contract
from app.llm.runtime import load_shared_router
from app.llm.slot_health import record_task_result_slot_status
from app.object_graph.models import StrictModel
from app.object_graph.network import NetworkEdge, NetworkNode, NetworkPublication, publish_network, read_network
from app.object_graph.repository import json_value

EDGE_ROLE_CONTRACT = "object_edge_role_classify_v1"
DEFAULT_LLM_BATCH_SIZE = 15

RoleType = Literal["demand_pull", "cost_input", "substitute", "bottleneck", "company_exposure", "other"]
Polarity = Literal[-1, 0, 1]
LagType = Literal["intraday_theme", "short_1_5d", "fundamental_quarter"]

_SUBSTITUTE_MARKERS = ("替代", "取代", "切换", "抢占", "淘汰", "颠覆", "replace", "substitut", "displace")
_COST_INPUT_MARKERS = ("成本", "涨价", "原材料", "挤压", "毛利", "上游材料", "耗材", "原材料价格", "cost", "margin", "raw material")
_BOTTLENECK_MARKERS = ("瓶颈", "紧缺", "缺口", "卡点", "产能受限", "良率", "壁垒", "配套", "制约", "shortage", "bottleneck", "constraint")
_DEMAND_PULL_MARKERS = ("需求", "拉动", "放量", "出货", "渗透", "订单", "驱动", "带动", "扩产", "资本开支", "capex", "demand", "pull", "shipment")


class EdgeRoleItem(StrictModel):
    edge_id: str = Field(min_length=1, max_length=200)
    role_type: RoleType
    polarity: Polarity
    lag: LagType


class EdgeRoleBatchAnswer(StrictModel):
    classifications: list[EdgeRoleItem] = Field(max_length=500)


def classify_edge_heuristic(edge: dict[str, Any]) -> dict[str, Any]:
    """Deterministic zero-LLM baseline classifier for a business relation edge."""
    kind = str(edge.get("kind") or "").strip().lower()
    if kind == "company":
        return {
            "role_type": "company_exposure",
            "polarity": 1,
            "lag": "short_1_5d",
        }
    text = f"{edge.get('mechanism') or ''} {edge.get('condition') or ''}".lower()
    if any(m in text for m in _SUBSTITUTE_MARKERS):
        return {"role_type": "substitute", "polarity": -1, "lag": "fundamental_quarter"}
    if any(m in text for m in _COST_INPUT_MARKERS):
        return {"role_type": "cost_input", "polarity": -1, "lag": "fundamental_quarter"}
    if any(m in text for m in _BOTTLENECK_MARKERS):
        return {"role_type": "bottleneck", "polarity": 1, "lag": "short_1_5d"}
    if any(m in text for m in _DEMAND_PULL_MARKERS):
        return {"role_type": "demand_pull", "polarity": 1, "lag": "short_1_5d"}
    return {"role_type": "other", "polarity": 0, "lag": "short_1_5d"}


def _classify_batch_llm(batch_edges: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int, str | None]:
    contract = get_prompt_contract(EDGE_ROLE_CONTRACT)
    Task, build_router, _ = load_shared_router()
    packet = {
        "request_id": uuid4().hex,
        "edges": [
            {
                "edge_id": str(e["id"]),
                "source": str(e["source"]),
                "target": str(e["target"]),
                "kind": str(e["kind"]),
                "mechanism": str(e.get("mechanism") or ""),
                "condition": str(e.get("condition") or ""),
            }
            for e in batch_edges
        ],
    }
    response = build_router().run_task(
        Task(
            task_type=EDGE_ROLE_CONTRACT,
            domain_id="__system__",
            messages=[
                {"role": "system", "content": contract.system_prompt},
                {"role": "user", "content": json_value(packet)},
            ],
            temperature=contract.model.get("temperature", 0),
            max_tokens=contract.model.get("max_tokens", 8192),
            prompt_version=contract.prompt_version,
            schema_version=contract.schema_version,
            metadata={"surface": "object_edge_role_classify", "response_format": {"type": "json_object"}},
        )
    )
    record_task_result_slot_status(response, default_provider="deepseek")
    if response.get("status") != "success":
        return {}, 1, str(response.get("error_category") or "provider_error")
    raw = str(response.get("content") or "").strip()
    fenced = re.fullmatch(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*", raw, flags=re.DOTALL | re.IGNORECASE)
    body = fenced.group(1) if fenced else raw
    try:
        parsed = EdgeRoleBatchAnswer.model_validate_json(body)
    except Exception as exc:
        return {}, 1, f"invalid_role_json: {exc}"
    valid_ids = {str(e["id"]) for e in batch_edges}
    mapped: dict[str, dict[str, Any]] = {}
    for item in parsed.classifications:
        if item.edge_id in valid_ids:
            mapped[item.edge_id] = {
                "role_type": item.role_type,
                "polarity": item.polarity,
                "lag": item.lag,
            }
    return mapped, 1, None


def classify_network_edges(
    *,
    mode: Literal["heuristic", "llm"] = "heuristic",
    confirm_paid_llm: bool = False,
    dry_run: bool = True,
    only_unclassified: bool = True,
    batch_size: int = DEFAULT_LLM_BATCH_SIZE,
) -> dict[str, Any]:
    """Classify published network edges into structured role_type / polarity / lag."""
    if mode == "llm" and not confirm_paid_llm:
        raise PermissionError("付费 LLM 确认闸门未开启：mode='llm' 必须显式传入 confirm_paid_llm=true（当前 llm_calls=0）。")

    conn = get_conn()
    try:
        snapshot = read_network(conn)
        raw_edges: list[dict[str, Any]] = [dict(e) for e in (snapshot.get("graph") or {}).get("edges") or []]
        raw_nodes: list[dict[str, Any]] = [dict(n) for n in (snapshot.get("graph") or {}).get("profiles") or []]
        target_edges = [
            e for e in raw_edges
            if (not only_unclassified) or (e.get("role_type") is None)
        ]

        classifications: dict[str, dict[str, Any]] = {}
        llm_calls = 0
        errors: list[str] = []

        if mode == "heuristic":
            for edge in target_edges:
                classifications[str(edge["id"])] = classify_edge_heuristic(edge)
        else:
            from concurrent.futures import ThreadPoolExecutor

            step = max(1, min(int(batch_size), 50))
            llm_batches = [target_edges[idx : idx + step] for idx in range(0, len(target_edges), step)]
            worker_count = max(1, min(16, len(llm_batches))) if llm_batches else 1
            if worker_count <= 1:
                batch_outcomes = [_classify_batch_llm(b) for b in llm_batches]
            else:
                with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix='edge-role') as pool:
                    batch_outcomes = list(pool.map(_classify_batch_llm, llm_batches))
            for mapped, calls, err in batch_outcomes:
                llm_calls += calls
                if err:
                    errors.append(err)
                classifications.update(mapped)

        updated_edges: list[dict[str, Any]] = []
        changed_count = 0
        for edge in raw_edges:
            eid = str(edge["id"])
            cls = classifications.get(eid)
            if cls is not None:
                before = (edge.get("role_type"), edge.get("polarity"), edge.get("lag"))
                after = (cls["role_type"], cls["polarity"], cls["lag"])
                if before != after:
                    changed_count += 1
                edge = {**edge, **cls}
            updated_edges.append(edge)

        published = False
        new_revision = snapshot.get("revision")
        new_network_id = snapshot.get("network_id")

        if (not dry_run) and changed_count > 0 and not errors:
            pub_res = publish_network(
                conn,
                NetworkPublication(
                    expected_network_id=snapshot["network_id"],
                    nodes=[NetworkNode.model_validate(n) for n in raw_nodes],
                    edges=[NetworkEdge.model_validate(e) for e in updated_edges],
                    expected_profile_versions=snapshot.get("profile_versions"),
                    expected_bindings=snapshot.get("bindings"),
                ),
            )
            published = bool(pub_res.get("created"))
            new_revision = pub_res["snapshot"]["revision"]
            new_network_id = pub_res["snapshot"]["network_id"]

        role_distribution: dict[str, int] = {}
        for edge in updated_edges:
            rt = str(edge.get("role_type") or "unclassified")
            role_distribution[rt] = role_distribution.get(rt, 0) + 1

        return {
            "mode": mode,
            "dry_run": bool(dry_run),
            "only_unclassified": bool(only_unclassified),
            "network_id": new_network_id,
            "revision": new_revision,
            "published": published,
            "total_edges": len(raw_edges),
            "target_edges": len(target_edges),
            "classified_count": len(classifications),
            "changed_count": changed_count,
            "role_distribution": role_distribution,
            "sample_classifications": [
                {"edge_id": eid, **val} for eid, val in list(classifications.items())[:25]
            ],
            "errors": errors,
            "llm_calls": llm_calls,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    finally:
        conn.close()


def _safe_load_latest_snapshot(conn: Any) -> dict[str, Any] | None:
    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='matching_network_snapshot_v2'"
    ).fetchone()
    if not has_tbl:
        return None
    try:
        return read_network(conn)
    except (LookupError, ValueError):
        row = conn.execute(
            "SELECT revision, network_id, payload_json, created_at FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        return {
            "network_id": str(row["network_id"]),
            "revision": int(row["revision"]),
            "created_at": str(row["created_at"] or ""),
            **payload,
        }


def build_diffusion_matrix(
    *,
    domain_id: str | None = None,
    min_exposure_weight: float | None = None,
) -> dict[str, Any]:
    """Read-only standardized propagation graph & company purity matrix for Quant Studio (llm_calls == 0)."""
    domain_filter = str(domain_id or "").strip() or None
    weight_floor = float(min_exposure_weight) if min_exposure_weight is not None else None

    conn = get_conn()
    try:
        snapshot = _safe_load_latest_snapshot(conn)
        has_obj = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='standard_object_v2'"
        ).fetchone()
        obj_meta: dict[str, dict[str, Any]] = {}
        if has_obj:
            for row in conn.execute("SELECT object_id, kind, name, identity_json FROM standard_object_v2").fetchall():
                try:
                    ident = json.loads(row["identity_json"] or "{}")
                except json.JSONDecodeError:
                    ident = {}
                obj_meta[str(row["object_id"])] = {
                    "object_id": str(row["object_id"]),
                    "kind": str(row["kind"]),
                    "name": str(row["name"]),
                    "identity": ident if isinstance(ident, dict) else {},
                }

        has_bind = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_node_binding_v2'"
        ).fetchone()
        bindings_by_domain_node: dict[tuple[str, str], str] = {}
        domains_by_object: dict[str, set[str]] = {}
        if has_bind:
            for row in conn.execute(
                "SELECT domain_id, node_id, object_id FROM domain_node_binding_v2 WHERE ended_at IS NULL"
            ).fetchall():
                did = str(row["domain_id"])
                nid = str(row["node_id"])
                oid = str(row["object_id"])
                bindings_by_domain_node[(did, nid)] = oid
                domains_by_object.setdefault(oid, set()).add(did)
    finally:
        conn.close()

    # Collect company exposures from domain chain JSONs (with purity weights)
    target_domains = [domain_filter] if domain_filter else [str(d["domain_id"]) for d in list_domains() if d.get("domain_id")]
    company_exposures: list[dict[str, Any]] = []
    for did in target_domains:
        try:
            chain = load_domain_chain(did)
        except (FileNotFoundError, ValueError):
            continue
        for node in flatten_chain_nodes(chain):
            nid = str(node.get("node_id") or "")
            raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
            weights = normalize_stock_weights(node.get("stock_weights") or raw_node.get("stock_weights"))
            tickers = [str(c).strip() for c in (node.get("a_share_tickers") or []) if str(c).strip()]
            names = [str(n).strip() for n in (node.get("a_share_names") or [])]
            bound_oid = bindings_by_domain_node.get((did, nid))
            for idx, code6 in enumerate(tickers):
                exp = get_stock_exposure(weights, code6)
                if weight_floor is not None and exp["weight"] < weight_floor:
                    continue
                company_exposures.append(
                    {
                        "domain_id": did,
                        "node_id": nid,
                        "node_name": str(node.get("name") or nid),
                        "object_id": bound_oid,
                        "code6": code6,
                        "stock_name": names[idx] if idx < len(names) else "",
                        "exposure_weight": exp["weight"],
                        "exposure_tier": exp["tier"],
                    }
                )

    graph = (snapshot or {}).get("graph") or {}
    raw_nodes = graph.get("profiles") or []
    raw_edges = graph.get("edges") or []

    allowed_object_ids: set[str] | None = None
    if domain_filter:
        seed_oids = {oid for oid, dids in domains_by_object.items() if domain_filter in dids}
        # Include 1-hop neighbors of domain-bound objects so company terminals & upstream/downstream stay connected
        neighbor_oids = set(seed_oids)
        for edge in raw_edges:
            src, tgt = str(edge.get("source") or ""), str(edge.get("target") or "")
            if src in seed_oids or tgt in seed_oids:
                neighbor_oids.add(src)
                neighbor_oids.add(tgt)
        allowed_object_ids = neighbor_oids

    out_nodes: list[dict[str, Any]] = []
    for n in raw_nodes:
        oid = str(n.get("id") or "")
        if allowed_object_ids is not None and oid not in allowed_object_ids:
            continue
        meta = obj_meta.get(oid, {})
        out_nodes.append(
            {
                "object_id": oid,
                "name": meta.get("name", oid),
                "kind": meta.get("kind", "unknown"),
                "terminal": bool(n.get("terminal")),
                "domain_ids": sorted(domains_by_object.get(oid, set())),
            }
        )

    included_node_ids = {n["object_id"] for n in out_nodes}
    out_edges: list[dict[str, Any]] = []
    classified_edges = 0
    for e in raw_edges:
        src, tgt = str(e.get("source") or ""), str(e.get("target") or "")
        if allowed_object_ids is not None and (src not in included_node_ids or tgt not in included_node_ids):
            continue
        rt = e.get("role_type")
        if rt is not None:
            classified_edges += 1
        out_edges.append(
            {
                "edge_id": str(e.get("id") or ""),
                "source": src,
                "target": tgt,
                "kind": str(e.get("kind") or ""),
                "role_type": rt,
                "polarity": e.get("polarity"),
                "lag": e.get("lag"),
                "mechanism": str(e.get("mechanism") or ""),
                "condition": str(e.get("condition") or ""),
            }
        )

    return {
        "network_id": snapshot.get("network_id") if snapshot else None,
        "network_revision": snapshot.get("revision") if snapshot else None,
        "domain_id": domain_filter,
        "min_exposure_weight": weight_floor,
        "nodes": out_nodes,
        "edges": out_edges,
        "company_exposures": company_exposures,
        "summary": {
            "node_count": len(out_nodes),
            "edge_count": len(out_edges),
            "classified_edge_count": classified_edges,
            "unclassified_edge_count": len(out_edges) - classified_edges,
            "company_exposure_count": len(company_exposures),
            "unique_stock_count": len({item["code6"] for item in company_exposures}),
        },
        "llm_calls": 0,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


__all__ = [
    "EDGE_ROLE_CONTRACT",
    "build_diffusion_matrix",
    "classify_edge_heuristic",
    "classify_network_edges",
]
