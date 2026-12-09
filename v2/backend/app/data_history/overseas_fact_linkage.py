"""Explicit, auditable mapping from overseas metrics to V2 research objects."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from app.data_history.overseas_fact_metrics import METRIC_VERSION
from app.db.connection import get_conn, get_project_root, init_db
from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain


LINKAGE_VERSION = "overseas_fact_context_v1"
REGISTRY_PATH = "config/overseas_fact_context_links.yaml"
ALLOWED_TARGET_TYPES = {"domain", "theme", "chain_node"}
ALLOWED_RELATION_TYPES = {"mentions", "supports", "contradicts", "affected", "supply", "demand", "risk", "derived_from"}


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def _window(start_date: Any, end_date: Any) -> tuple[str, str]:
    start = _date_text(start_date)
    end = _date_text(end_date)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    return start, end


def _load_registry() -> list[dict[str, Any]]:
    path = get_project_root() / REGISTRY_PATH
    if not path.exists():
        raise FileNotFoundError(f"Overseas fact context registry not found: {path}")
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if payload.get("version") != LINKAGE_VERSION:
        raise ValueError("overseas fact context registry version mismatch")
    links = payload.get("links")
    if not isinstance(links, list):
        raise ValueError("overseas fact context registry links must be a list")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in links:
        if not isinstance(item, dict):
            raise ValueError("overseas fact context registry item must be an object")
        rule_id = str(item.get("mapping_rule_id") or "").strip()
        series_id = str(item.get("series_id") or "").strip()
        target_type = str(item.get("target_type") or "").strip()
        target_id = str(item.get("target_id") or "").strip()
        relation_type = str(item.get("relation_type") or "").strip()
        if not rule_id or rule_id in seen:
            raise ValueError(f"invalid or duplicate mapping_rule_id: {rule_id}")
        if not series_id or target_type not in ALLOWED_TARGET_TYPES or not target_id:
            raise ValueError(f"invalid overseas fact context target: {item}")
        if relation_type not in ALLOWED_RELATION_TYPES:
            raise ValueError(f"invalid overseas fact context relation_type: {relation_type}")
        confidence = float(item.get("confidence"))
        if not 0 <= confidence <= 1:
            raise ValueError(f"invalid overseas fact context confidence: {rule_id}")
        result.append({
            "mapping_rule_id": rule_id,
            "series_id": series_id,
            "target_type": target_type,
            "target_id": target_id,
            "relation_type": relation_type,
            "confidence": confidence,
            "rationale": str(item.get("rationale") or "").strip(),
        })
        seen.add(rule_id)
    return result


def _known_targets() -> dict[str, set[str]]:
    domains = {str(item.get("domain_id") or "").strip() for item in list_domains()}
    chain_nodes: set[str] = set()
    for domain_id in domains:
        if not domain_id:
            continue
        try:
            chain_nodes.update(str(item.get("node_id") or item.get("id") or "").strip() for item in flatten_chain_nodes(load_domain_chain(domain_id)))
        except (FileNotFoundError, KeyError, TypeError, ValueError):
            continue
    themes: set[str] = set()
    init_db()
    conn = get_conn()
    try:
        for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2", "research_event_v2", "catalyst_event_v2"):
            try:
                rows = conn.execute(
                    f"SELECT DISTINCT theme_id FROM {table} WHERE theme_id IS NOT NULL AND TRIM(theme_id) <> ''"
                ).fetchall()
            except Exception:
                rows = []
            themes.update(str(row[0]).strip() for row in rows if str(row[0] or "").strip())
    finally:
        conn.close()
    return {
        "domain": {item for item in domains if item},
        "theme": themes,
        "chain_node": {item for item in chain_nodes if item},
    }


def validate_context_registry() -> dict[str, Any]:
    links = _load_registry()
    known = _known_targets()
    invalid = [
        {
            "mapping_rule_id": item["mapping_rule_id"],
            "target_type": item["target_type"],
            "target_id": item["target_id"],
        }
        for item in links
        if item["target_id"] not in known[item["target_type"]]
    ]
    if invalid:
        raise ValueError(f"overseas fact context registry has unknown targets: {invalid}")
    return {"version": LINKAGE_VERSION, "link_count": len(links), "series_ids": sorted({item["series_id"] for item in links})}


def _link_id(row: dict[str, Any], mapping: dict[str, Any]) -> str:
    payload = "|".join(
        str(row.get(key) or "")
        for key in ("trade_date", "series_id", "source_id")
    ) + "|" + mapping["target_type"] + "|" + mapping["target_id"] + "|" + mapping["mapping_rule_id"] + "|" + METRIC_VERSION
    return "ofcl-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def materialize_overseas_fact_context_links(start_date: str, end_date: str) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    registry = _load_registry()
    registry_check = validate_context_registry()
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT trade_date, series_id, series_name, source_id,
                   base_value, change_1d_pct, change_5d_pct, moving_avg_5,
                   moving_avg_20, percentile_60, trend_label, quality_status,
                   metric_version
            FROM overseas_fact_derived_daily_v2
            WHERE trade_date>=? AND trade_date<=? AND metric_version=?
            ORDER BY series_id, trade_date
            """,
            (start, end, METRIC_VERSION),
        ).fetchall()
        if not rows:
            return {
                "start_date": start,
                "end_date": end,
                "linkage_version": LINKAGE_VERSION,
                "status": "blocked",
                "quality_state": "derived_metrics_missing",
                "rows_written": 0,
                "metric_row_count": 0,
                "mapped_series": [],
                "unmapped_series": [],
                "writes_performed": False,
            }
        mapped_by_series: dict[str, list[dict[str, Any]]] = {}
        for mapping in registry:
            mapped_by_series.setdefault(mapping["series_id"], []).append(mapping)
        source_series = {str(row["series_id"]) for row in rows}
        unmapped_series = sorted(source_series - set(mapped_by_series))
        payload: list[dict[str, Any]] = []
        linked_at = datetime.now(timezone.utc).isoformat()
        for row in rows:
            row_dict = dict(row)
            for mapping in mapped_by_series.get(str(row["series_id"]), []):
                evidence = {
                    "evidence_type": "overseas_fact_metric",
                    "metric_key": {
                        "trade_date": row_dict["trade_date"],
                        "series_id": row_dict["series_id"],
                        "source_id": row_dict["source_id"],
                        "metric_version": row_dict["metric_version"],
                    },
                    "metric_fields": {
                        "base_value": row_dict["base_value"],
                        "change_1d_pct": row_dict["change_1d_pct"],
                        "change_5d_pct": row_dict["change_5d_pct"],
                        "moving_avg_5": row_dict["moving_avg_5"],
                        "moving_avg_20": row_dict["moving_avg_20"],
                        "percentile_60": row_dict["percentile_60"],
                        "trend_label": row_dict["trend_label"],
                    },
                    "mapping_rule_id": mapping["mapping_rule_id"],
                    "rationale": mapping["rationale"],
                    "observation_calendar": "source_observed",
                }
                payload.append({
                    "link_id": _link_id(row_dict, mapping),
                    "trade_date": row_dict["trade_date"],
                    "series_id": row_dict["series_id"],
                    "series_name": row_dict["series_name"],
                    "source_id": row_dict["source_id"],
                    "target_type": mapping["target_type"],
                    "target_id": mapping["target_id"],
                    "relation_type": mapping["relation_type"],
                    "mapping_rule_id": mapping["mapping_rule_id"],
                    "confidence": mapping["confidence"],
                    "metric_version": row_dict["metric_version"],
                    "quality_status": row_dict["quality_status"],
                    "evidence_json": json.dumps(evidence, ensure_ascii=False, sort_keys=True),
                    "linked_at": linked_at,
                })
        conn.execute(
            "DELETE FROM overseas_fact_context_link_v2 "
            "WHERE trade_date>=? AND trade_date<=? AND metric_version=?",
            (start, end, METRIC_VERSION),
        )
        conn.executemany(
            """
            INSERT INTO overseas_fact_context_link_v2
            (link_id,trade_date,series_id,series_name,source_id,target_type,target_id,
             relation_type,mapping_rule_id,confidence,metric_version,quality_status,
             evidence_json,linked_at)
            VALUES
            (:link_id,:trade_date,:series_id,:series_name,:source_id,:target_type,:target_id,
             :relation_type,:mapping_rule_id,:confidence,:metric_version,:quality_status,
             :evidence_json,:linked_at)
            ON CONFLICT(trade_date,series_id,source_id,target_type,target_id,mapping_rule_id,metric_version)
            DO UPDATE SET
              series_name=excluded.series_name,relation_type=excluded.relation_type,
              confidence=excluded.confidence,quality_status=excluded.quality_status,
              evidence_json=excluded.evidence_json,linked_at=excluded.linked_at
            """,
            payload,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "start_date": start,
        "end_date": end,
        "linkage_version": LINKAGE_VERSION,
        "registry": registry_check,
        "status": "passed",
        "quality_state": "mapped" if payload else "no_registry_match",
        "rows_written": len(payload),
        "metric_row_count": len(rows),
        "mapped_series": sorted({row["series_id"] for row in payload}),
        "unmapped_series": unmapped_series,
        "writes_performed": bool(payload),
    }


