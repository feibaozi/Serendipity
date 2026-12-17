"""Read-only domain config raw reader, structured diff, and Eastmoney seed stocks (SOP 18 Package G1).

Guarantees:
1. Strictly read-only on disk configs, ``serendipity_app.sqlite``, and ``qdc_market.sqlite`` (``?mode=ro``).
2. Zero LLM calls (``llm_calls == 0``) and zero disk writes.
3. Explicit ADR-02 disclosure for Eastmoney boards (``expected_member_count=NULL, member_ranking_ready=False``).
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from app.db.connection import get_conn
from app.domains.catalog import (
    _chain_file_from_ref,
    _domain_file,
    flatten_chain_nodes,
    get_stock_exposure,
    load_domain_config,
    normalize_stock_weights,
)
from app.object_graph.service import domain_context, is_structural_group
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_store
from app.shared.graph.standards import normalize_chain_structure


def _draft_config_hash(domain_yaml: str, chain_json: str) -> str:
    payload = json.dumps(
        {"domain_yaml": str(domain_yaml or "").strip(), "chain_json": str(chain_json or "").strip()},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _extract_tree_layers(chain_dict: dict[str, Any]) -> list[dict[str, Any]]:
    normalized = normalize_chain_structure(chain_dict)
    layers_out: list[dict[str, Any]] = []
    for layer in normalized.get("layers") or []:
        if not isinstance(layer, dict):
            continue
        layer_nodes: list[dict[str, Any]] = []
        for raw_node in layer.get("nodes") or []:
            if not isinstance(raw_node, dict):
                continue
            node_copy = dict(raw_node)
            if "stock_weights" in node_copy:
                node_copy["stock_weights"] = normalize_stock_weights(node_copy.get("stock_weights"))
            layer_nodes.append(node_copy)
        layers_out.append(
            {
                "layer": int(layer.get("layer", 0)),
                "name": str(layer.get("name") or f"Layer {layer.get('layer', 0)}"),
                "nodes": layer_nodes,
            }
        )
    layers_out.sort(key=lambda item: item["layer"])
    return layers_out


def get_domain_config_raw(domain_id: str) -> dict[str, Any]:
    """Read-only loader returning raw YAML, raw chain JSON, parsed node tree & config_hash."""
    normalized_id = str(domain_id or "").strip()
    if not normalized_id:
        raise ValueError("domain_id is required")

    domain_path = _domain_file(normalized_id)
    if not domain_path.exists():
        raise FileNotFoundError(f"Domain config not found: {normalized_id}")

    domain_yaml = domain_path.read_text(encoding="utf-8")
    cfg = load_domain_config(normalized_id)
    chain_ref = ((cfg.get("chain") or {}).get("file")) or f"chains/{normalized_id}.json"
    chain_path = _chain_file_from_ref(chain_ref)
    if not chain_path.exists():
        raise FileNotFoundError(f"Chain config not found: {chain_ref}")

    chain_json = chain_path.read_text(encoding="utf-8")
    chain_obj = json.loads(chain_json)
    nodes, config_hash = domain_context(normalized_id)

    return {
        "domain_id": normalized_id,
        "domain_name": str(((cfg.get("domain") or {}).get("name")) or normalized_id),
        "config_hash": config_hash,
        "domain_yaml": domain_yaml,
        "chain_json": chain_json,
        "layers": _extract_tree_layers(chain_obj),
        "node_count": len(nodes),
        "llm_calls": 0,
    }


def _node_identity_signature(node: dict[str, Any]) -> dict[str, Any]:
    raw = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
    return {
        "name": str(node.get("name") or "").strip(),
        "layer": int(node.get("layer") or 0),
        "parent": node.get("parent"),
        "mapping_scope": str(node.get("mapping_scope") or raw.get("mapping_scope") or "").strip().lower(),
        "object_identity": raw.get("object_identity"),
    }


def _load_active_bindings_by_node(domain_id: str) -> dict[str, dict[str, Any]]:
    conn = get_conn()
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_node_binding_v2'"
        ).fetchone()
        if exists is None:
            return {}
        rows = conn.execute(
            """
            SELECT binding_id, node_id, object_id, config_hash
            FROM domain_node_binding_v2
            WHERE domain_id = ? AND ended_at IS NULL
            """,
            (domain_id,),
        ).fetchall()
        return {str(r["node_id"]): dict(r) for r in rows}
    finally:
        conn.close()


def diff_domain_config_draft(
    domain_id: str,
    domain_yaml: str,
    chain_json: str,
) -> dict[str, Any]:
    """Read-only structured diff between draft config and live disk config + active bindings."""
    normalized_id = str(domain_id or "").strip()
    if not normalized_id:
        raise ValueError("domain_id is required")

    try:
        yaml.safe_load(domain_yaml)
    except yaml.YAMLError as exc:
        raise ValueError(f"domain_yaml_invalid: {exc}") from exc
    try:
        draft_chain_obj = json.loads(chain_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"chain_json_invalid: {exc}") from exc
    if not isinstance(draft_chain_obj, dict):
        raise ValueError("chain_json_must_be_object")

    draft_nodes = flatten_chain_nodes(draft_chain_obj)
    draft_by_id = {str(n["node_id"]): n for n in draft_nodes if n.get("node_id")}

    is_new_domain = False
    current_config_hash: str | None = None
    current_yaml = ""
    current_by_id: dict[str, dict[str, Any]] = {}

    try:
        raw_live = get_domain_config_raw(normalized_id)
        current_config_hash = raw_live["config_hash"]
        current_yaml = raw_live["domain_yaml"]
        live_chain_obj = json.loads(raw_live["chain_json"])
        live_nodes = flatten_chain_nodes(live_chain_obj)
        current_by_id = {str(n["node_id"]): n for n in live_nodes if n.get("node_id")}
    except FileNotFoundError:
        is_new_domain = True

    active_bindings = _load_active_bindings_by_node(normalized_id)

    nodes_added: list[dict[str, Any]] = []
    nodes_removed: list[dict[str, Any]] = []
    nodes_modified: list[dict[str, Any]] = []
    stocks_added: list[dict[str, Any]] = []
    stocks_removed: list[dict[str, Any]] = []
    weight_changes: list[dict[str, Any]] = []

    reusable_bindings_count = 0
    incremental_objects_needed_count = 0
    structural_group_count = 0

    for nid, dnode in draft_by_id.items():
        d_raw = dnode.get("raw_node") if isinstance(dnode.get("raw_node"), dict) else {}
        is_structural = is_structural_group(d_raw.get("object_identity"))
        if is_structural:
            structural_group_count += 1

        d_tickers = set(str(c).strip() for c in (dnode.get("a_share_tickers") or []) if str(c).strip())
        d_weights = normalize_stock_weights(d_raw.get("stock_weights"))
        cnode = current_by_id.get(nid)
        if cnode is None:
            nodes_added.append(
                {
                    "node_id": nid,
                    "name": str(dnode.get("name") or nid),
                    "layer": int(dnode.get("layer") or 0),
                    "parent": dnode.get("parent"),
                    "stock_count": len(d_tickers),
                }
            )
            for code in sorted(d_tickers):
                stocks_added.append({"node_id": nid, "code6": code})
                if code in d_weights:
                    weight_changes.append(
                        {
                            "node_id": nid,
                            "code6": code,
                            "before_tier": None,
                            "before_weight": None,
                            "after_tier": d_weights[code]["tier"],
                            "after_weight": d_weights[code]["weight"],
                        }
                    )
            if not is_structural:
                incremental_objects_needed_count += 1
            continue

        c_raw = cnode.get("raw_node") if isinstance(cnode.get("raw_node"), dict) else {}
        c_weights = normalize_stock_weights(c_raw.get("stock_weights"))
        c_tickers = set(str(c).strip() for c in (cnode.get("a_share_tickers") or []) if str(c).strip())
        added_here = sorted(d_tickers - c_tickers)
        removed_here = sorted(c_tickers - d_tickers)
        for code in added_here:
            stocks_added.append({"node_id": nid, "code6": code})
        for code in removed_here:
            stocks_removed.append({"node_id": nid, "code6": code})

        node_weight_changed = False
        for code in sorted(d_tickers | c_tickers | set(d_weights) | set(c_weights)):
            before_exp = get_stock_exposure(c_weights, code) if (code in c_tickers or code in c_weights) else None
            after_exp = get_stock_exposure(d_weights, code) if (code in d_tickers or code in d_weights) else None
            if before_exp != after_exp:
                # Ignore pure stock add/remove when both sides are default core/1.0 unless explicit weight changed
                if before_exp is not None and after_exp is not None:
                    node_weight_changed = True
                    weight_changes.append(
                        {
                            "node_id": nid,
                            "code6": code,
                            "before_tier": before_exp["tier"],
                            "before_weight": before_exp["weight"],
                            "after_tier": after_exp["tier"],
                            "after_weight": after_exp["weight"],
                        }
                    )
                elif after_exp is not None and (after_exp["tier"] != "core" or after_exp["weight"] != 1.0):
                    node_weight_changed = True
                    weight_changes.append(
                        {
                            "node_id": nid,
                            "code6": code,
                            "before_tier": None,
                            "before_weight": None,
                            "after_tier": after_exp["tier"],
                            "after_weight": after_exp["weight"],
                        }
                    )
                elif before_exp is not None and (before_exp["tier"] != "core" or before_exp["weight"] != 1.0):
                    node_weight_changed = True
                    weight_changes.append(
                        {
                            "node_id": nid,
                            "code6": code,
                            "before_tier": before_exp["tier"],
                            "before_weight": before_exp["weight"],
                            "after_tier": None,
                            "after_weight": None,
                        }
                    )

        changed_fields: list[str] = []
        if str(dnode.get("name") or "") != str(cnode.get("name") or ""):
            changed_fields.append("name")
        if int(dnode.get("layer") or 0) != int(cnode.get("layer") or 0):
            changed_fields.append("layer")
        if dnode.get("parent") != cnode.get("parent"):
            changed_fields.append("parent")
        if str(dnode.get("description") or "") != str(cnode.get("description") or ""):
            changed_fields.append("description")
        if (dnode.get("supply_data") or {}) != (cnode.get("supply_data") or {}):
            changed_fields.append("supply_data")
        if added_here or removed_here:
            changed_fields.append("a_share_tickers")
        if node_weight_changed:
            changed_fields.append("stock_weights")

        identity_changed = _node_identity_signature(dnode) != _node_identity_signature(cnode)
        if identity_changed and "object_identity" not in changed_fields:
            changed_fields.append("object_identity")

        if changed_fields:
            nodes_modified.append(
                {
                    "node_id": nid,
                    "name": str(dnode.get("name") or nid),
                    "changed_fields": changed_fields,
                    "identity_changed": identity_changed,
                }
            )

        if not is_structural:
            if nid in active_bindings and not identity_changed:
                reusable_bindings_count += 1
            else:
                incremental_objects_needed_count += 1

    for nid, cnode in current_by_id.items():
        if nid not in draft_by_id:
            c_tickers = sorted(str(c).strip() for c in (cnode.get("a_share_tickers") or []) if str(c).strip())
            nodes_removed.append(
                {
                    "node_id": nid,
                    "name": str(cnode.get("name") or nid),
                    "layer": int(cnode.get("layer") or 0),
                    "stock_count": len(c_tickers),
                }
            )
            for code in c_tickers:
                stocks_removed.append({"node_id": nid, "code6": code})

    yaml_changed = is_new_domain or (str(domain_yaml).strip() != str(current_yaml).strip())
    draft_hash = _draft_config_hash(domain_yaml, chain_json)

    return {
        "domain_id": normalized_id,
        "is_new_domain": is_new_domain,
        "current_config_hash": current_config_hash,
        "draft_config_hash": draft_hash,
        "yaml_changed": yaml_changed,
        "config_changed": bool(yaml_changed or nodes_added or nodes_removed or nodes_modified),
        "summary": {
            "draft_node_count": len(draft_by_id),
            "current_node_count": len(current_by_id),
            "nodes_added_count": len(nodes_added),
            "nodes_removed_count": len(nodes_removed),
            "nodes_modified_count": len(nodes_modified),
            "stocks_added_count": len(stocks_added),
            "stocks_removed_count": len(stocks_removed),
            "weight_changes_count": len(weight_changes),
            "reusable_bindings_count": reusable_bindings_count,
            "incremental_objects_needed_count": incremental_objects_needed_count,
            "structural_group_count": structural_group_count,
        },
        "nodes_added": nodes_added,
        "nodes_removed": nodes_removed,
        "nodes_modified": nodes_modified,
        "stocks_added": stocks_added,
        "stocks_removed": stocks_removed,
        "weight_changes": weight_changes,
        "llm_calls": 0,
    }


def get_eastmoney_seed_stocks(
    board_codes: list[str],
    *,
    trade_date: str | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only observed members of 1-3 Eastmoney boards cross-verified with instrument_identity."""
    cleaned_codes = list(
        dict.fromkeys(str(c or "").strip().upper() for c in board_codes if str(c or "").strip())
    )
    if not cleaned_codes or len(cleaned_codes) > 3:
        raise ValueError("board_codes must contain between 1 and 3 Eastmoney board codes")
    requested_date = date.fromisoformat(str(trade_date).strip()[:10]).isoformat() if trade_date else None

    conn = connect_ro(_resolve_store(store_path))
    try:
        if requested_date:
            day_row = conn.execute(
                """
                SELECT MAX(trade_day) FROM board_member_set
                WHERE system = 'eastmoney' AND trade_day <= ?
                """,
                (requested_date,),
            ).fetchone()
        else:
            day_row = conn.execute(
                "SELECT MAX(trade_day) FROM board_member_set WHERE system = 'eastmoney'"
            ).fetchone()
        effective_board_day = str(day_row[0]) if day_row and day_row[0] else None

        boards_meta: list[dict[str, Any]] = []
        member_boards: dict[str, list[str]] = {}

        if effective_board_day:
            placeholders_b = ",".join("?" for _ in cleaned_codes)
            dir_rows = conn.execute(
                f"""
                SELECT board_code, name, classification, publication_id
                FROM board_directory
                WHERE system = 'eastmoney' AND trade_day = ? AND board_code IN ({placeholders_b})
                ORDER BY board_code ASC, publication_id DESC
                """,
                [effective_board_day, *cleaned_codes],
            ).fetchall()
            dir_map: dict[str, dict[str, Any]] = {}
            for r in dir_rows:
                bc = str(r["board_code"])
                if bc not in dir_map:
                    dir_map[bc] = {"name": r["name"], "classification": r["classification"]}

            mset_rows = conn.execute(
                f"""
                SELECT board_code, member_set_hash, observed_member_count, expected_member_count, publication_id
                FROM board_member_set
                WHERE system = 'eastmoney' AND trade_day = ? AND board_code IN ({placeholders_b})
                ORDER BY board_code ASC, publication_id DESC
                """,
                [effective_board_day, *cleaned_codes],
            ).fetchall()
            mset_map: dict[str, dict[str, Any]] = {}
            for r in mset_rows:
                bc = str(r["board_code"])
                if bc not in mset_map:
                    mset_map[bc] = dict(r)

            for bc in cleaned_codes:
                d_info = dir_map.get(bc) or {}
                m_info = mset_map.get(bc)
                members_here: list[str] = []
                if m_info:
                    members_here = [
                        str(r[0]).strip()
                        for r in conn.execute(
                            "SELECT member_code FROM board_member WHERE member_set_hash = ? ORDER BY member_code",
                            (m_info["member_set_hash"],),
                        ).fetchall()
                    ]
                    for mc in members_here:
                        code6 = mc.split(".", 1)[0].strip()
                        if len(code6) == 6 and code6.isdigit():
                            member_boards.setdefault(code6, []).append(bc)
                boards_meta.append(
                    {
                        "board_code": bc,
                        "name": d_info.get("name"),
                        "classification": d_info.get("classification"),
                        "trade_day": effective_board_day,
                        "observed_member_count": int(m_info["observed_member_count"]) if m_info else 0,
                        "expected_member_count": None,
                        "member_ranking_ready": False,
                    }
                )

        # Cross-verify against instrument_identity (A-share) and attach latest stock_daily
        candidate_codes = sorted(member_boards.keys())
        verified_stocks: list[dict[str, Any]] = []
        if candidate_codes:
            placeholders_c = ",".join("?" for _ in candidate_codes)
            id_rows = conn.execute(
                f"""
                SELECT code6, instrument_id, name, publication_id
                FROM instrument_identity
                WHERE code6 IN ({placeholders_c}) AND is_a_share = 1
                ORDER BY code6 ASC, publication_id DESC
                """,
                candidate_codes,
            ).fetchall()
            id_map: dict[str, dict[str, str]] = {}
            for r in id_rows:
                c6 = str(r["code6"])
                if c6 not in id_map:
                    id_map[c6] = {
                        "code6": c6,
                        "symbol": str(r["instrument_id"]),
                        "stock_name": str(r["name"] or ""),
                    }

            inst_ids = sorted({m["symbol"] for m in id_map.values()})
            quote_map: dict[str, dict[str, Any]] = {}
            if inst_ids:
                day_rows = conn.execute(
                    """
                    SELECT DISTINCT trade_day FROM stock_daily
                    ORDER BY trade_day DESC LIMIT 2
                    """
                ).fetchall()
                recent_two = sorted(str(r[0]) for r in day_rows if r and r[0])
                if recent_two:
                    latest_d = recent_two[-1]
                    prev_d = recent_two[-2] if len(recent_two) >= 2 else None
                    placeholders_i = ",".join("?" for _ in inst_ids)
                    d_rows = conn.execute(
                        f"""
                        SELECT instrument_id, trade_day, close, publication_id
                        FROM stock_daily
                        WHERE instrument_id IN ({placeholders_i})
                          AND trade_day IN ({",".join("?" for _ in recent_two)})
                        ORDER BY instrument_id ASC, trade_day ASC, publication_id DESC
                        """,
                        [*inst_ids, *recent_two],
                    ).fetchall()
                    closes_by_inst: dict[str, dict[str, float]] = {}
                    for r in d_rows:
                        inst = str(r["instrument_id"])
                        tday = str(r["trade_day"])
                        if r["close"] is not None and tday not in closes_by_inst.setdefault(inst, {}):
                            closes_by_inst[inst][tday] = float(r["close"])
                    for inst, cdict in closes_by_inst.items():
                        lc = cdict.get(latest_d)
                        pc = cdict.get(prev_d) if prev_d else None
                        pct_1d = (
                            round((lc / pc - 1.0) * 100.0, 2)
                            if lc is not None and pc is not None and pc > 0
                            else None
                        )
                        quote_map[inst] = {
                            "trade_date": latest_d if lc is not None else None,
                            "latest_close": round(lc, 4) if lc is not None else None,
                            "pct_1d": pct_1d,
                        }

            for c6 in candidate_codes:
                info = id_map.get(c6)
                if not info:
                    continue
                q = quote_map.get(info["symbol"]) or {}
                verified_stocks.append(
                    {
                        "code6": c6,
                        "symbol": info["symbol"],
                        "stock_name": info["stock_name"],
                        "latest_close": q.get("latest_close"),
                        "pct_1d": q.get("pct_1d"),
                        "trade_date": q.get("trade_date"),
                        "matched_boards": sorted(set(member_boards.get(c6) or [])),
                    }
                )
    finally:
        conn.close()

    return {
        "system": "eastmoney",
        "board_codes": cleaned_codes,
        "trade_date": effective_board_day,
        "boards": boards_meta,
        "stock_count": len(verified_stocks),
        "stocks": verified_stocks,
        "expected_member_count": None,
        "member_ranking_ready": False,
        "adr_02_notice": "东财板块成分为部分已观测集合（expected_member_count=NULL, member_ranking_ready=False），仅作建域选股参考池，不用于板块完整性排名。",
        "llm_calls": 0,
    }


__all__ = [
    "diff_domain_config_draft",
    "get_domain_config_raw",
    "get_eastmoney_seed_stocks",
]
