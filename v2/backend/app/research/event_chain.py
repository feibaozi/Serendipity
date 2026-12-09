from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.market_universe.scope import resolve_universe_scope
from app.research.service import get_research_event
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION


RESEARCH_PROJECT_CHAIN_VERSION = "research_project_chain_v1"


def _loads(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed


def _date10(value: Any) -> str:
    return str(value or "")[:10]


def _text(value: Any) -> str:
    return str(value or "").strip()


def _node_parent(node: dict[str, Any]) -> str | None:
    value = _text(node.get("parent"))
    return value or None


def _node_to_project_row(
    node: dict[str, Any],
    score_row: dict[str, Any] | None,
) -> dict[str, Any]:
    score = _loads((score_row or {}).get("score_json"), {}) if score_row else {}
    if not isinstance(score, dict):
        score = {}
    row: dict[str, Any] = {
        "node_id": _text(node.get("node_id")),
        "node_name": _text(node.get("name") or node.get("node_id")),
        "parent_node_id": _node_parent(node),
        "layer": node.get("layer"),
        "layer_name": node.get("layer_name"),
        "node_type": node.get("node_type"),
        "description": node.get("description") or "",
        "a_share_tickers": list(node.get("a_share_tickers") or []),
        "a_share_names": list(node.get("a_share_names") or []),
        "mapping_source": node.get("mapping_source") or "missing",
        "supply_data_source": node.get("supply_data_source") or "missing",
        "score_status": "available" if score_row else "missing",
        "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
        "total_score": None,
        "rating": None,
        "quality_status": "missing",
        "factors": [],
        "source_quality": {},
        "missing_items": [],
        "formula": None,
        "methodology": None,
        "disclaimer": None,
        "evidence_refs": [],
    }
    if score_row:
        for key in (
            "total_score",
            "rating",
            "quality_status",
            "factors",
            "source_quality",
            "missing_items",
            "formula",
            "methodology",
            "disclaimer",
            "evidence_refs",
        ):
            if key in score:
                row[key] = score[key]
        row["snapshot_id"] = score_row.get("snapshot_id")
        row["snapshot_date"] = score_row.get("snapshot_date")
        row["score_version"] = score_row.get("score_version")
    return row


def _score_rows(
    domain_id: str,
    node_ids: list[str],
    event_date: str,
    universe_snapshot_id: str | None,
) -> dict[str, dict[str, Any]]:
    if not node_ids:
        return {}
    init_db()
    placeholders = ",".join("?" for _ in node_ids)
    scope_clause = "universe_snapshot_id IS NULL" if universe_snapshot_id is None else "universe_snapshot_id=?"
    params: list[Any] = [domain_id, CHAIN_OPPORTUNITY_SCORE_VERSION, event_date, *node_ids]
    if universe_snapshot_id is not None:
        params.append(universe_snapshot_id)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM chain_opportunity_snapshot_v2
            WHERE domain_id=?
              AND score_version=?
              AND snapshot_date=?
              AND node_id IN ({placeholders})
              AND {scope_clause}
            ORDER BY updated_at DESC, snapshot_id DESC
            """,
            tuple(params),
        ).fetchall()
    finally:
        conn.close()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        node_id = _text(item.get("node_id"))
        if node_id and node_id not in result:
            result[node_id] = item
    return result


def build_research_event_chain(research_event_id: str) -> dict[str, Any]:
    """Build the event-centered chain view without consulting current facts."""
    loaded = get_research_event(research_event_id)
    if not loaded.get("ok"):
        return loaded
    event = dict((loaded.get("data") or {}).get("event") or {})
    domain_id = _text(event.get("domain_id"))
    theme_id = _text(event.get("theme_id"))
    event_date = _date10(event.get("event_time"))
    source_node_id = _text(event.get("chain_node_id"))
    universe_snapshot_id = _text(event.get("universe_snapshot_id")) or None
    if not domain_id or not event_date:
        return {
            "ok": True,
            "data": {
                "version": RESEARCH_PROJECT_CHAIN_VERSION,
                "read_only": True,
                "research_event_id": research_event_id,
                "domain_id": domain_id or None,
                "theme_id": theme_id or None,
                "event_date": event_date or None,
                "source_node_id": source_node_id or None,
                "source_node_path": [],
                "universe_snapshot_id": universe_snapshot_id,
                "nodes": [],
                "levels": [],
                "node_count": 0,
                "scored_node_count": 0,
                "quality": {
                    "status": "blocked",
                    "blocking_reasons": ["research_event_identity_incomplete"],
                    "future_data_used": False,
                    "score_snapshot_date": event_date or None,
                    "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
                    "source_tables": [
                        "research_event_v2",
                        "config/chains/*.json",
                        "chain_opportunity_snapshot_v2",
                    ],
                },
                "policy": {
                    "read_only": True,
                    "uses_current_data": False,
                    "uses_llm": False,
                    "structure": "event_node_ancestors_and_descendants",
                },
            },
            "error": None,
        }

    chain = load_domain_chain(domain_id)
    nodes = flatten_chain_nodes(chain)
    node_by_id = {
        _text(node.get("node_id")): node
        for node in nodes
        if _text(node.get("node_id"))
    }
    children_by_parent: dict[str, list[str]] = defaultdict(list)
    for node in nodes:
        node_id = _text(node.get("node_id"))
        parent_id = _node_parent(node)
        if node_id and parent_id in node_by_id:
            children_by_parent[parent_id].append(node_id)

    target = node_by_id.get(source_node_id)
    blocking_reasons: list[str] = []
    if not source_node_id:
        blocking_reasons.append("research_event_chain_node_missing")
    elif target is None:
        blocking_reasons.append("research_event_chain_node_not_found")
    if not universe_snapshot_id:
        blocking_reasons.append("universe_snapshot_id_missing")
    else:
        scope = resolve_universe_scope(universe_snapshot_id)
        if scope.get("status") != "resolved":
            blocking_reasons.append("universe_snapshot_unresolved")

    visible_ids: set[str] = set()
    path_ids: list[str] = []
    if target is not None:
        current_id = source_node_id
        visited: set[str] = set()
        while current_id and current_id not in visited and current_id in node_by_id:
            visited.add(current_id)
            path_ids.append(current_id)
            current_id = _node_parent(node_by_id[current_id]) or ""
        visible_ids.update(path_ids)

        def visit(node_id: str) -> None:
            for child_id in children_by_parent.get(node_id, []):
                if child_id in visible_ids:
                    continue
                visible_ids.add(child_id)
                visit(child_id)

        visit(source_node_id)

    ordered_nodes = [node for node in nodes if _text(node.get("node_id")) in visible_ids]
    score_by_id = _score_rows(
        domain_id,
        [_text(node.get("node_id")) for node in ordered_nodes],
        event_date,
        universe_snapshot_id,
    )
    project_nodes = [
        _node_to_project_row(node, score_by_id.get(_text(node.get("node_id"))))
        for node in ordered_nodes
    ]
    scored_count = sum(row["score_status"] == "available" for row in project_nodes)
    if not project_nodes:
        status = "blocked"
    elif scored_count == len(project_nodes) and not blocking_reasons:
        status = "passed"
    elif scored_count:
        status = "partial"
    else:
        status = "blocked"
    if project_nodes and scored_count < len(project_nodes):
        blocking_reasons.append("chain_opportunity_snapshot_missing")

    level_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in project_nodes:
        level_value = int(row["layer"] or 0)
        level_rows[level_value].append(row)
    levels = [
        {
            "layer": layer,
            "layer_name": next((row.get("layer_name") for row in rows if row.get("layer_name")), f"第 {layer} 层"),
            "nodes": rows,
        }
        for layer, rows in sorted(level_rows.items())
    ]
    path = [
        {
            "node_id": node_id,
            "node_name": _text(node_by_id[node_id].get("name") or node_id),
            "layer": node_by_id[node_id].get("layer"),
        }
        for node_id in reversed(path_ids)
    ]
    return {
        "ok": True,
        "data": {
            "version": RESEARCH_PROJECT_CHAIN_VERSION,
            "read_only": True,
            "research_event_id": research_event_id,
            "domain_id": domain_id,
            "theme_id": theme_id or None,
            "event_date": event_date,
            "chain_id": chain.get("chain_id") or domain_id,
            "chain_name": chain.get("chain_name") or domain_id,
            "root_product": chain.get("root_product"),
            "source_node_id": source_node_id or None,
            "source_node_path": path,
            "universe_snapshot_id": universe_snapshot_id,
            "nodes": project_nodes,
            "levels": levels,
            "node_count": len(project_nodes),
            "scored_node_count": scored_count,
            "quality": {
                "status": status,
                "blocking_reasons": sorted(set(blocking_reasons)),
                "future_data_used": False,
                "score_snapshot_date": event_date,
                "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
                "source_tables": [
                    "research_event_v2",
                    "config/chains/*.json",
                    "chain_opportunity_snapshot_v2",
                ],
            },
            "policy": {
                "read_only": True,
                "uses_current_data": False,
                "uses_llm": False,
                "structure": "event_node_ancestors_and_descendants",
            },
        },
        "error": None,
    }


__all__ = ["RESEARCH_PROJECT_CHAIN_VERSION", "build_research_event_chain"]
