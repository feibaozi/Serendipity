"""Strategy Registry & Data -> Factor -> Strategy -> Run Lineage DAG service."""
from __future__ import annotations

from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any, Literal
import uuid

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.declarative_strategy import DeclarativeStrategy, DeclarativeStrategyConfig
from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities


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
            SELECT s.*, v.config_sha256, v.upstream_factors_json, v.config_json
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
            meta = json.loads(item.pop("source_metadata_json", "{}") or "{}")
            item["source_metadata"] = meta
            item["upstream_factors"] = json.loads(item.pop("upstream_factors_json", "[]") or "[]")
            raw_cfg = item.pop("config_json", None)
            parsed_cfg: dict[str, Any] = {}
            if raw_cfg:
                try:
                    tmp = json.loads(raw_cfg)
                    if isinstance(tmp, dict):
                        parsed_cfg = tmp
                except Exception:
                    parsed_cfg = {}
            if item.get("strategy_kind") == "multi_pod" and raw_cfg:
                item["multipod_summary"] = parsed_cfg or None
            has_decl_ver = bool(parsed_cfg and (parsed_cfg.get("combine_config") or parsed_cfg.get("universe_id")))
            item["capabilities"] = resolve_strategy_capabilities(
                strategy_kind=item.get("strategy_kind"),
                asset_scope=item.get("asset_scope"),
                strategy_id=item.get("strategy_id"),
                universe_id=str(parsed_cfg.get("universe_id") or "") or None,
                source_metadata=meta,
                has_declarative_version=has_decl_ver,
            )
            out.append(item)
        return out
    finally:
        conn.close()


ALLOWED_STRATEGY_STATUSES: tuple[str, ...] = (
    "draft",
    "testing",
    "validated",
    "production_paper",
    "deprecated",
)


