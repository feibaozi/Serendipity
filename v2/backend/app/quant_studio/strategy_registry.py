"""Strategy Registry & Data -> Factor -> Strategy -> Run Lineage DAG service."""
from __future__ import annotations

from collections import deque
import hashlib
import json
from typing import Any, Literal
import uuid

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig


def _next_strategy_version(conn: Any, strategy_id: str) -> str:
    rows = conn.execute(
        "SELECT version FROM quant_strategy_version_v1 WHERE strategy_id = ?",
        (strategy_id,),
    ).fetchall()
    max_n = 0
    for r in rows:
        v = str(r["version"] or "")
        if v.startswith("v") and v[1:].isdigit():
            max_n = max(max_n, int(v[1:]))
    return f"v{max_n + 1}"


def record_lineage_edge(
    *,
    upstream_kind: str,
    upstream_id: str,
    upstream_version: str = "",
    downstream_kind: str,
    downstream_id: str,
    downstream_version: str = "",
    relation_type: str = "uses",
    meta: dict[str, Any] | None = None,
    conn: Any | None = None,
) -> str:
    """Idempotently record a directed lineage edge in ``quant_lineage_edge_v1``."""
    own_conn = conn is None
    c = conn if conn is not None else get_conn()
    edge_id = f"edge_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    try:
        c.execute(
            """
            INSERT OR IGNORE INTO quant_lineage_edge_v1 (
                edge_id, upstream_kind, upstream_id, upstream_version,
                downstream_kind, downstream_id, downstream_version,
                relation_type, meta_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                edge_id,
                upstream_kind,
                upstream_id,
                upstream_version or "",
                downstream_kind,
                downstream_id,
                downstream_version or "",
                relation_type,
                json.dumps(meta or {}, ensure_ascii=False),
                now,
            ),
        )
        if own_conn:
            c.commit()
        return edge_id
    finally:
        if own_conn:
            c.close()


def register_declarative_strategy(
    *,
    strategy_id: str,
    name: str,
    config: DeclarativeStrategyConfig | dict[str, Any],
    description: str = "",
    source_kind: Literal["paid_vendor", "academic_paper", "broker_report", "in_house"] = "in_house",
    source_metadata: dict[str, Any] | None = None,
    asset_scope: str = "cn_stock",
    status: Literal["draft", "testing", "validated", "production_paper", "deprecated"] = "testing",
) -> dict[str, Any]:
    """Freeze an immutable declarative strategy version and auto-populate lineage DAG edges."""
    sid = str(strategy_id).strip()
    if not sid:
        raise ValueError("strategy_id must be non-empty")

    cfg_obj = (
        config
        if isinstance(config, DeclarativeStrategyConfig)
        else DeclarativeStrategyConfig.model_validate(config)
    )
    cfg_dict = cfg_obj.model_dump()
    cfg_canonical = json.dumps(cfg_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    cfg_sha = hashlib.sha256(cfg_canonical.encode("utf-8")).hexdigest()
    now = utc_now_iso()

    conn = get_conn()
    try:
        version = _next_strategy_version(conn, sid)

        # Resolve upstream factor versions (from combine_config.factors + factor_gates)
        upstream_factors: list[dict[str, str]] = []
        seen_upstream: set[tuple[str, str, str]] = set()

        def _resolve_fver(fid: str, explicit_ver: str | None) -> str:
            if explicit_ver:
                return explicit_ver
            row = conn.execute(
                "SELECT active_version FROM quant_factor_v1 WHERE factor_id = ?",
                (fid,),
            ).fetchone()
            return str(row["active_version"]) if (row and row["active_version"]) else "v1"

        for fspec in cfg_obj.combine_config.factors:
            fver = _resolve_fver(fspec.factor_id, fspec.factor_version)
            key = (fspec.factor_id, fver, "combine")
            if key not in seen_upstream:
                seen_upstream.add(key)
                upstream_factors.append({"factor_id": fspec.factor_id, "version": fver})

        gate_upstream_factors: list[dict[str, Any]] = []
        for gspec in cfg_obj.factor_gates:
            gver = _resolve_fver(gspec.factor_id, gspec.factor_version)
            gate_upstream_factors.append(
                {
                    "factor_id": gspec.factor_id,
                    "version": gver,
                    "direction": gspec.direction,
                    "drop_bottom_pct": gspec.drop_bottom_pct,
                    "nan_policy": gspec.nan_policy,
                }
            )
            key = (gspec.factor_id, gver, "factor_gate")
            if key not in seen_upstream:
                seen_upstream.add(key)
                upstream_factors.append(
                    {"factor_id": gspec.factor_id, "version": gver, "usage": "factor_gate"}
                )

        conn.execute(
            """
            INSERT INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, asset_scope, source_kind,
                source_metadata_json, description, status, active_version, created_at, updated_at
            ) VALUES (?, ?, 'declarative', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                name = excluded.name,
                asset_scope = excluded.asset_scope,
                source_kind = excluded.source_kind,
                source_metadata_json = excluded.source_metadata_json,
                description = excluded.description,
                status = excluded.status,
                active_version = excluded.active_version,
                updated_at = excluded.updated_at
            """,
            (
                sid,
                name.strip(),
                asset_scope,
                source_kind,
                json.dumps(source_metadata or {}, ensure_ascii=False),
                description.strip(),
                status,
                version,
                now,
                now,
            ),
        )

        conn.execute(
            """
            INSERT INTO quant_strategy_version_v1 (
                strategy_id, version, config_json, config_sha256, upstream_factors_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                version,
                json.dumps(cfg_dict, ensure_ascii=False),
                cfg_sha,
                json.dumps(upstream_factors, ensure_ascii=False),
                now,
            ),
        )

        # Auto-write DAG lineage edges: Data -> Factor -> Strategy and Universe -> Strategy
        for uf in upstream_factors:
            if uf.get("usage") == "factor_gate":
                continue
            record_lineage_edge(
                upstream_kind="data_panel",
                upstream_id="pit_panels",
                upstream_version="daily",
                downstream_kind="factor",
                downstream_id=uf["factor_id"],
                downstream_version=uf["version"],
                relation_type="feeds_factor",
                conn=conn,
            )
            record_lineage_edge(
                upstream_kind="factor",
                upstream_id=uf["factor_id"],
                upstream_version=uf["version"],
                downstream_kind="strategy",
                downstream_id=sid,
                downstream_version=version,
                relation_type="uses_factor",
                meta={"combine_method": cfg_obj.combine_config.method},
                conn=conn,
            )

        for gf in gate_upstream_factors:
            record_lineage_edge(
                upstream_kind="data_panel",
                upstream_id="pit_panels",
                upstream_version="daily",
                downstream_kind="factor",
                downstream_id=gf["factor_id"],
                downstream_version=gf["version"],
                relation_type="feeds_factor",
                conn=conn,
            )
            record_lineage_edge(
                upstream_kind="factor",
                upstream_id=gf["factor_id"],
                upstream_version=gf["version"],
                downstream_kind="strategy",
                downstream_id=sid,
                downstream_version=version,
                relation_type="gates_factor",
                meta={
                    "usage": "factor_gate",
                    "direction": gf["direction"],
                    "drop_bottom_pct": gf["drop_bottom_pct"],
                    "nan_policy": gf["nan_policy"],
                },
                conn=conn,
            )

        record_lineage_edge(
            upstream_kind="universe",
            upstream_id=cfg_obj.universe_id,
            upstream_version="",
            downstream_kind="strategy",
            downstream_id=sid,
            downstream_version=version,
            relation_type="uses_universe",
            conn=conn,
        )

        conn.commit()
    finally:
        conn.close()

    return {
        "strategy_id": sid,
        "version": version,
        "name": name.strip(),
        "strategy_kind": "declarative",
        "status": status,
        "config_sha256": cfg_sha,
        "upstream_factors": upstream_factors,
        "universe_id": cfg_obj.universe_id,
        "created_at": now,
    }


