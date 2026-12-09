"""Controlled write-path from governance candidates into formal domain artifacts."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from core.domain.candidate_registry import ensure_governance_schema, set_candidate_row_status, set_theme_registry_status
from core.domain.change_report import sync_latest_domain_change_report
from core.domain.followup_tasks import complete_followup_tasks, register_followup_task
from core.graph.schema import stable_id
from core.llm.cache_control import invalidate_llm_task_cache
from core.stock.stock_resolver import is_a_share_code, resolve_a_share_ticker
from db.connection import get_conn


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _resolve_domain_yaml_path(domain_id: str, domains_dir: str | Path | None = None) -> Path:
    root = Path(domains_dir) if domains_dir else _repo_root() / "config" / "domains"
    path = root / f"{domain_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Domain YAML not found: {path}")
    return path


def _resolve_primary_chain_path(
    domain_id: str,
    domains_dir: str | Path | None = None,
    chains_dir: str | Path | None = None,
) -> Path:
    yaml_path = _resolve_domain_yaml_path(domain_id, domains_dir=domains_dir)
    raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    chains = raw.get("chains") or []
    if not chains:
        raise ValueError(f"Domain {domain_id} has no chain references")
    chain_ref = str(chains[0]).replace("\\", "/")
    chain_name = chain_ref.replace("chains/", "").replace(".json", "")
    chain_root = Path(chains_dir) if chains_dir else _repo_root() / "config" / "chains"
    path = chain_root / f"{chain_name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Chain JSON not found: {path}")
    return path


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _save_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _display_artifact_path(path: Path) -> str:
    try:
        return str(path.relative_to(_repo_root())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def _normalize_candidate_payload(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return payload
    if not payload:
        return {}
    try:
        return json.loads(payload)
    except (TypeError, json.JSONDecodeError):
        return {}


def _run_theme_backfill(domain_id: str, theme_name: str) -> dict[str, Any]:
    from scripts.backfill_theme_hot_score import backfill as backfill_theme_hot_history

    backfill_theme_hot_history(domain_id=domain_id, days=30)
    completed = complete_followup_tasks(
        domain_id,
        task_type="theme_history_backfill",
        entity_type="theme",
        entity_keys=[theme_name],
        note="theme history backfill completed after approval",
    )
    return {
        "status": "completed",
        "completed_followups": completed,
        "days": 30,
    }


def _run_stock_backfill(domain_id: str, stock_code: str) -> dict[str, Any]:
    from scripts.backfill_stock_five_dim import backfill as backfill_stock_five_dim_history

    payload = backfill_stock_five_dim_history(domain_id=domain_id, days=30) or {}
    completed = complete_followup_tasks(
        domain_id,
        task_type="stock_score_backfill",
        entity_type="stock",
        entity_keys=[stock_code],
        note="stock score backfill completed after approval",
    )
    return {
        "status": "completed",
        "completed_followups": completed,
        "days": 30,
        "scored_rows": int(payload.get("scored_rows", 0) or 0),
        "covered_stocks": int(payload.get("covered_stocks", 0) or 0),
        "pool_size": int(payload.get("pool_size", 0) or 0),
    }




def _invalidate_domain_llm_cache(domain_id: str) -> int:
    if not str(domain_id or "").strip():
        return 0
    return invalidate_llm_task_cache(domain_id=domain_id, reason="governance_merge")


def approve_theme_candidate(domain_id: str, theme_name: str, note: str = "") -> dict[str, Any]:
    updated = set_theme_registry_status(domain_id, theme_name, "official", note=note)
    followup = register_followup_task(
        domain_id,
        "theme",
        theme_name,
        "theme_history_backfill",
        f"回填 {theme_name} 题材历史数据",
        details={
            "theme_name": theme_name,
            "recommended_script": f"python scripts/backfill_theme_hot_score.py --domain {domain_id} --days 30",
        },
        note=note,
    )
    auto_backfill = {"status": "pending", "completed_followups": 0, "days": 30}
    try:
        auto_backfill = _run_theme_backfill(domain_id, theme_name)
    except Exception as exc:
        auto_backfill = {
            "status": "failed",
            "error": str(exc),
            "completed_followups": 0,
            "days": 30,
        }
    updated.update(
        {
            "entity_type": "theme",
            "domain_id": domain_id,
            "theme_name": theme_name,
            "formal_artifact": f"config/domains/{domain_id}.yaml",
            "graph_backfilled": False,
            "followup_task_id": followup.get("id"),
            "followup_status": "completed" if auto_backfill.get("status") == "completed" else followup.get("status"),
            "auto_backfill": auto_backfill,
        }
    )
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated


def reject_theme_candidate(domain_id: str, theme_name: str, note: str = "") -> dict[str, Any]:
    updated = set_theme_registry_status(domain_id, theme_name, "rejected", note=note)
    updated.update(
        {
            "entity_type": "theme",
            "domain_id": domain_id,
            "theme_name": theme_name,
            "graph_backfilled": False,
        }
    )
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated


def approve_stock_candidate(candidate_row_id: int, note: str = "") -> dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM stock_candidate_pool WHERE id = ?", (candidate_row_id,)).fetchone()
        if row is None:
            raise ValueError(f"Stock candidate not found: {candidate_row_id}")

        data = dict(row)
        stock_code = str(data.get("stock_code") or "").strip()
        stock_name = str(data.get("stock_name") or "").strip()
        domain_id = str(data.get("domain_id") or "").strip()
        theme_name = str(data.get("theme_name") or "").strip()
        chain_node_id = str(data.get("chain_node_id") or "").strip()

        if not domain_id:
            raise ValueError("Stock candidate lacks domain_id")
        if not is_a_share_code(stock_code):
            resolved_code = resolve_a_share_ticker(stock_name)
            stock_code = resolved_code if is_a_share_code(resolved_code) else ""
        if not stock_code:
            raise ValueError("Stock candidate must resolve to a 6-digit A-share code before entering watchlist")

        conn.execute(
            """
            DELETE FROM user_watchlist
            WHERE domain_id=? AND stock_code=? AND COALESCE(chain_node_id, '')=COALESCE(?, '') AND status='watching'
            """,
            (domain_id, stock_code, chain_node_id or None),
        )
        conn.execute(
            """
            INSERT INTO user_watchlist
            (stock_code, stock_name, domain_id, theme_name, chain_node_id, added_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stock_code,
                stock_name,
                domain_id,
                theme_name or None,
                chain_node_id or None,
                date.today().isoformat(),
                "watching",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    updated = set_candidate_row_status(
        "stock_candidate_pool",
        candidate_row_id,
        "applied",
        note=note or "added to official watchlist",
    )
    followup = register_followup_task(
        domain_id,
        "stock",
        stock_code,
        "stock_score_backfill",
        f"回填 {stock_name or stock_code} 个股评分数据",
        details={
            "stock_code": stock_code,
            "stock_name": stock_name,
            "recommended_script": f"python scripts/backfill_stock_five_dim.py --domain {domain_id} --days 30",
        },
        note=note,
    )
    auto_backfill = {"status": "pending", "completed_followups": 0, "days": 30}
    try:
        auto_backfill = _run_stock_backfill(domain_id, stock_code)
    except Exception as exc:
        auto_backfill = {
            "status": "failed",
            "error": str(exc),
            "completed_followups": 0,
            "days": 30,
        }
    updated.update(
        {
            "entity_type": "stock",
            "domain_id": domain_id,
            "theme_name": theme_name,
            "stock_code": stock_code,
            "stock_name": stock_name,
            "chain_node_id": chain_node_id,
            "watchlist_status": "watching",
            "graph_backfilled": False,
            "followup_task_id": followup.get("id"),
            "followup_status": "completed" if auto_backfill.get("status") == "completed" else followup.get("status"),
            "auto_backfill": auto_backfill,
        }
    )
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated


def reject_stock_candidate(candidate_row_id: int, note: str = "") -> dict[str, Any]:
    updated = set_candidate_row_status("stock_candidate_pool", candidate_row_id, "rejected", note=note)
    updated["entity_type"] = "stock"
    updated["graph_backfilled"] = False
    domain_id = str(updated.get("domain_id") or "")
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated


def approve_chain_candidate(
    candidate_row_id: int,
    note: str = "",
    *,
    domains_dir: str | Path | None = None,
    chains_dir: str | Path | None = None,
) -> dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM chain_candidate_node WHERE id = ?", (candidate_row_id,)).fetchone()
        if row is None:
            raise ValueError(f"Chain candidate not found: {candidate_row_id}")
        data = dict(row)
    finally:
        conn.close()

    domain_id = str(data.get("domain_id") or "").strip()
    target_subchain_id = str(data.get("target_subchain_id") or "").strip()
    node_name = str(data.get("node_name") or "").strip()
    payload = _normalize_candidate_payload(data.get("source_payload"))
    if not domain_id or not target_subchain_id or not node_name:
        raise ValueError("Chain candidate lacks domain, target_subchain_id, or node_name")

    chain_path = _resolve_primary_chain_path(domain_id, domains_dir=domains_dir, chains_dir=chains_dir)
    chain_data = _load_json(chain_path)
    layers = chain_data.get("layers") or []
    if len(layers) < 3:
        raise ValueError("Primary chain JSON does not have expected layered structure")

    subchain_layer = layers[1]
    detail_layer = layers[2]
    parent_node = next(
        (
            node
            for node in (subchain_layer.get("nodes") or [])
            if str(node.get("id") or "").strip() == target_subchain_id
        ),
        None,
    )
    if parent_node is None:
        raise ValueError(f"Target subchain {target_subchain_id} not found in chain JSON")

    candidate_node_id = str(payload.get("node_id") or "").strip()
    existing_node = next(
        (
            node
            for node in (detail_layer.get("nodes") or [])
            if str(node.get("name") or "").strip() == node_name
            or (candidate_node_id and str(node.get("id") or "").strip() == candidate_node_id)
        ),
        None,
    )

    if existing_node is None:
        node_id = candidate_node_id or stable_id(domain_id, target_subchain_id, node_name, prefix="node")
        new_node: dict[str, Any] = {
            "id": node_id,
            "name": node_name,
            "parent": target_subchain_id,
            "description": str(payload.get("description") or data.get("reason") or "").strip(),
        }
        tickers = payload.get("tickers")
        if isinstance(tickers, list):
            normalized_tickers = [str(item).strip() for item in tickers if str(item).strip()]
            if normalized_tickers:
                new_node["a_share_tickers"] = normalized_tickers
        tags = payload.get("tags")
        if isinstance(tags, list):
            normalized_tags = [str(item).strip() for item in tags if str(item).strip()]
            if normalized_tags:
                new_node["tags"] = normalized_tags
        detail_layer.setdefault("nodes", []).append(new_node)
        existing_node = new_node

    children = list(parent_node.get("children") or [])
    if existing_node["id"] not in children:
        children.append(existing_node["id"])
        parent_node["children"] = children

    _save_json(chain_path, chain_data)

    from scripts.backfill_graph_artifacts import backfill_domains

    backfill_domains([domain_id])
    updated = set_candidate_row_status(
        "chain_candidate_node",
        candidate_row_id,
        "applied",
        note=note or "merged into formal chain",
    )
    updated.update(
        {
            "entity_type": "chain_node",
            "domain_id": domain_id,
            "node_name": node_name,
            "target_subchain_id": target_subchain_id,
            "formal_artifact": _display_artifact_path(chain_path),
            "graph_backfilled": True,
            "followup_status": "not_required",
        }
    )
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated


def reject_chain_candidate(candidate_row_id: int, note: str = "") -> dict[str, Any]:
    updated = set_candidate_row_status("chain_candidate_node", candidate_row_id, "rejected", note=note)
    updated["entity_type"] = "chain_node"
    updated["graph_backfilled"] = False
    domain_id = str(updated.get("domain_id") or "")
    updated["llm_cache_invalidated"] = _invalidate_domain_llm_cache(domain_id)
    sync_latest_domain_change_report(domain_id)
    return updated