class StrategyDeleteBlockedError(ValueError):
    """Raised when deleting a strategy violates an active paper-portfolio guardrail."""

    def __init__(
        self,
        message: str,
        *,
        reason_code: str,
        blocking_portfolios: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.blocking_portfolios = blocking_portfolios or []


def register_multipod_strategy(
    *,
    multipod_id: str,
    name: str,
    allocation_method: str,
    rebalance_mode: str,
    run_ids: list[str],
    weights: dict[str, float],
    kpis: dict[str, Any],
    status: str = "testing",
    created_at: str | None = None,
) -> dict[str, Any]:
    """Idempotently register or update a Multi-Pod portfolio inside quant_strategy_v1."""
    sid = f"mp_{multipod_id}"
    now = created_at or utc_now_iso()
    cfg_obj = {
        "multipod_id": multipod_id,
        "allocation_method": allocation_method,
        "rebalance_mode": rebalance_mode,
        "run_ids": list(run_ids),
        "weights": dict(weights),
        "kpis": {
            "annual_return": kpis.get("annual_return"),
            "sharpe": kpis.get("sharpe"),
            "max_drawdown": kpis.get("max_drawdown"),
            "avg_exposure": kpis.get("avg_exposure"),
            "trading_days": kpis.get("trading_days"),
            "lookahead_free": kpis.get("lookahead_free"),
        },
    }
    cfg_canonical = json.dumps(cfg_obj, sort_keys=True, ensure_ascii=False)
    cfg_sha = hashlib.sha256(cfg_canonical.encode("utf-8")).hexdigest()
    ann = kpis.get("annual_return")
    mdd = kpis.get("max_drawdown")
    sh = kpis.get("sharpe")
    desc = (
        f"Multi-Pod 组合（{len(run_ids)} 子策略 · {allocation_method}/{rebalance_mode}）"
        + (
            f"：年化 {float(ann) * 100:+.2f}% · 夏普 {float(sh):.2f} · 最大回撤 {float(mdd) * 100:.2f}%"
            if isinstance(ann, (int, float)) and isinstance(mdd, (int, float)) and isinstance(sh, (int, float))
            else ""
        )
    )
    meta_obj = {
        "multipod_id": multipod_id,
        "pod_count": len(run_ids),
        "allocation_method": allocation_method,
        "rebalance_mode": rebalance_mode,
        "kpis": cfg_obj["kpis"],
    }

    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT status, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        eff_status = str(existing["status"]) if existing is not None else status
        if existing is not None:
            prev_meta = json.loads(existing["source_metadata_json"] or "{}")
            if isinstance(prev_meta, dict):
                prev_meta.update(meta_obj)
                meta_obj = prev_meta

        conn.execute(
            """
            INSERT INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, asset_scope, source_kind,
                source_metadata_json, description, status, active_version, created_at, updated_at
            ) VALUES (?, ?, 'multi_pod', 'multi_asset', 'in_house', ?, ?, ?, 'v1', ?, ?)
            ON CONFLICT(strategy_id) DO UPDATE SET
                name = excluded.name,
                source_metadata_json = excluded.source_metadata_json,
                description = excluded.description,
                status = excluded.status,
                active_version = 'v1',
                updated_at = excluded.updated_at
            """,
            (
                sid,
                name.strip() or f"Multi-Pod {multipod_id}",
                json.dumps(meta_obj, ensure_ascii=False),
                desc,
                eff_status,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO quant_strategy_version_v1 (
                strategy_id, version, config_json, config_sha256, upstream_factors_json, created_at
            ) VALUES (?, 'v1', ?, ?, '[]', ?)
            ON CONFLICT(strategy_id, version) DO UPDATE SET
                config_json = excluded.config_json,
                config_sha256 = excluded.config_sha256
            """,
            (sid, cfg_canonical, cfg_sha, now),
        )
        for rid in run_ids:
            record_lineage_edge(
                upstream_kind="backtest_run",
                upstream_id=str(rid),
                upstream_version="",
                downstream_kind="strategy",
                downstream_id=sid,
                downstream_version="v1",
                relation_type="composes_multipod",
                meta={"multipod_id": multipod_id, "allocation_method": allocation_method},
                conn=conn,
            )
        conn.commit()
    finally:
        conn.close()

    return {"strategy_id": sid, "multipod_id": multipod_id, "status": eff_status}


ALLOWED_STRATEGY_ROLES = frozenset({"core", "satellite", "hedge", "observe"})


def update_strategy_status(
    strategy_id: str,
    *,
    status: str,
    curated_note: str | None = None,
    strategy_role: str | None = None,
    study_note: str | None = None,
) -> dict[str, Any]:
    """Promote, demote, or archive a strategy (zero migration via quant_strategy_v1.status & source_metadata_json)."""
    sid = str(strategy_id).strip()
    if status not in ALLOWED_STRATEGY_STATUSES:
        raise ValueError(f"Unsupported strategy status: {status}")
    if strategy_role is not None and strategy_role != "" and strategy_role not in ALLOWED_STRATEGY_ROLES:
        raise ValueError(f"Unsupported strategy_role: {strategy_role}")

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT strategy_id, name, strategy_kind, status, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Strategy not found: {sid}")

        meta = json.loads(row["source_metadata_json"] or "{}")
        if not isinstance(meta, dict):
            meta = {}
        now = utc_now_iso()
        if curated_note is not None:
            meta["curated_note"] = str(curated_note).strip()[:300]
        if strategy_role is not None:
            if strategy_role == "":
                meta.pop("strategy_role", None)
            else:
                meta["strategy_role"] = strategy_role
        if study_note is not None:
            meta["study_note"] = str(study_note).strip()[:1000]
        if status in ("validated", "production_paper"):
            meta["curated_at"] = now

        conn.execute(
            """
            UPDATE quant_strategy_v1
            SET status = ?, source_metadata_json = ?, updated_at = ?
            WHERE strategy_id = ?
            """,
            (status, json.dumps(meta, ensure_ascii=False), now, sid),
        )
        conn.commit()
        return {
            "strategy_id": sid,
            "name": str(row["name"]),
            "strategy_kind": str(row["strategy_kind"]),
            "previous_status": str(row["status"]),
            "status": status,
            "source_metadata": meta,
            "updated_at": now,
        }
    finally:
        conn.close()


def delete_strategy(
    strategy_id: str,
    *,
    config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Physically delete a strategy, its versions, backtest runs & lake cache.

    Guardrails:
    1. Blocks deletion if occupied by any non-archived paper trading portfolio (HTTP 409).
    2. Never deletes any rows from immutable quant_trial_ledger_v1.
    3. If strategy_kind == 'multi_pod', also removes linked quant_multipod_v1 record.
    """
    sid = str(strategy_id).strip()
    if not sid:
        raise KeyError("Empty strategy_id")
    cfg = config or get_quant_config()

    run_dirs_to_remove: list[str] = []
    deleted_multipod_id: str | None = None
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT strategy_id, name, strategy_kind, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Strategy not found: {sid}")

        # Guard: active / paused paper portfolios
        pp_rows = conn.execute(
            """
            SELECT portfolio_id, name, status
            FROM quant_paper_portfolio_v1
            WHERE strategy_id = ? AND status != 'archived'
            """,
            (sid,),
        ).fetchall()
        if pp_rows:
            blockers = [
                {"portfolio_id": str(r["portfolio_id"]), "name": str(r["name"]), "status": str(r["status"])}
                for r in pp_rows
            ]
            names = "、".join(f"{b['name']}({b['portfolio_id']})" for b in blockers[:5])
            raise StrategyDeleteBlockedError(
                f"策略 '{sid}' 正被活跃模拟盘占用（{names}），请先归档或关闭模拟盘后再删除。",
                reason_code="occupied_by_paper_portfolio",
                blocking_portfolios=blockers,
            )

        # Collect run dirs before CASCADE delete
        run_rows = conn.execute(
            "SELECT run_id, lake_run_rel_dir FROM quant_backtest_run_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchall()
        for rr in run_rows:
            rid = str(rr["run_id"] or "")
            rel = str(rr["lake_run_rel_dir"] or (f"runs/{rid}" if rid else ""))
            if rel:
                run_dirs_to_remove.append(rel)

        if str(row["strategy_kind"] or "") == "multi_pod":
            meta = json.loads(row["source_metadata_json"] or "{}")
            mp_id = str(meta.get("multipod_id") or (sid[3:] if sid.startswith("mp_") else "")).strip()
            if mp_id:
                conn.execute("DELETE FROM quant_multipod_v1 WHERE multipod_id = ?", (mp_id,))
                deleted_multipod_id = mp_id

        conn.execute(
            """
            DELETE FROM quant_lineage_edge_v1
            WHERE (upstream_kind = 'strategy' AND upstream_id = ?)
               OR (downstream_kind = 'strategy' AND downstream_id = ?)
            """,
            (sid, sid),
        )
        conn.execute("DELETE FROM quant_strategy_v1 WHERE strategy_id = ?", (sid,))
        conn.commit()
    finally:
        conn.close()

    removed_run_dirs = 0
    try:
        runs_root = cfg.runs_dir.resolve()
        lake_root = cfg.quant_lake_root.resolve()
        for rel in run_dirs_to_remove:
            cand = (lake_root / rel).resolve()
            if cand.parent == runs_root and cand.is_dir():
                shutil.rmtree(cand, ignore_errors=True)
                if not cand.exists():
                    removed_run_dirs += 1
    except Exception:
        pass

    return {
        "deleted": True,
        "strategy_id": sid,
        "removed_backtest_runs": len(run_dirs_to_remove),
        "removed_run_cache_dirs": removed_run_dirs,
        "deleted_multipod_id": deleted_multipod_id,
    }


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
        active_ver_obj = next(
            (v for v in ver_list if v.get("version") == item.get("active_version")),
            ver_list[0] if ver_list else None,
        )
        active_cfg = active_ver_obj.get("config") if isinstance(active_ver_obj, dict) else {}
        if not isinstance(active_cfg, dict):
            active_cfg = {}
        has_decl_ver = bool(active_cfg and (active_cfg.get("combine_config") or active_cfg.get("universe_id")))
        item["capabilities"] = resolve_strategy_capabilities(
            strategy_kind=item.get("strategy_kind"),
            asset_scope=item.get("asset_scope"),
            strategy_id=item.get("strategy_id"),
            universe_id=str(active_cfg.get("universe_id") or "") or None,
            source_metadata=item["source_metadata"],
            has_declarative_version=has_decl_ver,
        )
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
