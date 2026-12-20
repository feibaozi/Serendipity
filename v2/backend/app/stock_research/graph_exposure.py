"""Read-only M2 chain purity exposure and rev=4 1-hop transmission neighbor service (SOP 21 R1).

Scans ``config/chains/*.json`` (with ``stock_weights`` purity metadata) and the latest
published ``matching_network_snapshot_v2`` (``rev=4`` structured edge roles) strictly
read-only with ``llm_calls == 0`` and ``formal_score_impact == False``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, get_project_root
from app.domains.catalog import (
    flatten_chain_nodes,
    get_stock_exposure,
    list_domains,
    load_domain_chain,
    normalize_stock_weights,
)
from app.object_graph.catalog_service import _load_latest_cards, _safe_read_network, _table_exists
from app.object_graph.repository import object_row

_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: str) -> str:
    cleaned = str(raw or "").strip().upper()
    if not re.fullmatch(r"\d{6}(?:\.(SH|SZ|BJ|XSHG|XSHE|XBSE))?", cleaned):
        match = _CODE6_RE.search(cleaned)
        if not match or len(cleaned) > 16:
            raise ValueError("stock_code must be an explicit 6-digit A-share security code")
        return match.group(1)
    return cleaned.split(".", 1)[0]


def _json_load(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default


def _scan_chain_exposures(code6: str) -> list[dict[str, Any]]:
    """Scan all configured domains and config/chains/*.json for a stock's purity exposures."""
    exposures: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    visited_chain_paths: set[str] = set()

    def _collect_from_chain(domain_id: str, domain_name: str, chain: dict[str, Any]) -> None:
        cpath = str(chain.get("chain_path") or "")
        if cpath:
            visited_chain_paths.add(str(Path(cpath).resolve()))
        for node in flatten_chain_nodes(chain):
            raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
            explicit_tickers = list(raw_node.get("a_share_tickers") or [])
            mapping_source = str(node.get("mapping_source") or "explicit")
            tickers_to_check = explicit_tickers if explicit_tickers else (
                list(node.get("a_share_tickers") or []) if mapping_source == "explicit" else []
            )
            matched = False
            for raw_ticker in tickers_to_check:
                m = _CODE6_RE.search(str(raw_ticker or ""))
                if m and m.group(1) == code6:
                    matched = True
                    break
            if not matched:
                continue
            node_id = str(node.get("node_id") or "")
            key = (domain_id, node_id)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            weights = normalize_stock_weights(
                node.get("stock_weights") or raw_node.get("stock_weights")
            )
            exp = get_stock_exposure(weights, code6)
            exposures.append(
                {
                    "domain_id": domain_id,
                    "domain_name": domain_name,
                    "node_id": node_id,
                    "node_name": str(node.get("name") or node_id),
                    "layer": node.get("layer"),
                    "layer_name": node.get("layer_name"),
                    "exposure_weight": round(float(exp.get("weight", 1.0)), 4),
                    "exposure_tier": str(exp.get("tier") or "core"),
                    "basis": exp.get("basis"),
                    "bound_object_id": None,
                }
            )

    for dom in list_domains():
        domain_id = str(dom.get("domain_id") or "").strip()
        if not domain_id:
            continue
        domain_name = str(dom.get("name") or domain_id)
        try:
            chain = load_domain_chain(domain_id)
        except (FileNotFoundError, ValueError):
            continue
        _collect_from_chain(domain_id, domain_name, chain)

    # Also scan any standalone config/chains/*.json not already visited via domain YAML
    chains_dir = get_project_root() / "config" / "chains"
    if chains_dir.is_dir():
        for path in sorted(chains_dir.glob("*.json")):
            resolved = str(path.resolve())
            if resolved in visited_chain_paths:
                continue
            try:
                raw_chain = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(raw_chain, dict):
                continue
            raw_chain["chain_path"] = str(path)
            dom_id = str(raw_chain.get("chain_id") or path.stem)
            dom_name = str(raw_chain.get("chain_name") or dom_id)
            _collect_from_chain(dom_id, dom_name, raw_chain)

    exposures.sort(
        key=lambda item: (
            -float(item.get("exposure_weight") or 0.0),
            str(item.get("domain_id") or ""),
            str(item.get("node_id") or ""),
        )
    )
    return exposures


def _find_stock_standard_object(conn: Any, code6: str) -> dict[str, Any] | None:
    if not _table_exists(conn, "standard_object_v2"):
        return None
    rows = conn.execute(
        """
        SELECT * FROM standard_object_v2
        WHERE identity_json LIKE ? OR definition LIKE ? OR aliases_json LIKE ?
        ORDER BY CASE WHEN kind = 'organization' THEN 0 ELSE 1 END, updated_at DESC
        LIMIT 20
        """,
        (f"%{code6}%", f"%{code6}%", f"%{code6}%"),
    ).fetchall()
    for raw in rows:
        obj = object_row(raw)
        if not obj:
            continue
        identity = obj.get("identity") if isinstance(obj.get("identity"), dict) else {}
        reg_id = str(identity.get("registry_id") or identity.get("stock_code") or identity.get("code6") or "").strip()
        reg_code6 = _CODE6_RE.search(reg_id)
        if reg_code6 and reg_code6.group(1) == code6:
            return obj
        definition = str(obj.get("definition") or "")
        if re.search(rf"\b{code6}(?:\.(?:SH|SZ|BJ|XSHG|XSHE|XBSE))?\b", definition, re.IGNORECASE):
            return obj
        aliases = obj.get("aliases") if isinstance(obj.get("aliases"), list) else []
        if any(str(a).strip().split(".", 1)[0] == code6 for a in aliases):
            return obj
    return None


def _summarize_card(card: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(card, dict):
        return None
    parsed = card.get("parsed") if isinstance(card.get("parsed"), dict) else {}
    summary = (
        card.get("summary")
        or parsed.get("summary")
        or parsed.get("one_liner")
        or parsed.get("overview")
        or parsed.get("definition")
    )
    return {
        "card_key": card.get("card_key"),
        "profile_version": card.get("profile_version"),
        "contract_version": card.get("contract_version"),
        "summary": str(summary).strip() if summary else None,
        "core_keywords": list(parsed.get("keywords") or parsed.get("aliases") or [])[:12],
        "key_mechanisms": list(parsed.get("key_mechanisms") or parsed.get("mechanisms") or [])[:6],
        "updated_at": card.get("claimed_at") or card.get("created_at") or card.get("updated_at"),
    }


def get_stock_graph_exposure(symbol: str) -> dict[str, Any]:
    """Return a stock's M2 domain purity exposures, standard object card, and rev=4 1-hop neighbors."""
    code6 = _extract_code6(symbol)
    domain_exposures = _scan_chain_exposures(code6)

    standard_object: dict[str, Any] | None = None
    relation_neighbors: list[dict[str, Any]] = []
    network_id: str | None = None
    network_revision: int | None = None

    conn = get_conn()
    try:
        # Build binding lookups: (domain_id, node_id) -> object_id and object_id -> domains
        node_to_oid: dict[tuple[str, str], str] = {}
        oid_to_domains: dict[str, list[dict[str, str]]] = {}
        if _table_exists(conn, "domain_node_binding_v2"):
            for b in conn.execute(
                """
                SELECT object_id, domain_id, node_id
                FROM domain_node_binding_v2
                WHERE ended_at IS NULL
                ORDER BY domain_id ASC, node_id ASC
                """
            ).fetchall():
                oid = str(b["object_id"])
                did = str(b["domain_id"])
                nid = str(b["node_id"])
                node_to_oid[(did, nid)] = oid
                oid_to_domains.setdefault(oid, []).append({"domain_id": did, "node_id": nid})

        for exp in domain_exposures:
            exp["bound_object_id"] = node_to_oid.get((exp["domain_id"], exp["node_id"]))

        # Standard object lookup + card summary
        cards = _load_latest_cards(conn) if _table_exists(conn, "object_navigation_card_v2") else {}
        matched_obj = _find_stock_standard_object(conn, code6)
        if matched_obj is not None:
            oid = str(matched_obj["object_id"])
            standard_object = {
                "object_id": oid,
                "name": str(matched_obj.get("name") or ""),
                "kind": str(matched_obj.get("kind") or ""),
                "definition": str(matched_obj.get("definition") or ""),
                "aliases": list(matched_obj.get("aliases") or []),
                "identity": matched_obj.get("identity") or {},
                "card_summary": _summarize_card(cards.get(oid)),
            }

        # Read latest published network snapshot (rev=4) & extract 1-hop directed neighbors
        network = _safe_read_network(conn)
        if network:
            network_id = str(network.get("network_id") or "") or None
            rev_raw = network.get("revision")
            network_revision = int(rev_raw) if rev_raw is not None else None

            name_lookup: dict[str, dict[str, str]] = {}
            if _table_exists(conn, "standard_object_v2"):
                for r in conn.execute("SELECT object_id, name, kind FROM standard_object_v2").fetchall():
                    name_lookup[str(r["object_id"])] = {"name": str(r["name"]), "kind": str(r["kind"])}

            # Anchor objects: company object first (highest priority), then bound chain-node objects
            anchors: list[tuple[str, str, str | None, str | None]] = []
            seen_anchor_oids: set[str] = set()
            if standard_object is not None:
                c_oid = str(standard_object["object_id"])
                anchors.append((c_oid, "company_object", None, None))
                seen_anchor_oids.add(c_oid)
            for exp in domain_exposures:
                b_oid = exp.get("bound_object_id")
                if b_oid and b_oid not in seen_anchor_oids:
                    anchors.append((str(b_oid), "domain_node", exp["domain_id"], exp["node_id"]))
                    seen_anchor_oids.add(str(b_oid))

            company_oid = str(standard_object["object_id"]) if standard_object is not None else None
            edges = (network.get("graph") or {}).get("edges") or []
            seen_edge_ids: set[str] = set()
            for anchor_oid, hop_source, via_domain_id, via_node_id in anchors:
                for edge in edges:
                    src = str(edge.get("source") or "")
                    tgt = str(edge.get("target") or "")
                    if tgt == anchor_oid and src != anchor_oid:
                        direction = "upstream"
                        peer_oid = src
                    elif src == anchor_oid and tgt != anchor_oid:
                        direction = "downstream"
                        peer_oid = tgt
                    else:
                        continue
                    if hop_source == "domain_node" and company_oid and peer_oid == company_oid:
                        continue
                    edge_id = str(edge.get("id") or f"{src}->{tgt}")
                    if edge_id in seen_edge_ids:
                        continue
                    seen_edge_ids.add(edge_id)
                    peer_meta = name_lookup.get(peer_oid, {"name": peer_oid, "kind": "unknown"})
                    relation_neighbors.append(
                        {
                            "edge_id": edge_id,
                            "direction": direction,
                            "hop_source": hop_source,
                            "via_object_id": anchor_oid,
                            "via_domain_id": via_domain_id,
                            "via_node_id": via_node_id,
                            "object_id": peer_oid,
                            "name": peer_meta["name"],
                            "kind": peer_meta["kind"],
                            "peer_domains": oid_to_domains.get(peer_oid, []),
                            "relation_kind": str(edge.get("kind") or ""),
                            "role_type": edge.get("role_type"),
                            "polarity": edge.get("polarity"),
                            "lag": edge.get("lag"),
                            "mechanism": str(edge.get("mechanism") or ""),
                            "condition": str(edge.get("condition") or ""),
                        }
                    )
    finally:
        conn.close()

    return {
        "stock_code": code6,
        "network_id": network_id,
        "network_revision": network_revision,
        "domain_exposures": domain_exposures,
        "domain_exposure_count": len(domain_exposures),
        "standard_object": standard_object,
        "relation_neighbors": relation_neighbors,
        "relation_neighbor_count": len(relation_neighbors),
        "formal_score_impact": False,
        "llm_calls": 0,
    }


__all__ = ["get_stock_graph_exposure"]