def get_overseas_fact_context_links(
    start_date: str,
    end_date: str,
    *,
    series_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    if target_type and target_type not in ALLOWED_TARGET_TYPES:
        raise ValueError(f"Unknown overseas context target_type: {target_type}")
    init_db()
    conn = get_conn()
    try:
        clauses = ["trade_date>=?", "trade_date<=?", "metric_version=?"]
        params: list[Any] = [start, end, METRIC_VERSION]
        for field, value in (("series_id", series_id), ("target_type", target_type), ("target_id", target_id)):
            if value:
                clauses.append(f"{field}=?")
                params.append(value)
        rows = conn.execute(
            f"SELECT * FROM overseas_fact_context_link_v2 WHERE {' AND '.join(clauses)} ORDER BY trade_date,series_id,target_id",
            params,
        ).fetchall()
    finally:
        conn.close()
    result = []
    for row in rows:
        item = dict(row)
        try:
            item["evidence"] = json.loads(item.pop("evidence_json") or "{}")
        except json.JSONDecodeError:
            item["evidence"] = {}
            item.pop("evidence_json", None)
        result.append(item)
    return {
        "start_date": start,
        "end_date": end,
        "linkage_version": LINKAGE_VERSION,
        "status": "passed" if result else "blocked",
        "row_count": len(result),
        "links": result,
    }


__all__ = [
    "LINKAGE_VERSION",
    "get_overseas_fact_context_links",
    "materialize_overseas_fact_context_links",
    "validate_context_registry",
]
