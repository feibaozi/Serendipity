"""Factor Role Classification, Intake Dossier Persistence & PIT Watermark Engine (Package QF1).

Strictly 0-LLM (`llm_calls=0`) and zero-schema-migration:
- Role metadata lives in `quant_factor_v1.source_metadata_json`
  (`usage_role`, `usage_role_source`, `usage_role_reason`, `auto_suggested_role`, `auto_role_reason`).
- Compact intake dossier lives in `quant_factor_version_v1.audit_report_json["intake_dossier"]`
  while strictly preserving existing `lookahead` / `ai_memo` / audit keys.
- PIT watermark (`pit_panel_end_date`) is read lightly from `quant_lake/pit_panels/*.parquet`
  to compute `dossier_stale: bool` without re-running diagnostics on read.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from time import perf_counter
from typing import Any, Mapping, Sequence

import polars as pl

from app.db.connection import get_conn
from app.quant_studio.data_provider import QdcDuckDbPanelProvider


FACTOR_USAGE_ROLES: tuple[str, ...] = (
    "ranking_alpha",
    "screening_filter",
    "risk_style",
    "thematic_overlay",
)

FACTOR_USAGE_ROLE_META: dict[str, dict[str, str]] = {
    "ranking_alpha": {
        "role": "ranking_alpha",
        "label": "排座次主攻",
        "en_label": "Ranking Alpha",
        "description": "适合进入多因子线性/动态打分槽，负责全截面排序选出头部超额标的。",
    },
    "screening_filter": {
        "role": "screening_filter",
        "label": "排雷过滤",
        "en_label": "Screening Filter",
        "description": "适合挂入底部淘汰排雷闸门（factor_gates），先剔除尾部劣质/风险标的再打分。",
    },
    "risk_style": {
        "role": "risk_style",
        "label": "风格风险归因",
        "en_label": "Risk Style",
        "description": "传统 Barra 风险风格基准，主要用于组合暴露控制、中性化与事后归因。",
    },
    "thematic_overlay": {
        "role": "thematic_overlay",
        "label": "专题辅助增量",
        "en_label": "Thematic Overlay",
        "description": "产业链图谱/事件/新闻/资金流或局部覆盖因子，适合作为专题增强或条件叠加信号。",
    },
}

_DEFAULT_RISK_STYLE_IDS: frozenset[str] = frozenset(
    {
        "style_beta",
        "style_size",
        "style_resvol",
        "style_liquidity",
        "style_momentum",
    }
)

_VALUATION_STYLE_ALPHA_CANDIDATES: frozenset[str] = frozenset(
    {
        "style_value_bp",
        "style_earnings_yield",
    }
)

_QUALITY_SCREENING_IDS: frozenset[str] = frozenset(
    {
        "classic_roic_quality",
        "classic_roe_deducted",
        "classic_gross_margin",
        "classic_low_debt",
    }
)

_THEMATIC_CATEGORIES: frozenset[str] = frozenset(
    {
        "serendipity_graph",
        "serendipity_news",
        "serendipity_event",
        "serendipity_flow",
        "serendipity_alt",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _is_finite_num(v: Any) -> bool:
    if v is None or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _safe_float(v: Any, digits: int = 6) -> float | None:
    if not _is_finite_num(v):
        return None
    return round(float(v), digits)


def get_current_pit_watermark(provider: QdcDuckDbPanelProvider | None = None) -> str | None:
    """Lightly read the latest trade_day present in quant_lake/pit_panels/*.parquet."""
    prov = provider or QdcDuckDbPanelProvider()
    files = prov._pit_panel_files()
    if not files:
        return None
    try:
        lf = pl.scan_parquet([str(p) for p in files])
        res = lf.select(pl.col("trade_day").max().alias("max_td")).collect()
        if res.is_empty():
            return None
        val = res["max_td"][0]
        return str(val)[:10] if val is not None else None
    except Exception:
        return None


def compute_dossier_stale(
    intake_dossier: Mapping[str, Any] | None,
    pit_watermark: str | None,
) -> bool:
    """Return True when intake_dossier is absent or older than the current PIT panel watermark."""
    if not isinstance(intake_dossier, Mapping) or not intake_dossier:
        return pit_watermark is not None
    dossier_end = intake_dossier.get("pit_panel_end_date")
    if not dossier_end:
        return pit_watermark is not None
    if not pit_watermark:
        return False
    return str(pit_watermark)[:10] > str(dossier_end)[:10]


def _compute_coverage_ratio(
    factor_df: pl.DataFrame | None,
    panel: pl.DataFrame | None,
) -> float | None:
    """Compute non-null finite cross-sectional coverage ratio over factor's active date span (ADR-02)."""
    if factor_df is None or panel is None or factor_df.is_empty() or panel.is_empty():
        return None
    if "trade_day" not in factor_df.columns or "instrument_id" not in factor_df.columns:
        return None
    val_col = "raw_value" if "raw_value" in factor_df.columns else None
    if val_col is None:
        return None

    f_min = factor_df["trade_day"].min()
    f_max = factor_df["trade_day"].max()
    if f_min is None or f_max is None:
        return None

    sub_panel = panel.filter(
        (pl.col("trade_day") >= str(f_min)) & (pl.col("trade_day") <= str(f_max))
    ).select(["trade_day", "instrument_id"]).unique()
    denom = sub_panel.height
    if denom <= 0:
        return None

    valid_f = (
        factor_df.select(["trade_day", "instrument_id", pl.col(val_col).cast(pl.Float64).alias("_v")])
        .filter(pl.col("_v").is_finite())
        .select(["trade_day", "instrument_id"])
        .unique()
    )
    matched = sub_panel.join(valid_f, on=["trade_day", "instrument_id"], how="inner").height
    ratio = max(0.0, min(1.0, float(matched) / float(denom)))
    return _safe_float(ratio, digits=4)


def _extract_quantile_means(diagnostic_result: Mapping[str, Any] | None) -> list[float] | None:
    """Return ordered [Q1, Q2, Q3, Q4, Q5] mean daily returns if all 5 are finite."""
    if not isinstance(diagnostic_result, Mapping):
        return None
    primary_detail = diagnostic_result.get("primary_detail") or {}
    quantiles = primary_detail.get("quantiles") or {}
    mono = quantiles.get("monotonicity") or {}
    q_map = mono.get("quantile_mean_returns")
    if not isinstance(q_map, Mapping):
        ew_sum = (quantiles.get("equal_weight") or {}).get("summary") or {}
        if isinstance(ew_sum, Mapping) and all(f"Q{i}" in ew_sum for i in range(1, 6)):
            q_map = {f"Q{i}": (ew_sum[f"Q{i}"] or {}).get("mean_daily_ret") for i in range(1, 6)}
    if not isinstance(q_map, Mapping):
        return None
    vals: list[float] = []
    for i in range(1, 6):
        v = q_map.get(f"Q{i}")
        if not _is_finite_num(v):
            return None
        vals.append(float(v))
    return vals


def _compute_verdict_from_diagnostic(diag: Mapping[str, Any]) -> tuple[str, str]:
    """Deterministic traffic-light verdict aligned with quantVerdictEngine & ADR-19."""
    groups = diag.get("groups") or []
    primary_grp = next(
        (g for g in groups if g.get("group_key") == "all_a_neutral"),
        groups[0] if groups else {},
    )
    factor_meta = diag.get("factor_meta") or {}
    is_trad = bool(factor_meta.get("is_traditional_baseline", False))
    trading_days = int(diag.get("trading_days") or primary_grp.get("valid_days") or 0)
    short_sample = (
        diag.get("sample_adequacy") == "short_sample_prototype"
        or (0 < trading_days < 250)
    )

    ric = primary_grp.get("rank_ic_mean")
    ricir = primary_grp.get("rank_icir")
    nw_t = primary_grp.get("rank_ic_nw_t")
    mono = primary_grp.get("monotonicity_score")
    c20_ls = primary_grp.get("cost_20bps_ls_annualized_return")

    abs_ic = abs(float(ric)) if _is_finite_num(ric) else None
    abs_icir = abs(float(ricir)) if _is_finite_num(ricir) else None
    abs_t = abs(float(nw_t)) if _is_finite_num(nw_t) else None
    mono_val = abs(float(mono)) if _is_finite_num(mono) else None
    ls20_val = float(c20_ls) if _is_finite_num(c20_ls) else None

    ortho = diag.get("orthogonality") or {}
    ortho_ready = isinstance(ortho, Mapping) and ortho.get("status") == "ready"
    ortho_ret = (ortho.get("ic_comparison") or {}).get("ic_retention_ratio") if ortho_ready else None
    ortho_r2 = ortho.get("mean_ols_r2") if ortho_ready else None
    skin_swap_red = (
        not is_trad
        and ortho_ready
        and _is_finite_num(ortho_ret)
        and float(ortho_ret) < 0.25
        and _is_finite_num(ortho_r2)
        and float(ortho_r2) > 0.60
    )

    if abs_ic is None and abs_icir is None and abs_t is None:
        return "insufficient", "核心 IC / 统计检验指标缺失，暂无法给出可靠性判定。"

    # cost_20bps_ls_annualized_return is computed as Q5 - Q1 (long high raw value, short low raw value).
    # Only enforce ls20_val <= 0 when the factor is empirically positive-oriented (ric >= 0);
    # for negative-oriented factors (e.g. style_liquidity / style_resvol where Q1 >> Q5), Q5 - Q1 < 0 is expected.
    is_emp_negative = _is_finite_num(ric) and float(ric) < 0.0
    ls20_red = (not is_emp_negative) and (ls20_val is not None) and (ls20_val <= 0.0)

    reject_hit = (
        (abs_ic is not None and abs_ic < 0.015)
        or (abs_icir is not None and abs_icir < 0.25)
        or (abs_t is not None and abs_t < 1.96)
        or ls20_red
        or skin_swap_red
    )
    usable_hit = (
        abs_ic is not None
        and abs_ic >= 0.03
        and abs_icir is not None
        and abs_icir >= 0.50
        and abs_t is not None
        and abs_t >= 2.50
        and (mono_val is None or mono_val >= 0.60)
        and not skin_swap_red
    )

    if reject_hit:
        if skin_swap_red:
            return "reject", "疑似传统因子换皮（高 OLS R² 且正交残差留存过低），暂不建议直接入池。"
        return "reject", "核心预测力、统计显著性或费后收益未过门槛，暂不建议直接用于实盘策略。"
    if usable_hit:
        if short_sample:
            return (
                "caution",
                f"因子在近 {trading_days} 日表现达标，但受 ADR-19 短样本门禁约束（< 250 日），暂列为「原型观察」。",
            )
        if is_trad:
            return (
                "usable",
                "传统基础/风格因子信号强度、稳定性与统计显著性均达实战门槛（已豁免换皮拦截）。",
            )
        return "usable", "因子信号强度、稳定性与统计显著性均达 A 股实战门槛，建议纳入策略池。"

    if short_sample:
        return (
            "caution",
            f"因子具备一定选股信号，但当前仅 {trading_days} 日样本（< 250 日），建议谨慎观察。",
        )
    return "caution", "因子具备一定选股信号，但部分指标处于临界区间，建议谨慎观察或复合使用。"


def classify_factor_usage_role(
    factor_row: Mapping[str, Any],
    diagnostic_result: Mapping[str, Any] | None = None,
    *,
    coverage_ratio: float | None = None,
) -> tuple[str, str]:
    """Deterministically classify a factor into one of the 4 standard usage roles (0 LLM).

    Returns ``(role, reason)`` where ``role in FACTOR_USAGE_ROLES``.
    """
    fid = str(factor_row.get("factor_id") or "").strip().lower()
    cat = str(factor_row.get("category") or "").strip().lower()
    diag = diagnostic_result or {}
    groups = list(diag.get("groups") or [])
    primary_grp = next(
        (g for g in groups if g.get("group_key") == "all_a_neutral"),
        groups[0] if groups else {},
    )

    eff_cov = coverage_ratio
    if eff_cov is None and _is_finite_num(diag.get("coverage_ratio")):
        eff_cov = float(diag["coverage_ratio"])

    # 1. Lite-Barra / style_* family -> risk_style by default, except strong monotonic valuation alpha
    if cat == "style_barra" or fid.startswith("style_"):
        if fid in _VALUATION_STYLE_ALPHA_CANDIDATES:
            candidate_groups = [
                g
                for g in groups
                if g.get("group_key")
                in {"all_a_neutral", "hs300_neutral", "zz500_neutral", "zz1000_neutral"}
            ]
            for g in candidate_groups:
                ric = g.get("rank_ic_mean")
                ricir = g.get("rank_icir")
                mono = g.get("monotonicity_score")
                strict = bool(g.get("is_strictly_monotonic", False))
                if (
                    _is_finite_num(ric)
                    and float(ric) > 0.0
                    and _is_finite_num(ricir)
                    and float(ricir) >= 0.35
                    and _is_finite_num(mono)
                    and (float(mono) >= 0.75 or (strict and float(mono) >= 0.60))
                ):
                    return (
                        "ranking_alpha",
                        f"估值风格因子在 {g.get('group_key')} 具备强单调正向预测力（RankICIR={float(ricir):.2f}），归类为排座次主攻。",
                    )
            return (
                "risk_style",
                "Lite-Barra 估值风格因子当前全 A/宽基正向单调性未达强主攻门槛，默认归类为风格风险归因。",
            )
        if fid in _DEFAULT_RISK_STYLE_IDS or cat == "style_barra" or fid.startswith("style_"):
            return (
                "risk_style",
                "Lite-Barra 基础风格因子，默认用于风格风险暴露控制、中性化与组合归因。",
            )

    # 2. Serendipity thematic categories -> thematic_overlay
    if cat in _THEMATIC_CATEGORIES or fid.startswith(
        ("graph_", "news_", "chain_", "earnings_surprise", "etf_passive_flow")
    ):
        return (
            "thematic_overlay",
            f"Serendipity 专题/另类数据因子（category={cat or 'serendipity'}），适合作为主题增强与辅助增量。",
        )

    # 3. Quality / financial soundness factors -> screening_filter (checked BEFORE low-coverage check
    #    so sparse historical quarterly quality items like classic_roe_deducted stay in screening_filter)
    if cat == "quality" or fid in _QUALITY_SCREENING_IDS:
        cov_hint = (
            f"（历史截面覆盖率 {float(eff_cov) * 100:.1f}%，挂入排雷闸门时建议缺失值策略选保守保留）"
            if (eff_cov is not None and _is_finite_num(eff_cov) and float(eff_cov) < 0.35)
            else ""
        )
        return (
            "screening_filter",
            f"质量/财务稳健类因子，核心优势在于识别并淘汰尾部劣质标的，推荐作为排雷过滤闸门{cov_hint}。",
        )

    # 4. Other sparse-coverage factors (< 35%) -> thematic_overlay
    if eff_cov is not None and _is_finite_num(eff_cov) and float(eff_cov) < 0.35:
        return (
            "thematic_overlay",
            f"有效截面覆盖率 {float(eff_cov) * 100:.1f}% < 35%，宜作为局部专题增量而非全市场排座次主攻。",
        )

    # 5. Protect strong monotonic cross-sectional rankers before checking Q1 tail-drag override
    ric_p = primary_grp.get("rank_ic_mean")
    ricir_p = primary_grp.get("rank_icir")
    mono_p = primary_grp.get("monotonicity_score")
    c20_p = primary_grp.get("cost_20bps_ls_annualized_return")
    strong_primary_ranker = (
        _is_finite_num(ricir_p)
        and abs(float(ricir_p)) >= 0.45
        and _is_finite_num(mono_p)
        and abs(float(mono_p)) >= 0.65
        and (
            (_is_finite_num(ric_p) and float(ric_p) < 0.0)
            or (not _is_finite_num(c20_p))
            or float(c20_p) > 0.0
        )
    )
    if strong_primary_ranker:
        return (
            "ranking_alpha",
            f"主池具备强截面单调排位能力（|RankICIR|={abs(float(ricir_p)):.2f}，单调性 {abs(float(mono_p)):.2f}），归类为排座次主攻。",
        )

    # 6. Weak monotonicity with strong worst-quintile (Q1) drag -> screening_filter
    q_means = _extract_quantile_means(diag)
    if q_means is not None and len(q_means) == 5:
        emp_dir = diag.get("suggested_direction")
        if emp_dir not in (-1, 1):
            emp_dir = -1 if (_is_finite_num(ric_p) and float(ric_p) < 0.0) else 1
        # Direction-align so index 0 is the worst 20% tail and index 4 is the best 20% top
        aligned_q = q_means if emp_dir >= 0 else list(reversed(q_means))
        worst_q = aligned_q[0]
        rest_mean = sum(aligned_q[1:]) / 4.0
        mid_mean = sum(aligned_q[1:4]) / 3.0
        top_q = aligned_q[4]

        valid_monos = [
            abs(float(g["monotonicity_score"]))
            for g in groups
            if _is_finite_num(g.get("monotonicity_score"))
        ]
        avg_abs_mono = (sum(valid_monos) / len(valid_monos)) if valid_monos else None
        tail_drag = rest_mean - worst_q
        top_lift = top_q - mid_mean

        if (
            tail_drag > 1e-5
            and tail_drag > max(0.0, top_lift) * 1.25
            and (avg_abs_mono is None or avg_abs_mono < 0.85)
        ):
            return (
                "screening_filter",
                "整体分层单调性偏弱或受换手成本约束，但最差 20% 尾部组显著跑输其余四组均值，更适合作为排雷过滤闸门。",
            )

    # 7. Default: cross-sectional ranking alpha
    if _is_finite_num(ricir_p) and abs(float(ricir_p)) >= 0.25:
        mono_txt = f"，单调性 {float(mono_p):.2f}" if _is_finite_num(mono_p) else ""
        return (
            "ranking_alpha",
            f"具备有效截面排位预测力（|RankICIR|={abs(float(ricir_p)):.2f}{mono_txt}），归类为排座次主攻。",
        )
    return (
        "ranking_alpha",
        "常规全截面选股因子，默认归类为排座次主攻（可结合体检表现按需人工改标）。",
    )


def _compact_groups_summary(groups: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for g in groups:
        out.append(
            {
                "group_key": g.get("group_key"),
                "label": g.get("label"),
                "universe_id": g.get("universe_id"),
                "neutralized": bool(g.get("neutralized", False)),
                "valid_days": int(g.get("valid_days") or 0),
                "avg_stocks": g.get("avg_stocks"),
                "rank_ic_mean": g.get("rank_ic_mean"),
                "rank_icir": g.get("rank_icir"),
                "rank_ic_nw_t": g.get("rank_ic_nw_t"),
                "rank_ic_win_rate": g.get("rank_ic_win_rate"),
                "monotonicity_score": g.get("monotonicity_score"),
                "is_strictly_monotonic": bool(g.get("is_strictly_monotonic", False)),
                "top_turnover_mean": g.get("top_turnover_mean"),
                "ew_ls_annualized_return": g.get("ew_ls_annualized_return"),
                "cost_20bps_ls_annualized_return": g.get("cost_20bps_ls_annualized_return"),
            }
        )
    return out


def _compact_orthogonality_summary(
    ortho: Mapping[str, Any] | None,
    *,
    is_traditional_baseline: bool,
) -> dict[str, Any] | None:
    if not isinstance(ortho, Mapping):
        return None
    status = str(ortho.get("status") or "unavailable")
    if status != "ready":
        return {
            "status": status,
            "reason": ortho.get("reason"),
            "is_traditional_baseline": is_traditional_baseline,
        }
    ic_cmp = ortho.get("ic_comparison") or {}
    top_corr_raw = ortho.get("top_correlated") or []
    top_corr = [
        {
            "column": item.get("column"),
            "abs_corr": item.get("abs_corr"),
            "mean_corr": item.get("mean_corr"),
        }
        for item in top_corr_raw[:3]
        if isinstance(item, Mapping)
    ]
    return {
        "status": "ready",
        "mean_ols_r2": ortho.get("mean_ols_r2"),
        "ic_retention_ratio": ic_cmp.get("ic_retention_ratio"),
        "raw_rank_ic": ic_cmp.get("raw_rank_ic"),
        "residual_rank_ic": ic_cmp.get("residual_rank_ic"),
        "top_correlated": top_corr,
        "is_traditional_baseline": is_traditional_baseline,
    }


def build_compact_intake_dossier(
    factor_row: Mapping[str, Any],
    diagnostic_result: Mapping[str, Any],
    *,
    pit_panel_end_date: str | None,
    coverage_ratio: float | None = None,
) -> dict[str, Any]:
    """Distill a full single-factor diagnostic into a compact, persistent `intake_dossier` dict."""
    from app.quant_studio.factor_diagnostic import is_traditional_baseline_factor

    fid = str(factor_row.get("factor_id") or diagnostic_result.get("factor_id") or "")
    fver = str(
        diagnostic_result.get("factor_version")
        or factor_row.get("active_version")
        or "v1"
    )
    is_trad = bool(
        (diagnostic_result.get("factor_meta") or {}).get(
            "is_traditional_baseline",
            is_traditional_baseline_factor(
                fid,
                category=factor_row.get("category"),
                compute_mode=factor_row.get("compute_mode"),
                source_kind=factor_row.get("source_kind"),
            ),
        )
    )

    verdict_level, verdict_headline = _compute_verdict_from_diagnostic(diagnostic_result)
    auto_role, auto_reason = classify_factor_usage_role(
        factor_row,
        diagnostic_result,
        coverage_ratio=coverage_ratio,
    )

    groups_summary = _compact_groups_summary(diagnostic_result.get("groups") or [])
    primary_grp = next(
        (g for g in groups_summary if g.get("group_key") == "all_a_neutral"),
        groups_summary[0] if groups_summary else {},
    )
    q_means = _extract_quantile_means(diagnostic_result)
    primary_kpis = {
        "rank_ic_mean": primary_grp.get("rank_ic_mean"),
        "rank_icir": primary_grp.get("rank_icir"),
        "rank_ic_nw_t": primary_grp.get("rank_ic_nw_t"),
        "rank_ic_win_rate": primary_grp.get("rank_ic_win_rate"),
        "monotonicity_score": primary_grp.get("monotonicity_score"),
        "is_strictly_monotonic": bool(primary_grp.get("is_strictly_monotonic", False)),
        "top_turnover_mean": primary_grp.get("top_turnover_mean"),
        "cost_20bps_ls_annualized_return": primary_grp.get("cost_20bps_ls_annualized_return"),
        "quantile_mean_returns": (
            {f"Q{i + 1}": _safe_float(q_means[i]) for i in range(5)}
            if q_means is not None
            else None
        ),
    }

    return {
        "schema_version": "v1",
        "factor_id": fid,
        "factor_version": fver,
        "pit_panel_end_date": pit_panel_end_date,
        "computed_at": _utc_now_iso(),
        "start_date": diagnostic_result.get("start_date") or "",
        "end_date": diagnostic_result.get("end_date") or "",
        "trading_days": int(diagnostic_result.get("trading_days") or 0),
        "sample_adequacy": str(diagnostic_result.get("sample_adequacy") or "short_sample_prototype"),
        "verdict_level": verdict_level,
        "verdict_headline": verdict_headline,
        "best_horizon": int(diagnostic_result.get("best_horizon") or 5),
        "best_universe_key": diagnostic_result.get("best_universe_key"),
        "empirical_direction": int(diagnostic_result.get("suggested_direction") or 1),
        "neutralization_retention": diagnostic_result.get("neutralization_retention"),
        "coverage_ratio": coverage_ratio,
        "auto_suggested_role": auto_role,
        "auto_role_reason": auto_reason,
        "is_traditional_baseline": is_trad,
        "primary_kpis": primary_kpis,
        "groups_summary": groups_summary,
        "orthogonality_summary": _compact_orthogonality_summary(
            diagnostic_result.get("orthogonality"),
            is_traditional_baseline=is_trad,
        ),
    }


def extract_factor_dossier_fields(
    source_metadata: Mapping[str, Any] | None,
    audit_report: Mapping[str, Any] | None,
    *,
    factor_row: Mapping[str, Any] | None = None,
    pit_watermark: str | None = None,
) -> dict[str, Any]:
    """Unpack standardized role/dossier/watermark/ai_memo fields for list/detail responses."""
    meta = dict(source_metadata or {})
    audit = dict(audit_report or {})
    intake_dossier = audit.get("intake_dossier")
    if not isinstance(intake_dossier, dict):
        intake_dossier = None
    ai_memo = audit.get("ai_memo")
    if not isinstance(ai_memo, dict):
        ai_memo = None

    fallback_role: str | None = None
    fallback_reason = ""
    if factor_row is not None and not meta.get("usage_role") and not meta.get("auto_suggested_role"):
        fallback_role, fallback_reason = classify_factor_usage_role(factor_row, None)

    auto_role = meta.get("auto_suggested_role") or (
        intake_dossier.get("auto_suggested_role") if intake_dossier else None
    ) or fallback_role or "ranking_alpha"
    if auto_role not in FACTOR_USAGE_ROLES:
        auto_role = "ranking_alpha"

    usage_role = meta.get("usage_role") or auto_role
    if usage_role not in FACTOR_USAGE_ROLES:
        usage_role = auto_role

    usage_role_source = str(meta.get("usage_role_source") or "auto")
    if usage_role_source not in {"auto", "manual"}:
        usage_role_source = "auto"

    usage_role_reason = str(
        meta.get("usage_role_reason")
        or meta.get("auto_role_reason")
        or (intake_dossier.get("auto_role_reason") if intake_dossier else "")
        or fallback_reason
        or ""
    )

    return {
        "usage_role": usage_role,
        "usage_role_source": usage_role_source,
        "usage_role_reason": usage_role_reason,
        "auto_suggested_role": auto_role,
        "intake_dossier": intake_dossier,
        "dossier_stale": compute_dossier_stale(intake_dossier, pit_watermark),
        "pit_watermark": pit_watermark,
        "ai_memo": ai_memo,
    }


def update_factor_usage_role(
    factor_id: str,
    usage_role: str,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Manually override a factor's usage_role in source_metadata_json (protected from auto-overwrite)."""
    if usage_role not in FACTOR_USAGE_ROLES:
        raise ValueError(
            f"Invalid usage_role '{usage_role}'; expected one of {list(FACTOR_USAGE_ROLES)}"
        )

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT factor_id, source_metadata_json FROM quant_factor_v1 WHERE factor_id = ?",
            (factor_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Factor not found: {factor_id}")

        meta = _parse_json_dict(row["source_metadata_json"])
        now = _utc_now_iso()
        reason = (
            note.strip()
            if note and note.strip()
            else f"用户手动标记为 {FACTOR_USAGE_ROLE_META[usage_role]['label']}"
        )
        meta["usage_role"] = usage_role
        meta["usage_role_source"] = "manual"
        meta["usage_role_reason"] = reason
        meta["usage_role_updated_at"] = now

        conn.execute(
            "UPDATE quant_factor_v1 SET source_metadata_json = ?, updated_at = ? WHERE factor_id = ?",
            (json.dumps(meta, ensure_ascii=False), now, factor_id),
        )
        conn.commit()

        return {
            "factor_id": factor_id,
            "usage_role": usage_role,
            "usage_role_source": "manual",
            "usage_role_reason": reason,
            "auto_suggested_role": meta.get("auto_suggested_role"),
            "updated_at": now,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def build_and_persist_factor_dossier(
    factor_id: str,
    *,
    version: str | None = None,
    include_orthogonality: bool = True,
    provider: QdcDuckDbPanelProvider | None = None,
    force: bool = False,
    preloaded_panel: pl.DataFrame | None = None,
    preloaded_filtered_panel: pl.DataFrame | None = None,
    preloaded_fwd_df: pl.DataFrame | None = None,
    preloaded_regime_df: pl.DataFrame | None = None,
    pit_watermark: str | None = None,
    ortho_max_sample_days: int = 40,
) -> dict[str, Any]:
    """Compute and persist compact 0-LLM intake_dossier + auto role without overwriting manual role or ai_memo."""
    prov = provider or QdcDuckDbPanelProvider()
    watermark = pit_watermark if pit_watermark is not None else get_current_pit_watermark(prov)

    conn = get_conn()
    try:
        fac = conn.execute(
            "SELECT * FROM quant_factor_v1 WHERE factor_id = ?",
            (factor_id,),
        ).fetchone()
        if fac is None:
            raise KeyError(f"Factor not found: {factor_id}")
        fac_dict = dict(fac)
        target_ver = version or fac_dict.get("active_version")
        if not target_ver:
            latest = conn.execute(
                "SELECT version FROM quant_factor_version_v1 WHERE factor_id = ? ORDER BY created_at DESC LIMIT 1",
                (factor_id,),
            ).fetchone()
            target_ver = str(latest["version"]) if latest else None
        if not target_ver:
            raise ValueError(f"Factor '{factor_id}' has no registered version")

        ver_row = conn.execute(
            "SELECT * FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
            (factor_id, target_ver),
        ).fetchone()
        if ver_row is None:
            raise KeyError(f"Factor version not found: {factor_id}@{target_ver}")

        existing_audit = _parse_json_dict(ver_row["audit_report_json"])
        existing_meta = _parse_json_dict(fac_dict.get("source_metadata_json"))
    finally:
        conn.close()

    existing_dossier = existing_audit.get("intake_dossier")
    if (
        not force
        and isinstance(existing_dossier, dict)
        and not compute_dossier_stale(existing_dossier, watermark)
    ):
        unpacked = extract_factor_dossier_fields(
            existing_meta,
            existing_audit,
            factor_row=fac_dict,
            pit_watermark=watermark,
        )
        return {
            "factor_id": factor_id,
            "version": target_ver,
            "skipped": True,
            **unpacked,
            "llm_calls": 0,
        }

    # Load factor values once so we can both compute coverage_ratio and feed diagnostic cleanly
    from app.quant_studio.factor_diagnostic import (
        _PANEL_BASE_COLS,
        _load_factor_values_ro,
        run_single_factor_diagnostic,
    )
    from app.quant_studio.factor_evaluator import DEFAULT_HORIZONS

    factor_df = _load_factor_values_ro(
        factor_id,
        version=target_ver,
        config=prov.config,
    )
    if preloaded_panel is not None:
        cov_panel = preloaded_panel
    else:
        f_min = str(factor_df["trade_day"].min()) if not factor_df.is_empty() else None
        cov_panel = prov.get_panel(
            start_date=f_min,
            universe="ALL_A",
            columns=_PANEL_BASE_COLS,
        )
        preloaded_panel = cov_panel

    coverage_ratio = _compute_coverage_ratio(factor_df, cov_panel)
    diag = run_single_factor_diagnostic(
        factor_id=factor_id,
        factor_version=target_ver,
        factor_df=factor_df,
        auto_peak_horizon=True,
        horizons=DEFAULT_HORIZONS,
        include_orthogonality=include_orthogonality,
        ortho_max_sample_days=ortho_max_sample_days,
        provider=prov,
        shared_panel=preloaded_panel,
        shared_filtered_panel=preloaded_filtered_panel,
        shared_fwd_df=preloaded_fwd_df,
        shared_regime_df=preloaded_regime_df,
    )

    dossier = build_compact_intake_dossier(
        fac_dict,
        diag,
        pit_panel_end_date=watermark,
        coverage_ratio=coverage_ratio,
    )

    # Persist atomically: re-read latest JSON inside write transaction to preserve concurrent ai_memo / manual role
    now = _utc_now_iso()
    conn = get_conn()
    try:
        latest_fac = conn.execute(
            "SELECT source_metadata_json FROM quant_factor_v1 WHERE factor_id = ?",
            (factor_id,),
        ).fetchone()
        latest_ver = conn.execute(
            "SELECT audit_report_json FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
            (factor_id, target_ver),
        ).fetchone()
        merged_meta = _parse_json_dict(latest_fac["source_metadata_json"] if latest_fac else existing_meta)
        merged_audit = _parse_json_dict(latest_ver["audit_report_json"] if latest_ver else existing_audit)

        # Preserve existing lookahead / ai_memo / audit keys; only update intake_dossier
        merged_audit["intake_dossier"] = dossier

        auto_role = dossier["auto_suggested_role"]
        auto_reason = dossier["auto_role_reason"]
        merged_meta["auto_suggested_role"] = auto_role
        merged_meta["auto_role_reason"] = auto_reason

        # Protect manual role override from being overwritten during automatic/batch refresh
        if not (
            merged_meta.get("usage_role_source") == "manual"
            and merged_meta.get("usage_role") in FACTOR_USAGE_ROLES
        ):
            merged_meta["usage_role"] = auto_role
            merged_meta["usage_role_source"] = "auto"
            merged_meta["usage_role_reason"] = auto_reason

        conn.execute(
            "UPDATE quant_factor_version_v1 SET audit_report_json = ? WHERE factor_id = ? AND version = ?",
            (json.dumps(merged_audit, ensure_ascii=False), factor_id, target_ver),
        )
        conn.execute(
            "UPDATE quant_factor_v1 SET source_metadata_json = ?, updated_at = ? WHERE factor_id = ?",
            (json.dumps(merged_meta, ensure_ascii=False), now, factor_id),
        )
        conn.commit()
    finally:
        conn.close()

    unpacked = extract_factor_dossier_fields(
        merged_meta,
        merged_audit,
        factor_row=fac_dict,
        pit_watermark=watermark,
    )
    return {
        "factor_id": factor_id,
        "version": target_ver,
        "skipped": False,
        **unpacked,
        "llm_calls": 0,
    }


def batch_refresh_factor_dossiers(
    factor_ids: Sequence[str] | None = None,
    *,
    include_orthogonality: bool = True,
    force: bool = False,
    provider: QdcDuckDbPanelProvider | None = None,
    ortho_max_sample_days: int = 40,
) -> dict[str, Any]:
    """Batch build/refresh 0-LLM intake dossiers sharing a single PIT panel & 6-horizon forward-return pass."""
    t0 = perf_counter()
    prov = provider or QdcDuckDbPanelProvider()
    watermark = get_current_pit_watermark(prov)

    conn = get_conn()
    try:
        if factor_ids is not None:
            clean_ids: list[str] = []
            seen: set[str] = set()
            for raw_fid in factor_ids:
                fid = str(raw_fid).strip()
                if fid and fid not in seen:
                    seen.add(fid)
                    clean_ids.append(fid)
            targets: list[dict[str, Any]] = []
            for fid in clean_ids:
                row = conn.execute(
                    """
                    SELECT f.factor_id, f.active_version, f.status,
                           v.audit_report_json, v.parquet_rel_path
                    FROM quant_factor_v1 f
                    LEFT JOIN quant_factor_version_v1 v
                      ON f.factor_id = v.factor_id AND f.active_version = v.version
                    WHERE f.factor_id = ?
                    """,
                    (fid,),
                ).fetchone()
                if row is not None:
                    targets.append(dict(row))
                else:
                    targets.append({"factor_id": fid, "_missing": True})
        else:
            rows = conn.execute(
                """
                SELECT f.factor_id, f.active_version, f.status,
                       v.audit_report_json, v.parquet_rel_path
                FROM quant_factor_v1 f
                LEFT JOIN quant_factor_version_v1 v
                  ON f.factor_id = v.factor_id AND f.active_version = v.version
                WHERE f.status <> 'deprecated'
                ORDER BY f.factor_id ASC
                """
            ).fetchall()
            targets = [dict(r) for r in rows]
    finally:
        conn.close()

    # Check if any factor actually requires PIT computation before reading the full panel
    needs_compute = False
    for tgt in targets:
        if tgt.get("_missing"):
            continue
        if force:
            needs_compute = True
            break
        audit = _parse_json_dict(tgt.get("audit_report_json"))
        if compute_dossier_stale(audit.get("intake_dossier"), watermark):
            needs_compute = True
            break

    shared_panel: pl.DataFrame | None = None
    shared_filtered: pl.DataFrame | None = None
    shared_fwd: pl.DataFrame | None = None
    shared_regime: pl.DataFrame | None = None
    if needs_compute and targets:
        from app.quant_studio.factor_diagnostic import _PANEL_BASE_COLS, _pre_filter_panel
        from app.quant_studio.factor_evaluator import DEFAULT_HORIZONS, _compute_forward_returns

        shared_panel = prov.get_panel(universe="ALL_A", columns=_PANEL_BASE_COLS)
        shared_fwd = _compute_forward_returns(shared_panel, DEFAULT_HORIZONS)
        shared_filtered = _pre_filter_panel(shared_panel)
        shared_regime = prov.get_market_regime_series()

    items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    refreshed_count = 0
    skipped_count = 0
    role_distribution: dict[str, int] = {r: 0 for r in FACTOR_USAGE_ROLES}

    for tgt in targets:
        fid = str(tgt["factor_id"])
        if tgt.get("_missing"):
            errors.append({"factor_id": fid, "error": f"Factor not found: {fid}"})
            continue
        try:
            res = build_and_persist_factor_dossier(
                fid,
                version=tgt.get("active_version"),
                include_orthogonality=include_orthogonality,
                provider=prov,
                force=force,
                preloaded_panel=shared_panel,
                preloaded_filtered_panel=shared_filtered,
                preloaded_fwd_df=shared_fwd,
                preloaded_regime_df=shared_regime,
                pit_watermark=watermark,
                ortho_max_sample_days=ortho_max_sample_days,
            )
            items.append(res)
            if res.get("skipped"):
                skipped_count += 1
            else:
                refreshed_count += 1
            role = str(res.get("usage_role") or "ranking_alpha")
            if role in role_distribution:
                role_distribution[role] += 1
        except Exception as exc:
            errors.append({"factor_id": fid, "error": str(exc)})

    return {
        "pit_watermark": watermark,
        "total_requested": len(targets),
        "refreshed_count": refreshed_count,
        "skipped_count": skipped_count,
        "error_count": len(errors),
        "role_distribution": role_distribution,
        "items": items,
        "errors": errors,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }
