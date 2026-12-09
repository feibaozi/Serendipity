"""Backfill historical chain snapshot mappings without recomputing scores."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.connection import get_conn, init_db  # noqa: E402
from app.domains.catalog import (  # noqa: E402
    flatten_chain_nodes,
    get_domain_history_metadata,
    list_domains,
    load_domain_chain,
)


BACKFILL_VERSION = "chain_mapping_backfill_v1"


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return ""


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed


def _unique(values: list[Any]) -> list[str]:
    return list(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))


def _mapping_index(domain_id: str) -> tuple[dict[str, dict[str, list[str]]], dict[str, Any]]:
    history = get_domain_history_metadata(domain_id)
    if not history.get("strict_ready"):
        raise ValueError(
            f"domain history is not strict: {domain_id} "
            f"{history.get('blocking_reasons') or []}"
        )
    chain = load_domain_chain(domain_id)
    nodes = {
        str(node.get("node_id")): node
        for node in flatten_chain_nodes(chain)
        if str(node.get("node_id") or "").strip()
    }
    children = {
        node_id: [str(child) for child in node.get("children") or [] if str(child) in nodes]
        for node_id, node in nodes.items()
    }

    def descendants(node_id: str, seen: set[str] | None = None) -> list[str]:
        seen = seen or set()
        if node_id in seen:
            return []
        seen.add(node_id)
        child_ids = children.get(node_id) or []
        if not child_ids:
            return [node_id]
        result: list[str] = []
        for child_id in child_ids:
            result.extend(descendants(child_id, seen.copy()))
        return list(dict.fromkeys(result))

    mappings: dict[str, dict[str, list[str]]] = {}
    for node_id, node in nodes.items():
        leaf_nodes = [nodes[item] for item in descendants(node_id)]
        mappings[node_id] = {
            "a_share_tickers": _unique(
                [ticker for leaf in leaf_nodes for ticker in leaf.get("a_share_tickers") or []]
            ),
            "a_share_names": _unique(
                [name for leaf in leaf_nodes for name in leaf.get("a_share_names") or []]
            ),
        }
    return mappings, history


def _backfill_domain(domain_id: str, *, start_date: str | None, end_date: str | None) -> dict[str, Any]:
    mappings, history = _mapping_index(domain_id)
    effective_from = str(history["effective_from"])
    clauses = ["domain_id=?", "snapshot_date>=?"]
    params: list[Any] = [domain_id, effective_from]
    if start_date:
        clauses.append("snapshot_date>=?")
        params.append(start_date)
    if end_date:
        clauses.append("snapshot_date<=?")
        params.append(end_date)

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT snapshot_id, snapshot_date, node_id, score_json, source_quality_json, evidence_refs_json "
            "FROM chain_opportunity_snapshot_v2 "
            f"WHERE {' AND '.join(clauses)} ORDER BY snapshot_date, node_id",
            params,
        ).fetchall()
        updates: list[tuple[str, str, str, str, str]] = []
        counts = {
            "candidate_count": len(rows),
            "updated_count": 0,
            "already_mapped_count": 0,
            "unresolved_node_count": 0,
            "invalid_score_count": 0,
            "empty_mapping_count": 0,
        }
        unresolved: list[dict[str, str]] = []
        for row in rows:
            score = _load_json(row["score_json"], {})
            if not isinstance(score, dict) or not score:
                counts["invalid_score_count"] += 1
                continue
            node_id = str(row["node_id"] or "")
            mapping = mappings.get(node_id)
            if mapping is None:
                counts["unresolved_node_count"] += 1
                if len(unresolved) < 100:
                    unresolved.append({"snapshot_date": str(row["snapshot_date"]), "node_id": node_id})
                continue
            tickers = mapping["a_share_tickers"]
            names = mapping["a_share_names"]
            if not tickers:
                counts["empty_mapping_count"] += 1
            if score.get("a_share_tickers") and score.get("a_share_names"):
                counts["already_mapped_count"] += 1
                continue
            score["a_share_tickers"] = tickers
            score["a_share_names"] = names
            score["historical_mapping"] = {
                "version": BACKFILL_VERSION,
                "policy": "domain_effective_from",
                "effective_from": effective_from,
                "config_version": history.get("config_version"),
                "chain_version": history.get("chain_version"),
                "source_path": score.get("source_quality", {}).get("source_path")
                if isinstance(score.get("source_quality"), dict)
                else None,
            }
            source_quality = _load_json(row["source_quality_json"], {})
            if not isinstance(source_quality, dict):
                source_quality = {}
            source_quality["historical_mapping_backfill"] = {
                "version": BACKFILL_VERSION,
                "effective_from": effective_from,
                "config_version": history.get("config_version"),
                "chain_version": history.get("chain_version"),
                "mapping_source": "effective_domain_chain_config",
            }
            evidence_refs = _load_json(row["evidence_refs_json"], [])
            if not isinstance(evidence_refs, list):
                evidence_refs = []
            evidence_refs = [
                item
                for item in evidence_refs
                if not isinstance(item, dict) or item.get("type") != "historical_chain_mapping"
            ]
            evidence_refs.append(
                {
                    "type": "historical_chain_mapping",
                    "version": BACKFILL_VERSION,
                    "effective_from": effective_from,
                    "config_version": history.get("config_version"),
                    "chain_version": history.get("chain_version"),
                    "node_id": node_id,
                }
            )
            updates.append(
                (
                    json.dumps(score, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                    json.dumps(source_quality, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                    json.dumps(evidence_refs, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                    datetime.now(timezone.utc).isoformat(),
                    str(row["snapshot_id"]),
                )
            )
        if updates:
            conn.executemany(
                "UPDATE chain_opportunity_snapshot_v2 "
                "SET score_json=?, source_quality_json=?, evidence_refs_json=?, updated_at=? "
                "WHERE snapshot_id=?",
                updates,
            )
            conn.commit()
        counts["updated_count"] = len(updates)
        return {
            "domain_id": domain_id,
            "effective_from": effective_from,
            "config_version": history.get("config_version"),
            "chain_version": history.get("chain_version"),
            **counts,
            "unresolved_nodes": unresolved,
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill historical chain mappings without changing scores.")
    parser.add_argument("--domain-id", action="append", dest="domain_ids")
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    args = parser.parse_args()
    requested = list(dict.fromkeys(args.domain_ids or []))
    domain_ids = requested or [str(row["domain_id"]) for row in list_domains() if row.get("domain_id")]
    results: list[dict[str, Any]] = []
    for domain_id in domain_ids:
        try:
            results.append(_backfill_domain(domain_id, start_date=args.start_date, end_date=args.end_date))
        except Exception as exc:
            results.append({"domain_id": domain_id, "status": "failed", "error": f"{exc.__class__.__name__}: {exc}"[:500]})
    print(json.dumps({"version": BACKFILL_VERSION, "results": results}, ensure_ascii=False, default=str))
    return 1 if any(item.get("status") == "failed" for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
