"""Direction 4: Frozen Intelligence -> Black-Litterman Views Draft Generator (SOP 16 Package Q6B).

Strict ADR-05 & ADR-20 Guardrails:
1. Read-only queries frozen ``article_navigation_v1`` records (``news_navigation_job_v2`` +
   ``news_policy_raw_v2``) and domain prosperity snapshots (``theme_stage_snapshot_v2``)
   in ``serendipity_app.sqlite`` over the trailing ``lookback_days``.
2. Enforces ``confirm_paid_llm=True`` via ``CopilotGateway`` (403 otherwise).
3. Summarizes frozen intelligence into structured Black-Litterman view drafts:
   ``(target_kind, target_code, view_type, expected_rel_return, confidence_0_1, rationale, evidence_refs)``
   where every ``evidence_refs`` entry cites real frozen ``news_id`` and ``title``.
4. Mandatory ``requires_human_approval=True`` on both the response and every drafted view.
   NEVER mutates subjective ``stock_score_snapshot_v2`` or any strategy weights before
   explicit human approval.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    record_copilot_run,
)


class CopilotBlViewsDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lookback_days: int = Field(default=14, ge=1, le=90)
    domain_ids: list[str] = Field(default_factory=list, max_length=20)
    max_views: int = Field(default=5, ge=1, le=10)
    as_of_date: str | None = Field(default=None, description="Optional YYYY-MM-DD anchor date")
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    confirm_paid_llm: bool = False


def _table_exists(conn: Any, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _collect_frozen_intelligence(
    *,
    lookback_days: int,
    domain_ids: list[str],
    as_of_date: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read-only extraction of frozen article_navigation_v1 & domain prosperity snapshots."""
    if as_of_date:
        anchor_dt = datetime.fromisoformat(str(as_of_date)[:10]).replace(tzinfo=timezone.utc)
    else:
        anchor_dt = datetime.now(timezone.utc)
    cutoff_dt = anchor_dt - timedelta(days=int(lookback_days))
    cutoff_date_str = cutoff_dt.strftime("%Y-%m-%d")
    cutoff_ts = cutoff_dt.timestamp()

    frozen_articles: list[dict[str, Any]] = []
    evidence_index: dict[str, dict[str, Any]] = {}
    domain_prosperity: list[dict[str, Any]] = []

    conn = get_conn()
    try:
        if _table_exists(conn, "news_navigation_job_v2"):
            has_raw = _table_exists(conn, "news_policy_raw_v2")
            if has_raw:
                rows = conn.execute(
                    """
                    SELECT j.job_id, j.news_id, j.raw_answer, j.bindings_json,
                           j.created_at, j.decided_at,
                           COALESCE(r.title, '') AS title,
                           COALESCE(r.event_date, substr(COALESCE(r.published_at, ''), 1, 10), '') AS event_date
                    FROM news_navigation_job_v2 j
                    LEFT JOIN news_policy_raw_v2 r ON r.news_id = j.news_id
                    WHERE j.status = 'succeeded'
                      AND j.contract_version = 'article_navigation_v1'
                      AND (
                          COALESCE(j.decided_at, j.created_at, 0) >= ?
                          OR COALESCE(r.event_date, '') >= ?
                      )
                    ORDER BY COALESCE(j.decided_at, j.created_at, 0) DESC
                    LIMIT 40
                    """,
                    (cutoff_ts, cutoff_date_str),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT job_id, news_id, raw_answer, bindings_json, created_at, decided_at,
                           '' AS title, '' AS event_date
                    FROM news_navigation_job_v2
                    WHERE status = 'succeeded'
                      AND contract_version = 'article_navigation_v1'
                      AND COALESCE(decided_at, created_at, 0) >= ?
                    ORDER BY COALESCE(decided_at, created_at, 0) DESC
                    LIMIT 40
                    """,
                    (cutoff_ts,),
                ).fetchall()

            for r in rows:
                news_id = str(r["news_id"])
                title = str(r["title"] or "").strip() or news_id
                event_date = str(r["event_date"] or "").strip()
                try:
                    ans = json.loads(r["raw_answer"] or "{}")
                except json.JSONDecodeError:
                    ans = {}
                try:
                    bindings = json.loads(r["bindings_json"] or "{}")
                except json.JSONDecodeError:
                    bindings = {}

                resolved_groups: list[dict[str, Any]] = []
                for g in ans.get("groups") or []:
                    if not isinstance(g, dict):
                        continue
                    objs = []
                    for lbl in g.get("objects") or []:
                        b = bindings.get(lbl) if isinstance(bindings, dict) else None
                        if isinstance(b, dict):
                            objs.append(
                                {
                                    "object_id": str(b.get("object_id") or lbl),
                                    "name": str(b.get("name") or b.get("object_id") or lbl),
                                }
                            )
                        else:
                            objs.append({"object_id": str(lbl), "name": str(lbl)})
                    resolved_groups.append(
                        {
                            "direction": str(g.get("direction") or "uncertain"),
                            "path": str(g.get("path") or ""),
                            "condition": str(g.get("condition") or ""),
                            "objects": objs[:8],
                        }
                    )

                art_item = {
                    "news_id": news_id,
                    "title": title,
                    "event_date": event_date,
                    "groups": resolved_groups[:6],
                }
                frozen_articles.append(art_item)
                evidence_index[news_id] = {
                    "news_id": news_id,
                    "title": title,
                    "event_date": event_date,
                }

        if _table_exists(conn, "theme_stage_snapshot_v2"):
            if domain_ids:
                placeholders = ",".join("?" for _ in domain_ids)
                drows = conn.execute(
                    f"""
                    SELECT domain_id, theme_id, COALESCE(theme_name, theme_id) AS theme_name,
                           snapshot_date, stage_label, stage_score, confidence
                    FROM theme_stage_snapshot_v2
                    WHERE domain_id IN ({placeholders})
                      AND snapshot_date >= ?
                    ORDER BY snapshot_date DESC, stage_score DESC
                    LIMIT 25
                    """,
                    (*domain_ids, cutoff_date_str),
                ).fetchall()
            else:
                drows = conn.execute(
                    """
                    SELECT domain_id, theme_id, COALESCE(theme_name, theme_id) AS theme_name,
                           snapshot_date, stage_label, stage_score, confidence
                    FROM theme_stage_snapshot_v2
                    WHERE snapshot_date >= ?
                    ORDER BY snapshot_date DESC, stage_score DESC
                    LIMIT 25
                    """,
                    (cutoff_date_str,),
                ).fetchall()

            for d in drows:
                domain_prosperity.append(
                    {
                        "domain_id": str(d["domain_id"]),
                        "theme_id": str(d["theme_id"]),
                        "theme_name": str(d["theme_name"]),
                        "snapshot_date": str(d["snapshot_date"]),
                        "stage_label": str(d["stage_label"]),
                        "stage_score": round(float(d["stage_score"] or 0.0), 3),
                        "confidence": round(float(d["confidence"] or 0.0), 3),
                    }
                )
    finally:
        conn.close()

    return frozen_articles, domain_prosperity, evidence_index


def _build_bl_system_prompt(max_views: int) -> str:
    return (
        "You are Serendipity Quant Studio's Black-Litterman Subjective View Drafter.\n"
        "Synthesize ONLY the provided frozen article_navigation_v1 intelligence and domain prosperity snapshots "
        f"into at most {max_views} candidate Black-Litterman view drafts.\n"
        "HARD RULES (ADR-05 / ADR-20):\n"
        "1. Every view MUST cite real news_id values from the provided frozen_articles in evidence_refs.\n"
        "2. Do NOT fabricate news_ids or predict exact stock prices; express disciplined annualized expected relative returns in [-0.30, +0.30].\n"
        "3. All views are DRAFTS requiring explicit human review before entering the Black-Litterman optimizer.\n"
        "Return STRICT JSON object:\n"
        "{\n"
        '  "summary": "<concise thematic synthesis>",\n'
        '  "views": [\n'
        "    {\n"
        '      "target_kind": "stock" | "sector" | "domain" | "theme",\n'
        '      "target_code": "<instrument_id or sector/domain/theme code>",\n'
        '      "view_type": "absolute" | "relative",\n'
        '      "expected_rel_return": 0.08,\n'
        '      "confidence_0_1": 0.65,\n'
        '      "rationale": "<causal mechanism & conditions>",\n'
        '      "evidence_refs": [{"news_id": "...", "title": "..."}]\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )


def draft_bl_views_from_frozen_intelligence(
    request: CopilotBlViewsDraftRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Draft Black-Litterman subjective views from frozen intelligence (strictly requires human approval)."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "Black-Litterman Views Drafter requires explicit confirm_paid_llm=true (ADR-20)."
        )

    frozen_articles, domain_prosperity, evidence_index = _collect_frozen_intelligence(
        lookback_days=request.lookback_days,
        domain_ids=request.domain_ids,
        as_of_date=request.as_of_date,
    )

    if not frozen_articles and not domain_prosperity:
        return {
            "copilot_run_id": None,
            "status": "empty_source",
            "requires_human_approval": True,
            "subjective_score_mutated": False,
            "strategy_weights_mutated": False,
            "lookback_days": request.lookback_days,
            "frozen_article_count": 0,
            "domain_snapshot_count": 0,
            "summary": f"近 {request.lookback_days} 日内暂无已冻结的 article_navigation_v1 情报或领域景气度快照。",
            "views": [],
            "created_at": utc_now_iso(),
        }

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )
    user_payload = {
        "lookback_days": request.lookback_days,
        "domain_ids": request.domain_ids,
        "frozen_articles": frozen_articles[:25],
        "domain_prosperity": domain_prosperity[:20],
    }
    call_res = gateway.invoke_json(
        task_type="bl_views_draft",
        system_prompt=_build_bl_system_prompt(request.max_views),
        user_prompt=json.dumps(user_payload, ensure_ascii=False, separators=(",", ":")),
        confirm_paid_llm=request.confirm_paid_llm,
        temperature=0.0,
        max_tokens=2048,
    )

    raw = call_res.parsed_json
    drafted_views: list[dict[str, Any]] = []
    for idx, item in enumerate((raw.get("views") or [])[: request.max_views], start=1):
        if not isinstance(item, dict):
            continue
        target_kind = str(item.get("target_kind") or "domain").strip().lower()
        if target_kind not in {"stock", "sector", "domain", "theme"}:
            target_kind = "domain"
        target_code = str(item.get("target_code") or "").strip()
        if not target_code:
            continue
        view_type = str(item.get("view_type") or "relative").strip().lower()
        if view_type not in {"absolute", "relative"}:
            view_type = "relative"
        try:
            exp_ret = max(-0.5, min(0.5, float(item.get("expected_rel_return", 0.0))))
        except (TypeError, ValueError):
            exp_ret = 0.0
        try:
            conf = max(0.0, min(1.0, float(item.get("confidence_0_1", 0.5))))
        except (TypeError, ValueError):
            conf = 0.5
        rationale = str(item.get("rationale") or "").strip()

        # Cross-verify evidence_refs against real frozen news loaded from serendipity_app.sqlite
        verified_refs: list[dict[str, Any]] = []
        seen_nids: set[str] = set()
        for ref in item.get("evidence_refs") or []:
            nid = str(ref.get("news_id") if isinstance(ref, dict) else ref).strip()
            if nid and nid in evidence_index and nid not in seen_nids:
                seen_nids.add(nid)
                verified_refs.append(dict(evidence_index[nid]))

        drafted_views.append(
            {
                "view_id": f"bl_draft_{idx}",
                "target_kind": target_kind,
                "target_code": target_code,
                "view_type": view_type,
                "expected_rel_return": round(exp_ret, 6),
                "confidence_0_1": round(conf, 4),
                "rationale": rationale,
                "evidence_refs": verified_refs,
                "requires_human_approval": True,
                "approved": False,
            }
        )

    copilot_run_id = record_copilot_run(
        task_type="bl_views_draft",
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
            "lookback_days": request.lookback_days,
            "domain_ids": request.domain_ids,
            "frozen_article_count": len(frozen_articles),
            "domain_snapshot_count": len(domain_prosperity),
        },
        response_summary={
            "draft_view_count": len(drafted_views),
            "requires_human_approval": True,
        },
        attempts=call_res.attempts,
    )

    return {
        "copilot_run_id": copilot_run_id,
        "status": "succeeded",
        "requires_human_approval": True,
        "subjective_score_mutated": False,
        "strategy_weights_mutated": False,
        "adr_note": "严格遵守 ADR-05：所有 BL 观点草案仅待人工勾选确认后方可传入优化器，绝不修改主观总分或自动变更策略权重。",
        "lookback_days": request.lookback_days,
        "frozen_article_count": len(frozen_articles),
        "domain_snapshot_count": len(domain_prosperity),
        "summary": str(raw.get("summary") or "").strip(),
        "views": drafted_views,
        "execution": {
            "provider": call_res.provider,
            "model": call_res.model,
            "slot_index": call_res.slot_index,
            "is_mock": call_res.is_mock,
            "prompt_tokens": call_res.prompt_tokens,
            "completion_tokens": call_res.completion_tokens,
            "latency_ms": call_res.latency_ms,
        },
        "created_at": utc_now_iso(),
    }
