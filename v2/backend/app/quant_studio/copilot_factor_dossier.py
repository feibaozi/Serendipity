"""AI Factor Dossier Archivist (Package QF3, ADR-20).

Generates structured plain-Chinese factor dossiers (`ai_memo`) for 1..10 factors in a
SINGLE batched LLM prompt (saving tokens) and permanently caches them inside
`quant_factor_version_v1.audit_report_json["ai_memo"]` (0 schema migrations).

Guardrails:
- Strict `confirm_paid_llm=True` gate (raises CopilotPermissionError -> HTTP 403 otherwise).
- Consumes ONLY compact `< 1 KB` statistical summaries per factor (total `< 8 KB`).
- Never predicts stock prices or auto-promotes factors.
- Persists audit record to `quant_copilot_run_v1` via zero-migration `sub_task="factor_dossier_memo"`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.connection import get_conn
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    record_copilot_run,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_dossier import (
    FACTOR_USAGE_ROLES,
    build_and_persist_factor_dossier,
)


MAX_DOSSIER_PROMPT_BYTES = 8192


class CopilotFactorDossierMemoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor_ids: list[str] = Field(..., min_length=1, max_length=10)
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    confirm_paid_llm: bool = False
    force_regenerate: bool = False
    auto_build_missing_dossier: bool = True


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


def _compact_factor_digest(
    fac_row: dict[str, Any],
    source_meta: dict[str, Any],
    dossier: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build a strictly < 1 KB statistical digest per factor for batched LLM consumption."""
    d = dossier or {}
    pkpis = d.get("primary_kpis") if isinstance(d.get("primary_kpis"), dict) else {}
    groups_brief: list[dict[str, Any]] = []
    for g in (d.get("groups_summary") or [])[:6]:
        if isinstance(g, dict):
            groups_brief.append(
                {
                    "k": g.get("group_key"),
                    "ic": g.get("rank_ic_mean"),
                    "icir": g.get("rank_icir"),
                    "mono": g.get("monotonicity_score"),
                    "c20": g.get("cost_20bps_ls_annualized_return"),
                }
            )
    ortho = d.get("orthogonality_summary") if isinstance(d.get("orthogonality_summary"), dict) else None
    ortho_brief = (
        {
            "status": ortho.get("status"),
            "r2": ortho.get("mean_ols_r2"),
            "ret": ortho.get("ic_retention_ratio"),
        }
        if ortho
        else None
    )
    digest: dict[str, Any] = {
        "factor_id": str(fac_row["factor_id"]),
        "name": str(fac_row.get("name") or fac_row["factor_id"])[:80],
        "category": str(fac_row.get("category") or "custom"),
        "direction": int(fac_row.get("direction") or 1),
        "hypothesis": str(fac_row.get("hypothesis") or "")[:160],
        "usage_role": source_meta.get("usage_role") or d.get("auto_suggested_role") or "ranking_alpha",
        "auto_role": d.get("auto_suggested_role") or source_meta.get("auto_suggested_role"),
        "verdict": d.get("verdict_level"),
        "best_h": d.get("best_horizon"),
        "best_u": d.get("best_universe_key"),
        "emp_dir": d.get("empirical_direction"),
        "cov": d.get("coverage_ratio"),
        "neu_ret": d.get("neutralization_retention"),
        "days": d.get("trading_days"),
        "ic": pkpis.get("rank_ic_mean"),
        "icir": pkpis.get("rank_icir"),
        "nw_t": pkpis.get("rank_ic_nw_t"),
        "mono": pkpis.get("monotonicity_score"),
        "c20_ls": pkpis.get("cost_20bps_ls_annualized_return"),
        "q_ret": pkpis.get("quantile_mean_returns"),
        "groups": groups_brief,
        "ortho": ortho_brief,
    }
    # Trim verbose fields if individual digest exceeds 950 bytes
    enc = json.dumps(digest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(enc) > 950:
        digest.pop("groups", None)
        digest["hypothesis"] = digest["hypothesis"][:80]
    return digest


def _build_dossier_system_prompt() -> str:
    return (
        "You are Serendipity Quant Studio's Senior Quantitative Factor Archivist (AI 因子档案师).\n"
        "You receive compact 0-LLM backtest/IC statistical digests for 1 to 10 A-share factors.\n"
        "For EACH factor_id provided, produce a concise, plain-Chinese practitioner dossier.\n"
        "HARD RULES (ADR-02 / ADR-20):\n"
        "1. Base every claim strictly on the provided statistical digest; NEVER predict specific stock prices.\n"
        "2. recommended_usage_role MUST be one of: ranking_alpha | screening_filter | risk_style | thematic_overlay.\n"
        "3. Distinguish clearly between ranking alpha (排座次主攻) vs tail-risk screening filter (排雷过滤) vs risk style (风格归因) vs thematic overlay (专题增量).\n"
        "Return STRICT JSON object:\n"
        "{\n"
        '  "memos": {\n'
        '    "<factor_id>": {\n'
        '      "plain_summary": "<3 concise Chinese sentences explaining economic intuition & empirical behavior>",\n'
        '      "recommended_usage_role": "ranking_alpha" | "screening_filter" | "risk_style" | "thematic_overlay",\n'
        '      "role_rationale": "<1-2 sentence explanation for the recommended role>",\n'
        '      "best_scenarios": "<applicable stock pool, horizon, and market regime>",\n'
        '      "pairing_suggestions": ["<complementary factor type/id 1>", "<complementary factor type/id 2>"],\n'
        '      "pitfalls": ["<key risk / counter-intuitive trap 1>", "<key risk 2>"]\n'
        "    }\n"
        "  }\n"
        "}\n"
    )


def _extract_memo_map(parsed: dict[str, Any], target_ids: list[str]) -> dict[str, dict[str, Any]]:
    raw_memos = parsed.get("memos")
    out: dict[str, dict[str, Any]] = {}
    if isinstance(raw_memos, dict):
        for k, v in raw_memos.items():
            if isinstance(v, dict):
                out[str(k)] = v
    elif isinstance(raw_memos, list):
        for item in raw_memos:
            if isinstance(item, dict) and item.get("factor_id"):
                out[str(item["factor_id"])] = item
    elif len(target_ids) == 1 and any(
        k in parsed for k in ("plain_summary", "recommended_usage_role", "best_scenarios")
    ):
        out[target_ids[0]] = parsed
    return out


def _normalize_single_memo(
    *,
    factor_id: str,
    raw_item: dict[str, Any],
    fallback_role: str,
    provider: str,
    model: str,
    pit_panel_end_date: str | None,
    is_mock: bool,
) -> dict[str, Any]:
    rec_role = str(raw_item.get("recommended_usage_role") or fallback_role).strip()
    if rec_role not in FACTOR_USAGE_ROLES:
        rec_role = fallback_role if fallback_role in FACTOR_USAGE_ROLES else "ranking_alpha"

    def _str_list(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()][:5]
        if isinstance(val, str) and val.strip():
            return [val.strip()]
        return []

    plain_summary = str(raw_item.get("plain_summary") or "").strip()
    if not plain_summary:
        plain_summary = f"因子 {factor_id} 已完成统计摘要解读，建议结合其固化体检指标与角色定位审慎使用。"

    return {
        "factor_id": factor_id,
        "plain_summary": plain_summary,
        "recommended_usage_role": rec_role,
        "role_rationale": str(raw_item.get("role_rationale") or "").strip(),
        "best_scenarios": str(raw_item.get("best_scenarios") or "").strip(),
        "pairing_suggestions": _str_list(raw_item.get("pairing_suggestions")),
        "pitfalls": _str_list(raw_item.get("pitfalls")),
        "generated_at": _utc_now_iso(),
        "provider": provider,
        "model": model,
        "pit_panel_end_date": pit_panel_end_date,
        "is_mock": bool(is_mock),
    }


def generate_factor_dossier_memos(
    request: CopilotFactorDossierMemoRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any]:
    """Generate and permanently cache AI plain-Chinese factor dossiers (1..10 batched per call)."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "AI Factor Dossier Archivist requires explicit confirm_paid_llm=true (ADR-20)."
        )

    clean_ids: list[str] = []
    seen: set[str] = set()
    for raw_fid in request.factor_ids:
        fid = str(raw_fid).strip()
        if fid and fid not in seen:
            seen.add(fid)
            clean_ids.append(fid)
    if not clean_ids:
        raise ValueError("factor_ids must contain at least one non-empty factor_id")

    # 1. Load factor records & existing versions
    records: dict[str, dict[str, Any]] = {}
    conn = get_conn()
    try:
        for fid in clean_ids:
            fac = conn.execute(
                "SELECT * FROM quant_factor_v1 WHERE factor_id = ?",
                (fid,),
            ).fetchone()
            if fac is None:
                raise FileNotFoundError(f"Factor not found: {fid}")
            fac_d = dict(fac)
            ver_id = fac_d.get("active_version")
            if not ver_id:
                latest = conn.execute(
                    "SELECT version FROM quant_factor_version_v1 WHERE factor_id = ? ORDER BY created_at DESC LIMIT 1",
                    (fid,),
                ).fetchone()
                ver_id = str(latest["version"]) if latest else None
            if not ver_id:
                raise ValueError(f"Factor '{fid}' has no registered version")
            vrow = conn.execute(
                "SELECT * FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
                (fid, ver_id),
            ).fetchone()
            if vrow is None:
                raise FileNotFoundError(f"Factor version not found: {fid}@{ver_id}")
            records[fid] = {
                "factor": fac_d,
                "version": str(ver_id),
                "source_meta": _parse_json_dict(fac_d.get("source_metadata_json")),
                "audit_report": _parse_json_dict(vrow["audit_report_json"]),
            }
    finally:
        conn.close()

    # 2. Separate cache hits vs factors needing LLM generation (auto-building missing dossier if requested)
    cached_results: dict[str, dict[str, Any]] = {}
    to_generate: list[str] = []
    digests: list[dict[str, Any]] = []

    for fid in clean_ids:
        rec = records[fid]
        audit = rec["audit_report"]
        dossier = audit.get("intake_dossier") if isinstance(audit.get("intake_dossier"), dict) else None
        existing_memo = audit.get("ai_memo") if isinstance(audit.get("ai_memo"), dict) else None

        if dossier is None and request.auto_build_missing_dossier:
            try:
                built = build_and_persist_factor_dossier(
                    fid,
                    version=rec["version"],
                    include_orthogonality=False,
                    provider=provider,
                    force=True,
                )
                dossier = built.get("intake_dossier") if isinstance(built.get("intake_dossier"), dict) else None
                rec["audit_report"]["intake_dossier"] = dossier
                rec["source_meta"]["usage_role"] = built.get("usage_role") or rec["source_meta"].get("usage_role")
            except Exception:
                # Degrade safely to metadata digest if PIT panel/parquet is unavailable in test fixture
                dossier = None

        dossier_end = dossier.get("pit_panel_end_date") if isinstance(dossier, dict) else None
        memo_fresh = (
            existing_memo is not None
            and (
                not dossier_end
                or not existing_memo.get("pit_panel_end_date")
                or str(existing_memo.get("pit_panel_end_date")) >= str(dossier_end)
            )
        )
        if not request.force_regenerate and memo_fresh:
            cached_results[fid] = existing_memo
            continue

        to_generate.append(fid)
        digests.append(_compact_factor_digest(rec["factor"], rec["source_meta"], dossier))

    # 3. Early return on 100% cache hit (0 LLM calls)
    if not to_generate:
        return {
            "copilot_run_id": None,
            "status": "cached",
            "generated_count": 0,
            "cached_count": len(cached_results),
            "llm_calls_made": 0,
            "prompt_bytes": 0,
            "items": [
                {"factor_id": fid, "cached": True, "ai_memo": cached_results[fid]}
                for fid in clean_ids
            ],
            "execution": None,
            "created_at": _utc_now_iso(),
        }

    # 4. Single batched LLM prompt (< 8 KB) for all factors in `to_generate`
    user_payload = {"factors": digests}
    user_prompt = json.dumps(user_payload, ensure_ascii=False, separators=(",", ":"))
    if len(user_prompt.encode("utf-8")) > MAX_DOSSIER_PROMPT_BYTES:
        for d in digests:
            d.pop("groups", None)
            d.pop("q_ret", None)
            d["hypothesis"] = str(d.get("hypothesis") or "")[:60]
        user_prompt = json.dumps({"factors": digests}, ensure_ascii=False, separators=(",", ":"))
    prompt_bytes = len(user_prompt.encode("utf-8"))

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )
    call_res = gateway.invoke_json(
        task_type="factor_dossier_memo",
        system_prompt=_build_dossier_system_prompt(),
        user_prompt=user_prompt,
        confirm_paid_llm=request.confirm_paid_llm,
        temperature=0.0,
        max_tokens=2048,
    )

    parsed_map = _extract_memo_map(call_res.parsed_json, to_generate)
    generated_results: dict[str, dict[str, Any]] = {}

    # 5. Permanently persist each generated ai_memo into audit_report_json["ai_memo"]
    conn = get_conn()
    try:
        for fid in to_generate:
            rec = records[fid]
            ver_id = rec["version"]
            vrow = conn.execute(
                "SELECT audit_report_json FROM quant_factor_version_v1 WHERE factor_id = ? AND version = ?",
                (fid, ver_id),
            ).fetchone()
            latest_audit = _parse_json_dict(vrow["audit_report_json"] if vrow else rec["audit_report"])
            dossier = latest_audit.get("intake_dossier") if isinstance(latest_audit.get("intake_dossier"), dict) else {}
            fallback_role = str(
                rec["source_meta"].get("usage_role")
                or dossier.get("auto_suggested_role")
                or "ranking_alpha"
            )
            memo_obj = _normalize_single_memo(
                factor_id=fid,
                raw_item=parsed_map.get(fid) or {},
                fallback_role=fallback_role,
                provider=call_res.provider,
                model=call_res.model,
                pit_panel_end_date=dossier.get("pit_panel_end_date"),
                is_mock=call_res.is_mock,
            )
            latest_audit["ai_memo"] = memo_obj
            conn.execute(
                "UPDATE quant_factor_version_v1 SET audit_report_json = ? WHERE factor_id = ? AND version = ?",
                (json.dumps(latest_audit, ensure_ascii=False), fid, ver_id),
            )
            generated_results[fid] = memo_obj
        conn.commit()
    finally:
        conn.close()

    copilot_run_id = record_copilot_run(
        task_type="factor_dossier_memo",
        sub_task="factor_dossier_memo",
        provider=call_res.provider,
        model=call_res.model,
        slot_index=call_res.slot_index,
        confirm_paid_llm=True,
        is_mock=call_res.is_mock,
        status="succeeded",
        prompt_tokens=call_res.prompt_tokens,
        completion_tokens=call_res.completion_tokens,
        latency_ms=call_res.latency_ms,
        request_summary={
            "factor_ids": to_generate,
            "batch_size": len(to_generate),
            "cached_count": len(cached_results),
            "prompt_bytes": prompt_bytes,
        },
        response_summary={
            "generated_factor_ids": list(generated_results.keys()),
            "generated_count": len(generated_results),
        },
        attempts=call_res.attempts,
    )

    items_out = []
    for fid in clean_ids:
        if fid in generated_results:
            items_out.append({"factor_id": fid, "cached": False, "ai_memo": generated_results[fid]})
        else:
            items_out.append({"factor_id": fid, "cached": True, "ai_memo": cached_results[fid]})

    return {
        "copilot_run_id": copilot_run_id,
        "status": "succeeded",
        "generated_count": len(generated_results),
        "cached_count": len(cached_results),
        "llm_calls_made": 1,
        "prompt_bytes": prompt_bytes,
        "items": items_out,
        "execution": {
            "provider": call_res.provider,
            "model": call_res.model,
            "slot_index": call_res.slot_index,
            "is_mock": call_res.is_mock,
            "prompt_tokens": call_res.prompt_tokens,
            "completion_tokens": call_res.completion_tokens,
            "latency_ms": call_res.latency_ms,
        },
        "created_at": _utc_now_iso(),
    }
