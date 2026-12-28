"""Unified 5-intake Factor Registry service (version freezing, lifecycle transitions & Parquet cache)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
from time import perf_counter
from typing import Any

import polars as pl

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import (
    AssetClass,
    DataFreq,
    FactorComputeMode,
    FactorLifecycleStatus,
    FactorOutputGranularity,
    FactorSourceKind,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dsl_engine import evaluate_dsl_factor
from app.quant_studio.external_import import import_external_factor_file
from app.quant_studio.factor_auditor import run_full_factor_audit
from app.quant_studio.factor_catalog_qdc import (
    CLASSIC_PREBUILT_FACTOR_SPECS,
    LITE_BARRA_STYLE_IDS,
    LITE_BARRA_STYLE_SPECS,
    compute_lite_barra_styles,
    extract_qdc_native_factor,
    materialize_classic_prebuilt_factors,
    materialize_lite_barra_styles,
)
from app.quant_studio.factor_dossier import (
    build_and_persist_factor_dossier,
    extract_factor_dossier_fields,
    get_current_pit_watermark,
)
from app.quant_studio.python_runner import compute_code_sha256, run_python_factor_isolated
from app.quant_studio.serendipity_factors import compute_serendipity_template_factor


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"testing", "validated", "deprecated"},
    "testing": {"draft", "validated", "deprecated"},
    "validated": {"testing", "production_paper", "deprecated"},
    "production_paper": {"validated", "deprecated"},
    "deprecated": {"draft", "testing"},
}


def _next_version_label(conn: Any, factor_id: str) -> str:
    rows = conn.execute(
        "SELECT version FROM quant_factor_version_v1 WHERE factor_id = ?",
        (factor_id,),
    ).fetchall()
    max_n = 0
    for r in rows:
        v = str(r["version"] or "")
        if v.startswith("v") and v[1:].isdigit():
            max_n = max(max_n, int(v[1:]))
    return f"v{max_n + 1}"


def _write_factor_parquet(
    config: QuantStudioConfig,
    factor_id: str,
    version: str,
    df: pl.DataFrame,
) -> str:
    config.ensure_lake_dirs()
    fdir = config.factors_dir / factor_id
    fdir.mkdir(parents=True, exist_ok=True)
    out_path = fdir / f"{version}.parquet"
    tmp_path = fdir / f".{version}.parquet.tmp"
    clean = df.select(
        pl.col("trade_day").cast(pl.Utf8),
        pl.col("instrument_id").cast(pl.Utf8),
        pl.col("raw_value").cast(pl.Float64),
    ).sort(["trade_day", "instrument_id"])
    clean.write_parquet(tmp_path, compression="zstd")
    os.replace(tmp_path, out_path)
    return str(out_path.relative_to(config.quant_lake_root).as_posix())


def _load_reference_factors_for_redundancy(
    config: QuantStudioConfig,
    exclude_factor_id: str,
    max_refs: int = 8,
) -> dict[str, pl.DataFrame]:
    refs: dict[str, pl.DataFrame] = {}
    # 1. Include already validated factors from DB
    try:
        conn = get_conn()
        try:
            rows = conn.execute(
                """
                SELECT f.factor_id, v.parquet_rel_path
                FROM quant_factor_v1 f
                JOIN quant_factor_version_v1 v
                  ON f.factor_id = v.factor_id AND f.active_version = v.version
                WHERE f.status IN ('validated', 'production_paper')
                  AND f.factor_id <> ?
                  AND v.parquet_rel_path IS NOT NULL
                ORDER BY f.updated_at DESC
                LIMIT ?
                """,
                (exclude_factor_id, max_refs),
            ).fetchall()
            for r in rows:
                p = config.quant_lake_root / str(r["parquet_rel_path"])
                if p.is_file():
                    refs[str(r["factor_id"])] = pl.read_parquet(p)
        finally:
            conn.close()
    except Exception:
        pass

    # 2. Supplement with cached Lite-Barra styles if room remains
    for sid in LITE_BARRA_STYLE_IDS:
        if len(refs) >= max_refs:
            break
        if sid == exclude_factor_id or sid in refs:
            continue
        p = config.factors_dir / sid / "v1.parquet"
        if p.is_file():
            refs[sid] = pl.read_parquet(p)
    return refs


def _compute_by_mode(
    *,
    compute_mode: str,
    code_or_expr: str,
    params: dict[str, Any],
    provider: QdcDuckDbPanelProvider,
    factor_id: str,
    version: str,
    start_date: str | None = None,
    end_date: str | None = None,
    timeout_seconds: float = 60.0,
    max_memory_mb: int = 2048,
    persist_external: bool = False,
) -> tuple[pl.DataFrame, pl.DataFrame | None, Any, dict[str, Any]]:
    """Compute factor values + return ``(factor_df, base_panel, recompute_fn, extra_meta)``."""
    mode = FactorComputeMode(compute_mode)
    t0 = perf_counter()

    if mode == FactorComputeMode.DSL:
        panel = provider.get_panel(start_date=start_date, end_date=end_date)
        df = evaluate_dsl_factor(code_or_expr, panel)
        recompute_fn = lambda trunc_panel, _cutoff: evaluate_dsl_factor(code_or_expr, trunc_panel)
        return df, panel, recompute_fn, {
            "compute_elapsed_seconds": perf_counter() - t0,
            "code_sha256": compute_code_sha256(code_or_expr),
        }

    if mode == FactorComputeMode.PYTHON_CODE:
        panel = provider.get_panel(start_date=start_date, end_date=end_date)
        idx_ret = provider.get_index_returns("000300.XSHG", start_date=start_date, end_date=end_date)
        df, prof = run_python_factor_isolated(
            code_or_expr,
            panel,
            params=params,
            index_returns=idx_ret,
            config=provider.config,
            timeout_seconds=timeout_seconds,
            max_memory_mb=max_memory_mb,
        )

        def _recompute_py(trunc_panel: pl.DataFrame, cutoff_day: str) -> pl.DataFrame:
            idx_sub = idx_ret.filter(pl.col("trade_day") <= cutoff_day) if not idx_ret.is_empty() else idx_ret
            res_df, _ = run_python_factor_isolated(
                code_or_expr,
                trunc_panel,
                params=params,
                index_returns=idx_sub,
                config=provider.config,
                timeout_seconds=timeout_seconds,
                max_memory_mb=max_memory_mb,
            )
            return res_df

        return df, panel, _recompute_py, {
            "compute_elapsed_seconds": prof["elapsed_seconds"],
            "peak_memory_mb": prof["peak_memory_mb"],
            "code_sha256": prof["code_sha256"],
            "python_profile": prof,
        }

    if mode == FactorComputeMode.QDC_NATIVE:
        sku = str(params.get("sku") or "").strip()
        column = str(params.get("column") or "").strip()
        if not sku or not column:
            if "." in code_or_expr:
                sku, column = code_or_expr.split(".", 1)
            elif ":" in code_or_expr:
                sku, column = code_or_expr.split(":", 1)
        if not sku or not column:
            raise ValueError("qdc_native mode requires params.sku & params.column (or code_or_expr='sku.column')")
        panel = provider.get_panel(start_date=start_date, end_date=end_date, columns=["trade_day", "instrument_id", "is_tradable"])
        df = extract_qdc_native_factor(sku, column, provider, start_date=start_date, end_date=end_date)
        recompute_fn = lambda _tp, cutoff: extract_qdc_native_factor(
            sku, column, provider, start_date=start_date, end_date=cutoff
        )
        expr_sig = f"qdc_native:{sku}.{column}"
        return df, panel, recompute_fn, {
            "compute_elapsed_seconds": perf_counter() - t0,
            "code_sha256": compute_code_sha256(expr_sig),
        }

    if mode == FactorComputeMode.EXTERNAL_PARQUET:
        file_path = str(params.get("file_path") or code_or_expr).strip()
        if not file_path:
            raise ValueError("external_parquet mode requires params.file_path or code_or_expr")
        panel = provider.get_panel(
            start_date=start_date,
            end_date=end_date,
            columns=["trade_day", "instrument_id", "is_tradable"],
        )
        df, imp_report = import_external_factor_file(
            file_path,
            provider,
            factor_id=factor_id,
            version=version,
            date_col=params.get("date_col"),
            symbol_col=params.get("symbol_col"),
            value_col=params.get("value_col"),
            persist_to_lake=persist_external,
        )
        return df, panel, None, {
            "compute_elapsed_seconds": perf_counter() - t0,
            "code_sha256": imp_report["source_sha256"],
            "external_import": imp_report,
            "external_static_only": True,
        }

    if mode == FactorComputeMode.SERENDIPITY_TEMPLATE:
        template_id = str(params.get("template_id") or code_or_expr).strip()
        panel = provider.get_panel(
            start_date=start_date,
            end_date=end_date,
            columns=[
                "trade_day",
                "instrument_id",
                "hfq_close",
                "ret_1d",
                "amount_yuan",
                "main_net_inflow",
                "main_net_inflow_ratio",
                "sw_l1_code",
                "is_tradable",
            ],
        )
        df, tmpl_meta = compute_serendipity_template_factor(
            template_id,
            provider,
            panel=panel,
            params=params,
            start_date=start_date,
            end_date=end_date,
        )

        def _recompute_tmpl(trunc_panel: pl.DataFrame, cutoff_day: str) -> pl.DataFrame:
            sub_df, _ = compute_serendipity_template_factor(
                template_id,
                provider,
                panel=trunc_panel,
                params=params,
                start_date=start_date,
                end_date=cutoff_day,
            )
            return sub_df

        sig = json.dumps({"template_id": template_id, "params": params}, sort_keys=True)
        return df, panel, _recompute_tmpl, {
            "compute_elapsed_seconds": perf_counter() - t0,
            "code_sha256": compute_code_sha256(sig),
            "template_meta": tmpl_meta,
        }

    raise ValueError(f"Unsupported compute_mode: {compute_mode}")


def dry_run_factor(
    *,
    compute_mode: str,
    code_or_expr: str,
    params: dict[str, Any] | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    run_audit: bool = True,
    timeout_seconds: float = 60.0,
    max_memory_mb: int = 2048,
) -> dict[str, Any]:
    """Compute and audit a factor without writing to SQLite or factor cache."""
    prov = provider or QdcDuckDbPanelProvider()
    df, panel, recompute_fn, meta = _compute_by_mode(
        compute_mode=compute_mode,
        code_or_expr=code_or_expr,
        params=params or {},
        provider=prov,
        factor_id="__dry_run__",
        version="v0",
        start_date=start_date,
        end_date=end_date,
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        persist_external=False,
    )

    audit: dict[str, Any] | None = None
    if run_audit:
        refs = _load_reference_factors_for_redundancy(prov.config, exclude_factor_id="__dry_run__")
        audit = run_full_factor_audit(
            df,
            panel=panel,
            recompute_fn=recompute_fn,
            reference_factors=refs,
            compute_elapsed_seconds=float(meta.get("compute_elapsed_seconds", 0.0)),
            peak_memory_mb=meta.get("peak_memory_mb"),
            external_static_only=bool(meta.get("external_static_only", False)),
        )

    preview_rows = df.filter(pl.col("raw_value").is_finite()).tail(20).to_dicts()
    return {
        "compute_mode": compute_mode,
        "code_sha256": meta["code_sha256"],
        "row_count": df.height,
        "valid_rows": int(df["raw_value"].is_finite().sum()) if not df.is_empty() else 0,
        "preview": preview_rows,
        "audit": audit,
        "meta": {k: v for k, v in meta.items() if k not in {"code_sha256"}},
    }


def register_factor(
    *,
    factor_id: str,
    name: str,
    compute_mode: str,
    code_or_expr: str = "",
    category: str = "custom",
    input_freq: str = DataFreq.D1.value,
    asset_scope: str = AssetClass.CN_STOCK.value,
    output_granularity: str = FactorOutputGranularity.CROSS_SECTIONAL.value,
    source_kind: str = FactorSourceKind.IN_HOUSE.value,
    source_metadata: dict[str, Any] | None = None,
    hypothesis: str = "",
    params: dict[str, Any] | None = None,
    direction: int = 1,
    provider: QdcDuckDbPanelProvider | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    timeout_seconds: float = 60.0,
    max_memory_mb: int = 2048,
    auto_promote_if_passed: bool = False,
    auto_build_dossier: bool = True,
    force_draft_status: bool = False,
) -> dict[str, Any]:
    """Compute, audit via 4-gate security/lookahead checks, freeze version, and persist factor."""
    prov = provider or QdcDuckDbPanelProvider()
    norm_fid = str(factor_id).strip()
    if not norm_fid:
        raise ValueError("factor_id must be non-empty")
    norm_dir = -1 if int(direction) < 0 else 1

    conn = get_conn()
    try:
        version = _next_version_label(conn, norm_fid)
    finally:
        conn.close()

    df, panel, recompute_fn, meta = _compute_by_mode(
        compute_mode=compute_mode,
        code_or_expr=code_or_expr,
        params=params or {},
        provider=prov,
        factor_id=norm_fid,
        version=version,
        start_date=start_date,
        end_date=end_date,
        timeout_seconds=timeout_seconds,
        max_memory_mb=max_memory_mb,
        persist_external=True,
    )

    refs = _load_reference_factors_for_redundancy(prov.config, exclude_factor_id=norm_fid)
    audit = run_full_factor_audit(
        df,
        panel=panel,
        recompute_fn=recompute_fn,
        reference_factors=refs,
        compute_elapsed_seconds=float(meta.get("compute_elapsed_seconds", 0.0)),
        peak_memory_mb=meta.get("peak_memory_mb"),
        external_static_only=bool(meta.get("external_static_only", False)),
    )

    # Persist Parquet cache only when lookahead passed (blocked factors never pollute cache as usable)
    parquet_rel_path: str | None = None
    if audit["lookahead_passed"]:
        if meta.get("external_import", {}).get("parquet_rel_path"):
            parquet_rel_path = meta["external_import"]["parquet_rel_path"]
        else:
            parquet_rel_path = _write_factor_parquet(prov.config, norm_fid, version, df)

    now = utc_now_iso()
    if force_draft_status:
        initial_status = FactorLifecycleStatus.DRAFT.value
    else:
        initial_status = (
            FactorLifecycleStatus.VALIDATED.value
            if (auto_promote_if_passed and audit["lookahead_passed"] and audit["audit_status"] != "blocked")
            else (FactorLifecycleStatus.TESTING.value if audit["lookahead_passed"] else FactorLifecycleStatus.DRAFT.value)
        )

    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT factor_id, source_metadata_json FROM quant_factor_v1 WHERE factor_id = ?",
            (norm_fid,),
        ).fetchone()
        if existing is None:
            merged_source_meta = dict(source_metadata or {})
            conn.execute(
                """
                INSERT INTO quant_factor_v1 (
                    factor_id, name, category, compute_mode, input_freq, asset_scope,
                    output_granularity, source_kind, source_metadata_json, hypothesis,
                    direction, status, active_version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    norm_fid,
                    name,
                    category,
                    compute_mode,
                    input_freq,
                    asset_scope,
                    output_granularity,
                    source_kind,
                    json.dumps(merged_source_meta, ensure_ascii=False),
                    hypothesis,
                    norm_dir,
                    initial_status,
                    version if audit["lookahead_passed"] else None,
                    now,
                    now,
                ),
            )
        else:
            prev_meta = json.loads(existing["source_metadata_json"] or "{}")
            if not isinstance(prev_meta, dict):
                prev_meta = {}
            merged_source_meta = dict(source_metadata or {})
            for role_key in (
                "usage_role",
                "usage_role_source",
                "usage_role_reason",
                "usage_role_updated_at",
                "auto_suggested_role",
                "auto_role_reason",
            ):
                if role_key in prev_meta and role_key not in merged_source_meta:
                    merged_source_meta[role_key] = prev_meta[role_key]
            conn.execute(
                """
                UPDATE quant_factor_v1
                SET name = ?, category = ?, compute_mode = ?, source_kind = ?,
                    source_metadata_json = ?, hypothesis = ?, direction = ?,
                    active_version = CASE WHEN ? = 1 THEN ? ELSE active_version END,
                    updated_at = ?
                WHERE factor_id = ?
                """,
                (
                    name,
                    category,
                    compute_mode,
                    source_kind,
                    json.dumps(merged_source_meta, ensure_ascii=False),
                    hypothesis,
                    norm_dir,
                    1 if audit["lookahead_passed"] else 0,
                    version,
                    now,
                    norm_fid,
                ),
            )

        conn.execute(
            """
            INSERT INTO quant_factor_version_v1 (
                factor_id, version, code_or_expr, code_sha256, params_json,
                parquet_rel_path, audit_status, lookahead_passed, audit_report_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                norm_fid,
                version,
                code_or_expr,
                meta["code_sha256"],
                json.dumps(params or {}, ensure_ascii=False),
                parquet_rel_path,
                audit["audit_status"],
                1 if audit["lookahead_passed"] else 0,
                json.dumps(audit, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    dossier_fields: dict[str, Any] = {}
    dossier_warning: str | None = None
    if auto_build_dossier and audit["lookahead_passed"] and parquet_rel_path:
        try:
            d_res = build_and_persist_factor_dossier(
                norm_fid,
                version=version,
                include_orthogonality=True,
                provider=prov,
                force=True,
            )
            dossier_fields = {
                "usage_role": d_res.get("usage_role"),
                "usage_role_source": d_res.get("usage_role_source"),
                "usage_role_reason": d_res.get("usage_role_reason"),
                "auto_suggested_role": d_res.get("auto_suggested_role"),
                "intake_dossier": d_res.get("intake_dossier"),
                "dossier_stale": d_res.get("dossier_stale"),
                "pit_watermark": d_res.get("pit_watermark"),
            }
        except Exception as exc:
            dossier_warning = f"auto_build_dossier degraded: {exc}"

    out_payload: dict[str, Any] = {
        "factor_id": norm_fid,
        "version": version,
        "name": name,
        "category": category,
        "compute_mode": compute_mode,
        "status": initial_status,
        "code_sha256": meta["code_sha256"],
        "parquet_rel_path": parquet_rel_path,
        "audit": audit,
        "created_at": now,
    }
    if dossier_fields:
        out_payload.update(dossier_fields)
    else:
        pit_wm = get_current_pit_watermark(prov)
        fallback_fields = extract_factor_dossier_fields(
            merged_source_meta,
            audit,
            factor_row={"factor_id": norm_fid, "category": category, "compute_mode": compute_mode, "source_kind": source_kind},
            pit_watermark=pit_wm,
        )
        out_payload.update(fallback_fields)
    if dossier_warning:
        out_payload["dossier_warning"] = dossier_warning
    return out_payload


def promote_factor_status(
    factor_id: str,
    target_status: str,
    *,
    version: str | None = None,
) -> dict[str, Any]:
    """Advance factor lifecycle status; HARD-BLOCKS promotion if lookahead gate failed."""
    valid_statuses = {s.value for s in FactorLifecycleStatus}
    if target_status not in valid_statuses:
        raise ValueError(f"Invalid target status: {target_status}")

    conn = get_conn()
    try:
        fac = conn.execute(
            "SELECT * FROM quant_factor_v1 WHERE factor_id = ?", (factor_id,)
        ).fetchone()
        if fac is None:
            raise KeyError(f"Factor not found: {factor_id}")

        current = str(fac["status"])
        if target_status != current and target_status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ValueError(f"Invalid lifecycle transition: {current} -> {target_status}")

        ver_id = version or fac["active_version"]
        if ver_id is None:
            latest = conn.execute(
                "SELECT version FROM quant_factor_version_v1 WHERE factor_id = ? ORDER BY created_at DESC LIMIT 1",
                (factor_id,),
            ).fetchone()
            ver_id = str(latest["version"]) if latest else None

        if target_status in {"validated", "production_paper"}:
            if not ver_id:
                raise PermissionError(f"Cannot promote factor '{factor_id}' without a verified version")
            ver = conn.execute(
                "SELECT audit_status, lookahead_passed FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
                (factor_id, ver_id),
            ).fetchone()
            if ver is None or int(ver["lookahead_passed"]) != 1 or str(ver["audit_status"]) == "blocked":
                raise PermissionError(
                    f"ADR-18 hard block: factor '{factor_id}' ({ver_id}) failed lookahead/security audit "
                    "and cannot be promoted to validated/production_paper"
                )

        now = utc_now_iso()
        conn.execute(
            "UPDATE quant_factor_v1 SET status = ?, active_version = COALESCE(?, active_version), updated_at = ? WHERE factor_id = ?",
            (target_status, ver_id, now, factor_id),
        )
        conn.commit()
        return {
            "factor_id": factor_id,
            "previous_status": current,
            "status": target_status,
            "active_version": ver_id,
            "updated_at": now,
        }
    finally:
        conn.close()


def list_factors(
    *,
    category: str | None = None,
    source_kind: str | None = None,
    status: str | None = None,
    compute_mode: str | None = None,
    usage_role: str | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
) -> list[dict[str, Any]]:
    pit_watermark = get_current_pit_watermark(provider)
    conn = get_conn()
    try:
        where: list[str] = []
        args: list[Any] = []
        if category:
            where.append("f.category = ?")
            args.append(category)
        if source_kind:
            where.append("f.source_kind = ?")
            args.append(source_kind)
        if status:
            where.append("f.status = ?")
            args.append(status)
        if compute_mode:
            where.append("f.compute_mode = ?")
            args.append(compute_mode)
        wsql = ("WHERE " + " AND ".join(where)) if where else ""
        rows = conn.execute(
            f"""
            SELECT f.*,
                   v.audit_status, v.lookahead_passed, v.code_sha256, v.parquet_rel_path,
                   v.audit_report_json,
                   (SELECT rank_icir FROM quant_factor_eval_run_v1 e
                    WHERE e.factor_id = f.factor_id
                    ORDER BY e.created_at DESC LIMIT 1) AS latest_rank_icir,
                   (SELECT rank_ic_mean FROM quant_factor_eval_run_v1 e
                    WHERE e.factor_id = f.factor_id
                    ORDER BY e.created_at DESC LIMIT 1) AS latest_rank_ic_mean
            FROM quant_factor_v1 f
            LEFT JOIN quant_factor_version_v1 v
              ON f.factor_id = v.factor_id AND f.active_version = v.version
            {wsql}
            ORDER BY f.updated_at DESC
            """,
            args,
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["source_metadata"] = json.loads(item.pop("source_metadata_json", "{}") or "{}")
            audit_raw = item.pop("audit_report_json", None)
            audit_dict = json.loads(audit_raw or "{}") if audit_raw else {}
            dossier_fields = extract_factor_dossier_fields(
                item["source_metadata"],
                audit_dict,
                factor_row=item,
                pit_watermark=pit_watermark,
            )
            item.update(dossier_fields)
            item["deletable"] = str(item.get("factor_id") or "") not in LITE_BARRA_STYLE_IDS
            if usage_role and item.get("usage_role") != usage_role:
                continue
            out.append(item)
        return out
    finally:
        conn.close()


def get_factor_detail(
    factor_id: str,
    *,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any] | None:
    pit_watermark = get_current_pit_watermark(provider)
    conn = get_conn()
    try:
        fac = conn.execute(
            "SELECT * FROM quant_factor_v1 WHERE factor_id = ?", (factor_id,)
        ).fetchone()
        if fac is None:
            return None
        versions = conn.execute(
            "SELECT * FROM quant_factor_version_v1 WHERE factor_id = ? ORDER BY created_at DESC",
            (factor_id,),
        ).fetchall()
        item = dict(fac)
        item["source_metadata"] = json.loads(item.pop("source_metadata_json", "{}") or "{}")
        ver_list: list[dict[str, Any]] = []
        active_audit: dict[str, Any] | None = None
        active_ver = item.get("active_version")
        for v in versions:
            vd = dict(v)
            vd["params"] = json.loads(vd.pop("params_json", "{}") or "{}")
            vd["audit_report"] = json.loads(vd.pop("audit_report_json", "{}") or "{}")
            vd["lookahead_passed"] = bool(vd["lookahead_passed"])
            if active_ver and vd.get("version") == active_ver:
                active_audit = vd["audit_report"]
            ver_list.append(vd)
        if active_audit is None and ver_list:
            active_audit = ver_list[0].get("audit_report")
        item["versions"] = ver_list
        item["deletable"] = str(item.get("factor_id") or "") not in LITE_BARRA_STYLE_IDS
        item.update(
            extract_factor_dossier_fields(
                item["source_metadata"],
                active_audit,
                factor_row=item,
                pit_watermark=pit_watermark,
            )
        )
        return item
    finally:
        conn.close()


class FactorDeleteBlockedError(ValueError):
    """Raised when deleting a factor violates a protection or reference guardrail."""

    def __init__(
        self,
        message: str,
        *,
        reason_code: str,
        referencing_strategies: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.referencing_strategies = referencing_strategies or []


def delete_factor(
    factor_id: str,
    *,
    config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Physically delete a non-basis, unreferenced factor and its quant_lake cache.

    Guardrails:
    1. The 8 Lite-Barra risk-model basis factors (style_*) are permanently protected.
    2. Any factor referenced by an existing strategy (ranking or factor_gates) is blocked (409).
    3. Never touches immutable quant_trial_ledger_v1.
    """
    fid = str(factor_id).strip()
    if not fid:
        raise KeyError("Empty factor_id")
    if fid in LITE_BARRA_STYLE_IDS:
        raise FactorDeleteBlockedError(
            f"Lite-Barra 风格底座因子 '{fid}' 为风险归因核心依赖，禁止删除。",
            reason_code="protected_lite_barra_basis",
        )

    cfg = config or get_quant_config()
    conn = get_conn()
    try:
        exists = conn.execute(
            "SELECT factor_id, name FROM quant_factor_v1 WHERE factor_id = ?",
            (fid,),
        ).fetchone()
        if exists is None:
            raise KeyError(f"Factor not found: {fid}")

        # Scan all existing strategy versions for references to this factor
        strat_rows = conn.execute(
            """
            SELECT DISTINCT s.strategy_id, s.name, v.upstream_factors_json, v.config_json
            FROM quant_strategy_v1 s
            LEFT JOIN quant_strategy_version_v1 v ON s.strategy_id = v.strategy_id
            """
        ).fetchall()
        refs: list[dict[str, str]] = []
        seen_sids: set[str] = set()
        for sr in strat_rows:
            sid = str(sr["strategy_id"])
            if sid in seen_sids:
                continue
            hit = False
            try:
                uf = json.loads(sr["upstream_factors_json"] or "[]")
                if any(isinstance(x, dict) and str(x.get("factor_id") or "") == fid for x in uf):
                    hit = True
            except Exception:
                pass
            if not hit:
                try:
                    cobj = json.loads(sr["config_json"] or "{}")
                    comb_f = ((cobj.get("combine_config") or {}).get("factors") or []) if isinstance(cobj, dict) else []
                    gate_f = (cobj.get("factor_gates") or []) if isinstance(cobj, dict) else []
                    if any(isinstance(x, dict) and str(x.get("factor_id") or "") == fid for x in comb_f + gate_f):
                        hit = True
                except Exception:
                    pass
            if hit:
                seen_sids.add(sid)
                refs.append({"strategy_id": sid, "name": str(sr["name"] or sid)})

        if refs:
            names = "、".join(f"{r['name']}({r['strategy_id']})" for r in refs[:5])
            raise FactorDeleteBlockedError(
                f"因子 '{fid}' 正被 {len(refs)} 个策略引用（{names}），请先删除或修改相关策略后再清理。",
                reason_code="referenced_by_strategies",
                referencing_strategies=refs,
            )

        conn.execute(
            """
            DELETE FROM quant_lineage_edge_v1
            WHERE (upstream_kind = 'factor' AND upstream_id = ?)
               OR (downstream_kind = 'factor' AND downstream_id = ?)
            """,
            (fid, fid),
        )
        conn.execute("DELETE FROM quant_factor_v1 WHERE factor_id = ?", (fid,))
        conn.commit()
    finally:
        conn.close()

    # Clean up cached parquet directory strictly inside factors_dir
    removed_cache = False
    try:
        factors_root = cfg.factors_dir.resolve()
        target_dir = (factors_root / fid).resolve()
        if target_dir.parent == factors_root and target_dir.is_dir():
            shutil.rmtree(target_dir, ignore_errors=True)
            removed_cache = not target_dir.exists()
    except Exception:
        removed_cache = False

    return {
        "deleted": True,
        "factor_id": fid,
        "cache_removed": removed_cache,
    }


def load_factor_values(
    factor_id: str,
    *,
    version: str | None = None,
    config: QuantStudioConfig | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pl.DataFrame:
    """Load cached ``(trade_day, instrument_id, raw_value)`` Parquet for a registered factor."""
    cfg = config or get_quant_config()
    rel_path: str | None = None

    conn = get_conn()
    try:
        if version:
            row = conn.execute(
                "SELECT parquet_rel_path FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
                (factor_id, version),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT v.parquet_rel_path
                FROM quant_factor_v1 f
                JOIN quant_factor_version_v1 v
                  ON f.factor_id = v.factor_id AND f.active_version = v.version
                WHERE f.factor_id = ?
                """,
                (factor_id,),
            ).fetchone()
        if row and row["parquet_rel_path"]:
            rel_path = str(row["parquet_rel_path"])
    finally:
        conn.close()

    if rel_path:
        path = cfg.quant_lake_root / rel_path
    else:
        path = cfg.factors_dir / factor_id / f"{version or 'v1'}.parquet"

    if not path.is_file():
        raise FileNotFoundError(f"Cached parquet not found for factor '{factor_id}' ({path})")

    lf = pl.scan_parquet(str(path))
    if start_date:
        lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
    if end_date:
        lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])
    return lf.collect()


def seed_builtin_lite_barra_factors(
    provider: QdcDuckDbPanelProvider,
    *,
    register_in_db: bool = True,
) -> dict[str, Any]:
    """Compute, cache, and optionally register all 8 Lite-Barra base style factors."""
    mat = materialize_lite_barra_styles(provider, version="v1")
    if not register_in_db:
        return mat

    now = utc_now_iso()
    conn = get_conn()
    try:
        for spec in LITE_BARRA_STYLE_SPECS:
            fid = spec["factor_id"]
            rel = mat["styles"][fid]
            sha = hashlib.sha256(f"builtin:lite_barra:{fid}:v1".encode("utf-8")).hexdigest()
            conn.execute(
                """
                INSERT INTO quant_factor_v1 (
                    factor_id, name, category, compute_mode, input_freq, asset_scope,
                    output_granularity, source_kind, source_metadata_json, hypothesis,
                    direction, status, active_version, created_at, updated_at
                ) VALUES (?, ?, ?, 'qdc_native', '1d', 'cn_stock', 'cross_sectional',
                          'qdc_native', '{"builtin":"lite_barra_v1"}', ?, ?, 'validated', 'v1', ?, ?)
                ON CONFLICT(factor_id) DO UPDATE SET
                    name = excluded.name,
                    hypothesis = excluded.hypothesis,
                    active_version = 'v1',
                    status = 'validated',
                    updated_at = excluded.updated_at
                """,
                (fid, spec["name"], spec["category"], spec["hypothesis"], spec["direction"], now, now),
            )
            conn.execute(
                """
                INSERT INTO quant_factor_version_v1 (
                    factor_id, version, code_or_expr, code_sha256, params_json,
                    parquet_rel_path, audit_status, lookahead_passed, audit_report_json, created_at
                ) VALUES (?, 'v1', ?, ?, '{}', ?, 'passed', 1, '{"audit_status":"passed","lookahead_passed":true,"builtin":"lite_barra_v1"}', ?)
                ON CONFLICT(factor_id, version) DO UPDATE SET
                    parquet_rel_path = excluded.parquet_rel_path,
                    audit_status = 'passed',
                    lookahead_passed = 1
                """,
                (fid, f"builtin:{fid}", sha, rel, now),
            )
        conn.commit()
    finally:
        conn.close()
    return mat


def seed_classic_prebuilt_factors(
    provider: QdcDuckDbPanelProvider,
    *,
    register_in_db: bool = True,
) -> dict[str, Any]:
    """Compute, cache, and idempotently register all 12 positive-oriented classic PIT factors."""
    mat = materialize_classic_prebuilt_factors(provider, version="v1")
    if not register_in_db:
        return mat

    now = utc_now_iso()
    conn = get_conn()
    try:
        for spec in CLASSIC_PREBUILT_FACTOR_SPECS:
            fid = spec["factor_id"]
            rel = mat["factors"][fid]
            sha = hashlib.sha256(f"builtin:classic_prebuilt:{fid}:v1".encode("utf-8")).hexdigest()
            conn.execute(
                """
                INSERT INTO quant_factor_v1 (
                    factor_id, name, category, compute_mode, input_freq, asset_scope,
                    output_granularity, source_kind, source_metadata_json, hypothesis,
                    direction, status, active_version, created_at, updated_at
                ) VALUES (?, ?, ?, 'qdc_native', '1d', 'cn_stock', 'cross_sectional',
                          'qdc_native', '{"builtin":"classic_prebuilt_v1"}', ?, ?, 'validated', 'v1', ?, ?)
                ON CONFLICT(factor_id) DO UPDATE SET
                    name = excluded.name,
                    category = excluded.category,
                    hypothesis = excluded.hypothesis,
                    direction = excluded.direction,
                    active_version = 'v1',
                    status = 'validated',
                    updated_at = excluded.updated_at
                """,
                (fid, spec["name"], spec["category"], spec["hypothesis"], spec["direction"], now, now),
            )
            conn.execute(
                """
                INSERT INTO quant_factor_version_v1 (
                    factor_id, version, code_or_expr, code_sha256, params_json,
                    parquet_rel_path, audit_status, lookahead_passed, audit_report_json, created_at
                ) VALUES (?, 'v1', ?, ?, '{}', ?, 'passed', 1, '{"audit_status":"passed","lookahead_passed":true,"builtin":"classic_prebuilt_v1"}', ?)
                ON CONFLICT(factor_id, version) DO UPDATE SET
                    parquet_rel_path = excluded.parquet_rel_path,
                    audit_status = 'passed',
                    lookahead_passed = 1
                """,
                (fid, f"builtin:{fid}", sha, rel, now),
            )
        conn.commit()
    finally:
        conn.close()
    return mat
