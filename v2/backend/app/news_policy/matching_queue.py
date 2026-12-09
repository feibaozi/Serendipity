"""Live research targets and bounded-memory work for all retained news sources."""

from __future__ import annotations

import json
from copy import deepcopy
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain, load_domain_config
from app.news_policy.matching_repository import TARGET_TYPES


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))


def load_matching_scopes(*, watched_symbols: list[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Use registered objects, not scoring APIs or a cached domain directory."""
    scopes: dict[str, list[dict[str, Any]]] = {}
    for domain in list_domains():
        domain_id = str(domain["domain_id"])
        if domain.get("error"):
            raise ValueError(f"Cannot build matching scope for {domain_id}: {domain['error']}")
        cfg = load_domain_config(domain_id)
        objects = [{"target_type": "domain", "target_id": domain_id,
                    "name": cfg["name"], "description": cfg.get("description") or ""}]
        stocks: dict[str, str] = {}
        for node in flatten_chain_nodes(load_domain_chain(domain_id)):
            local_id = str(node["node_id"])
            identity = f"{domain_id}/{local_id}"
            common = {"target_id": identity, "local_id": local_id, "domain_id": domain_id,
                      "name": node["name"], "description": node.get("description") or ""}
            objects.append({**common, "target_type": "chain_node"})
            if int(node.get("layer") or 0) >= 2:
                objects.append({**common, "target_type": "theme"})
            names = node.get("a_share_names") or []
            for index, code in enumerate(node.get("a_share_tickers") or []):
                stocks[str(code).partition(".")[0]] = str(names[index]) if index < len(names) else ""
        objects.extend({"target_type": "stock", "target_id": code, "name": name}
                       for code, name in sorted(stocks.items()))
        scopes[f"domain:{domain_id}"] = objects
    init_db()
    conn = get_conn()
    try:
        research_stocks = conn.execute(
            "SELECT b.stock_code, MAX(b.stock_name) AS stock_name FROM research_basket_v2 b "
            "JOIN research_event_v2 e ON e.research_event_id=b.research_event_id "
            "WHERE e.status='active' GROUP BY b.stock_code",
        ).fetchall()
        scopes["research_stocks"] = [
            {"target_type": "stock", "target_id": row["stock_code"], "name": row["stock_name"] or ""}
            for row in research_stocks
        ]
        requested = {str(symbol).strip() for symbol in (watched_symbols or []) if str(symbol).strip()}
        watched: dict[str, dict[str, Any]] = {}
        if requested:
            rows = conn.execute(
                "SELECT stock_code,ts_code,stock_name FROM stock_basic_v2 "
                "WHERE stock_code IN (SELECT value FROM json_each(?)) "
                "OR ts_code IN (SELECT value FROM json_each(?)) ORDER BY fetched_at DESC",
                (json.dumps(sorted(requested)), json.dumps(sorted(requested))),
            ).fetchall()
            resolved = {str(value) for row in rows for value in (row["stock_code"], row["ts_code"]) if value}
            if requested - resolved:
                raise ValueError("Watched symbols must exist in the stock registry")
            for row in rows:
                watched.setdefault(row["stock_code"], {"target_type": "stock", "target_id": row["stock_code"],
                                                       "name": row["stock_name"] or ""})
        scopes["watched_stocks"] = list(watched.values())
    finally:
        conn.close()
    scopes["market"] = [{"target_type": "market", "target_id": "CN_A_SHARE", "name": "A-share market"}]
    return scopes


def iter_matching_work(
    *, scopes: dict[str, list[dict[str, Any]]], cutoff_at: str, page_size: int = 200,
    source_cutoff_at: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Freeze cutoff/row high-water and exhaust pages; never infer a negative match."""
    cutoff = _timestamp(cutoff_at)
    if datetime.fromisoformat(cutoff_at.replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("cutoff_at must include a timezone")
    source_cutoff = cutoff
    if source_cutoff_at is not None:
        if datetime.fromisoformat(source_cutoff_at.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("source_cutoff_at must include a timezone")
        source_cutoff = _timestamp(source_cutoff_at)
        if source_cutoff > cutoff:
            raise ValueError("source_cutoff_at cannot exceed the processing cutoff")
    if not isinstance(page_size, int) or isinstance(page_size, bool) or page_size < 1:
        raise ValueError("page_size must be positive")
    frozen_scopes: dict[str, list[dict[str, Any]]] = {}
    for scope_id, objects in scopes.items():
        unique: dict[tuple[str, str], dict[str, Any]] = {}
        for obj in objects:
            kind, identity = obj.get("target_type"), obj.get("target_id")
            if kind not in TARGET_TYPES or not isinstance(identity, str) or not identity.strip():
                raise ValueError("Scope contains an invalid target")
            unique[(kind, identity)] = deepcopy(obj)
        frozen_scopes[scope_id] = list(unique.values())
    requested_targets = json.dumps(sorted({(obj["target_type"], obj["target_id"])
                                           for objects in frozen_scopes.values() for obj in objects}))
    init_db()
    conn = get_conn()
    try:
        high_water = int(conn.execute("SELECT COALESCE(MAX(rowid),0) FROM news_policy_raw_v2").fetchone()[0])
    finally:
        conn.close()

    def pages() -> Iterator[dict[str, Any]]:
        cursor = 0
        while cursor < high_water:
            conn = get_conn()
            try:
                rows = conn.execute(
                    "SELECT n.rowid AS queue_rowid,n.*,s.first_seen_at FROM news_policy_raw_v2 n "
                    "JOIN news_intake_state_v2 s ON s.news_id=n.news_id "
                    "WHERE s.lifecycle_status='active' AND n.rowid>? AND n.rowid<=? "
                    "AND datetime(s.first_seen_at)<=datetime(?) "
                    "AND EXISTS (SELECT 1 FROM json_each(?) wanted "
                    "LEFT JOIN news_object_match_v2 m ON m.news_id=n.news_id "
                    "AND m.target_type=json_extract(wanted.value,'$[0]') "
                    "AND m.target_id=json_extract(wanted.value,'$[1]') "
                    "AND m.processing_status='succeeded' WHERE m.news_id IS NULL) "
                    "ORDER BY n.rowid LIMIT ?",
                    (cursor, high_water, cutoff.isoformat(), requested_targets, page_size),
                ).fetchall()
                if not rows:
                    break
                cursor = int(rows[-1]["queue_rowid"])
                ids = json.dumps([row["news_id"] for row in rows])
                completed: dict[str, set[tuple[str, str]]] = {}
                for row in conn.execute(
                    "SELECT news_id,target_type,target_id FROM news_object_match_v2 "
                    "WHERE processing_status='succeeded' AND news_id IN (SELECT value FROM json_each(?))",
                    (ids,),
                ):
                    completed.setdefault(row["news_id"], set()).add((row["target_type"], row["target_id"]))
            finally:
                conn.close()
            for row in rows:
                article = dict(row)
                article.pop("queue_rowid")
                # SQLite datetime() omits fractional seconds; enforce the exact boundary here.
                if _timestamp(str(article["first_seen_at"])) > cutoff:
                    continue
                if article.get("published_at") and _timestamp(str(article["published_at"])) > source_cutoff:
                    continue
                decisions = completed.get(article["news_id"], set())
                pending_scopes: dict[str, list[dict[str, Any]]] = {}
                pending_targets: dict[tuple[str, str], dict[str, Any]] = {}
                for scope_id, objects in frozen_scopes.items():
                    missing = [obj for obj in objects if (obj["target_type"], obj["target_id"]) not in decisions]
                    if missing:
                        pending_scopes[scope_id] = missing
                        for obj in missing:
                            pending_targets[(obj["target_type"], obj["target_id"])] = obj
                if pending_targets:
                    yield {"article": article, "pending_scopes": pending_scopes,
                           "pending_targets": list(pending_targets.values()), "cutoff_at": cutoff.isoformat(),
                           "source_cutoff_at": source_cutoff.isoformat()}

    return pages()