def register_python_sdk_strategy(
    *,
    strategy_id: str,
    name: str,
    code: str,
    params: dict[str, Any] | None = None,
    universe_id: str = "HS300",
    description: str = "",
    source_kind: Literal["paid_vendor", "academic_paper", "broker_report", "in_house"] = "in_house",
    source_metadata: dict[str, Any] | None = None,
    asset_scope: str = "cn_stock",
    status: Literal["draft", "testing", "validated", "production_paper", "deprecated"] = "testing",
) -> dict[str, Any]:
    """AST-verify and freeze an immutable Python SDK event-driven strategy version."""
    from app.quant_studio.strategy_sdk import validate_python_strategy_ast

    sid = str(strategy_id).strip()
    if not sid:
        raise ValueError("strategy_id must be non-empty")
    code_sha = validate_python_strategy_ast(code)

    cfg_dict = {
        "paradigm": "python_sdk",
        "universe_id": universe_id,
        "code": code,
        "code_sha256": code_sha,
        "params": dict(params or {}),
    }
    cfg_canonical = json.dumps(cfg_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    cfg_sha = hashlib.sha256(cfg_canonical.encode("utf-8")).hexdigest()
    now = utc_now_iso()

    conn = get_conn()
    try:
        version = _next_strategy_version(conn, sid)
        conn.execute(
            """
            INSERT INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, asset_scope, source_kind,
                source_metadata_json, description, status, active_version, created_at, updated_at
            ) VALUES (?, ?, 'python_event', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                name = excluded.name,
                strategy_kind = 'python_event',
                source_kind = excluded.source_kind,
                source_metadata_json = excluded.source_metadata_json,
                description = excluded.description,
                status = excluded.status,
                active_version = excluded.active_version,
                updated_at = excluded.updated_at
            """,
            (
                sid,
                name.strip(),
                asset_scope,
                source_kind,
                json.dumps(source_metadata or {}, ensure_ascii=False),
                description.strip(),
                status,
                version,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO quant_strategy_version_v1 (
                strategy_id, version, config_json, config_sha256, upstream_factors_json, created_at
            ) VALUES (?, ?, ?, ?, '[]', ?)
            """,
            (sid, version, cfg_canonical, cfg_sha, now),
        )
        record_lineage_edge(
            upstream_kind="universe",
            upstream_id=universe_id,
            upstream_version="",
            downstream_kind="strategy",
            downstream_id=sid,
            downstream_version=version,
            relation_type="filters",
            meta={"paradigm": "python_sdk", "code_sha256": code_sha},
            conn=conn,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "strategy_id": sid,
        "version": version,
        "name": name.strip(),
        "strategy_kind": "python_event",
        "paradigm": "python_sdk",
        "status": status,
        "code_sha256": code_sha,
        "config_sha256": cfg_sha,
        "universe_id": universe_id,
        "created_at": now,
    }


def list_strategies(
    *,
    status: str | None = None,
    strategy_kind: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        where: list[str] = []
        args: list[Any] = []
        if status:
            where.append("s.status = ?")
            args.append(status)
        if strategy_kind:
            where.append("s.strategy_kind = ?")
            args.append(strategy_kind)
        wsql = ("WHERE " + " AND ".join(where)) if where else ""
        rows = conn.execute(
            f"""
            SELECT s.*, v.config_sha256, v.upstream_factors_json
            FROM quant_strategy_v1 s
            LEFT JOIN quant_strategy_version_v1 v
              ON s.strategy_id = v.strategy_id AND s.active_version = v.version
            {wsql}
            ORDER BY s.updated_at DESC
            """,
            args,
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["source_metadata"] = json.loads(item.pop("source_metadata_json", "{}") or "{}")
            item["upstream_factors"] = json.loads(item.pop("upstream_factors_json", "[]") or "[]")
            out.append(item)
        return out
    finally:
        conn.close()


def get_strategy_detail(strategy_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_strategy_v1 WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if row is None:
            return None
        versions = conn.execute(
            "SELECT * FROM quant_strategy_version_v1 WHERE strategy_id = ? ORDER BY created_at DESC",
            (strategy_id,),
        ).fetchall()
        item = dict(row)
        item["source_metadata"] = json.loads(item.pop("source_metadata_json", "{}") or "{}")
        ver_list = []
        for v in versions:
            vd = dict(v)
            vd["config"] = json.loads(vd.pop("config_json", "{}") or "{}")
            vd["upstream_factors"] = json.loads(vd.pop("upstream_factors_json", "[]") or "[]")
            ver_list.append(vd)
        item["versions"] = ver_list
        return item
    finally:
        conn.close()


def load_declarative_strategy(
    strategy_id: str,
    *,
    version: str | None = None,
) -> DeclarativeStrategy:
    detail = get_strategy_detail(strategy_id)
    if detail is None:
        raise KeyError(f"Strategy not found: {strategy_id}")
    target_ver = version or detail.get("active_version")
    matched = next((v for v in detail["versions"] if v["version"] == target_ver), None)
    if matched is None:
        raise KeyError(f"Strategy version not found: {strategy_id}@{target_ver}")
    cfg = DeclarativeStrategyConfig.model_validate(matched["config"])
    return DeclarativeStrategy(
        strategy_id=strategy_id,
        version=str(matched["version"]),
        config=cfg,
    )


def query_lineage_dag(
    kind: str,
    entity_id: str,
    *,
    version: str | None = None,
    direction: Literal["upstream", "downstream", "both"] = "both",
    max_depth: int = 5,
) -> dict[str, Any]:
    """Traverse ``quant_lineage_edge_v1`` forward and/or backward to build a complete DAG."""
    conn = get_conn()
    try:
        all_edges = [dict(r) for r in conn.execute("SELECT * FROM quant_lineage_edge_v1").fetchall()]
    finally:
        conn.close()

    def _node_key(k: str, eid: str, ver: str) -> str:
        return f"{k}:{eid}@{ver}" if ver else f"{k}:{eid}"

    def _matches_seed(k: str, eid: str, ver: str) -> bool:
        if k != kind or eid != entity_id:
            return False
        if version is not None and version != "" and ver != version:
            return False
        return True

    # Find matching seed node keys present in edges (plus explicit root)
    seeds: set[tuple[str, str, str]] = set()
    for e in all_edges:
        if _matches_seed(e["upstream_kind"], e["upstream_id"], e["upstream_version"]):
            seeds.add((e["upstream_kind"], e["upstream_id"], e["upstream_version"]))
        if _matches_seed(e["downstream_kind"], e["downstream_id"], e["downstream_version"]):
            seeds.add((e["downstream_kind"], e["downstream_id"], e["downstream_version"]))
    if not seeds:
        seeds.add((kind, entity_id, version or ""))

    nodes: dict[str, dict[str, Any]] = {}
    collected_edges: dict[str, dict[str, Any]] = {}
    upstream_keys: set[str] = set()
    downstream_keys: set[str] = set()

    for s in seeds:
        sk = _node_key(*s)
        nodes[sk] = {"node_key": sk, "kind": s[0], "id": s[1], "version": s[2], "role": "root"}

    def _bfs(walk_dir: Literal["upstream", "downstream"]) -> None:
        q: deque[tuple[tuple[str, str, str], int]] = deque((s, 0) for s in seeds)
        visited: set[tuple[str, str, str]] = set(seeds)
        while q:
            cur, depth = q.popleft()
            if depth >= max_depth:
                continue
            for e in all_edges:
                u = (e["upstream_kind"], e["upstream_id"], e["upstream_version"])
                d = (e["downstream_kind"], e["downstream_id"], e["downstream_version"])
                if walk_dir == "upstream" and d == cur:
                    ek = e["edge_id"]
                    collected_edges[ek] = {
                        "edge_id": ek,
                        "source": _node_key(*u),
                        "target": _node_key(*d),
                        "relation_type": e["relation_type"],
                        "meta": json.loads(e.get("meta_json") or "{}"),
                    }
                    uk = _node_key(*u)
                    upstream_keys.add(uk)
                    nodes.setdefault(uk, {"node_key": uk, "kind": u[0], "id": u[1], "version": u[2], "role": "upstream"})
                    if u not in visited:
                        visited.add(u)
                        q.append((u, depth + 1))
                elif walk_dir == "downstream" and u == cur:
                    ek = e["edge_id"]
                    collected_edges[ek] = {
                        "edge_id": ek,
                        "source": _node_key(*u),
                        "target": _node_key(*d),
                        "relation_type": e["relation_type"],
                        "meta": json.loads(e.get("meta_json") or "{}"),
                    }
                    dk = _node_key(*d)
                    downstream_keys.add(dk)
                    nodes.setdefault(dk, {"node_key": dk, "kind": d[0], "id": d[1], "version": d[2], "role": "downstream"})
                    if d not in visited:
                        visited.add(d)
                        q.append((d, depth + 1))

    if direction in {"upstream", "both"}:
        _bfs("upstream")
    if direction in {"downstream", "both"}:
        _bfs("downstream")

    return {
        "root": {"kind": kind, "id": entity_id, "version": version or ""},
        "direction": direction,
        "nodes": list(nodes.values()),
        "edges": list(collected_edges.values()),
        "upstream_count": len(upstream_keys),
        "downstream_count": len(downstream_keys),
    }
