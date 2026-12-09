"""Helpers for actionable domain governance change reports."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Optional

from core.domain.candidate_registry import _audit, _from_json, _to_json, ensure_governance_schema
from core.domain.governance_labels import REPORT_STATUSES, SECTION_LABELS
from db.connection import get_conn


def _build_llm_digest_messages(domain_id: str, summary: Dict[str, Any]) -> list[Dict[str, str]]:
    theme_names = [str(item.get("theme_name") or "").strip() for item in summary.get("pending_theme_candidates", [])[:5]]
    theme_names = [item for item in theme_names if item]
    chain_names = [str(item.get("node_name") or "").strip() for item in summary.get("pending_chain_sample", [])[:5]]
    chain_names = [item for item in chain_names if item]
    stock_names = []
    for item in summary.get("pending_stock_sample", [])[:5]:
        stock_label = f"{str(item.get('stock_name') or '').strip()} {str(item.get('stock_code') or '').strip()}".strip()
        if stock_label:
            stock_names.append(stock_label)

    prompt = "\n".join(
        [
            f"Domain: {domain_id}",
            f"Report date: {summary.get('report_date', '')}",
            f"Lookback window: {summary.get('lookback_days', 7)} days",
            "",
            "Governance queue summary:",
            f"- New candidate themes: {int(summary.get('new_candidate_count', 0) or 0)}",
            f"- Pending theme reviews: {int(summary.get('pending_theme_candidates_count', 0) or 0)}",
            f"- Pending chain-node reviews: {int(summary.get('pending_chain_candidates', 0) or 0)}",
            f"- Pending stock reviews: {int(summary.get('pending_stock_candidates', 0) or 0)}",
            f"- Pending follow-up tasks: {int(summary.get('pending_followup_count', 0) or 0)}",
            "",
            "Samples:",
            f"- Theme candidates: {' / '.join(theme_names) if theme_names else 'none'}",
            f"- Chain-node candidates: {' / '.join(chain_names) if chain_names else 'none'}",
            f"- Stock candidates: {' / '.join(stock_names) if stock_names else 'none'}",
            "",
            "Please write 2-4 short Chinese sentences:",
            "1. Start with the governance focus that deserves action first",
            "2. Point out what may matter most for the downstream research flow",
            "3. If information is insufficient, say so directly",
            "4. Do not invent data and do not turn it into investment advice",
            "5. Keep the total length within 120 Chinese characters",
        ]
    )
    return [
        {
            "role": "system",
            "content": "You are Serendipity's governance recap assistant. Generate a concise, actionable digest from the approval queue and follow-up tasks.",
        },
        {
            "role": "user",
            "content": prompt,
        },
    ]


def _generate_llm_digest(domain_id: str, summary: Dict[str, Any]) -> Dict[str, Any]:
    pending_total = int(summary.get("pending_theme_candidates_count", 0) or 0)
    pending_total += int(summary.get("pending_chain_candidates", 0) or 0)
    pending_total += int(summary.get("pending_stock_candidates", 0) or 0)
    pending_total += int(summary.get("pending_followup_count", 0) or 0)
    if pending_total <= 0:
        return {"text": "", "status": "skipped", "reason": "empty_queue"}

    try:
        from core.llm.task_router import LLMTask, get_task_router

        result = get_task_router().run_task(
            LLMTask(
                task_type="L5_governance_digest",
                domain_id=domain_id,
                messages=_build_llm_digest_messages(domain_id, summary),
                metadata={"surface": "governance_change_report"},
                max_tokens=240,
            )
        )
        content = str(result.get("content") or "").strip()
        if result.get("status") == "success" and content and not content.startswith("[Degraded]"):
            return {
                "text": content,
                "status": "success",
                "model": str(result.get("model") or ""),
                "key_slot": str(result.get("key_slot") or ""),
                "selection_reason": str(result.get("selection_reason") or ""),
                "cache_hit": bool(result.get("cache_hit")),
            }
        return {
            "text": "",
            "status": "failed",
            "reason": str(result.get("error_text") or result.get("status") or "llm_digest_failed"),
        }
    except Exception as exc:
        return {"text": "", "status": "failed", "reason": str(exc)}



def _get_live_action_counts(domain_id: str) -> Dict[str, int]:
    conn = get_conn()
    try:
        return {
            "themes": int(
                conn.execute(
                    "SELECT COUNT(*) FROM theme_registry WHERE domain_id=? AND status='candidate'",
                    (domain_id,),
                ).fetchone()[0]
                or 0
            ),
            "chains": int(
                conn.execute(
                    "SELECT COUNT(*) FROM chain_candidate_node WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
                or 0
            ),
            "stocks": int(
                conn.execute(
                    "SELECT COUNT(*) FROM stock_candidate_pool WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
                or 0
            ),
            "followups": int(
                conn.execute(
                    "SELECT COUNT(*) FROM governance_followup_task WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
                or 0
            ),
        }
    finally:
        conn.close()


def _pick_focus_section(action_counts: Dict[str, int]) -> str:
    ordered_keys = ["followups", "themes", "chains", "stocks"]
    best_key = max(ordered_keys, key=lambda key: (int(action_counts.get(key, 0) or 0), -ordered_keys.index(key)))
    if int(action_counts.get(best_key, 0) or 0) <= 0:
        return SECTION_LABELS["themes"]
    return SECTION_LABELS[best_key]


def _next_report_status(existing_status: str, summary: Dict[str, Any]) -> str:
    pending_total = int(summary.get("pending_theme_candidates_count", 0) or 0)
    pending_total += int(summary.get("pending_chain_candidates", 0) or 0)
    pending_total += int(summary.get("pending_stock_candidates", 0) or 0)
    pending_total += int(summary.get("pending_followup_count", 0) or 0)
    if pending_total <= 0:
        return "applied"
    normalized = str(existing_status or "pending").strip()
    if normalized == "reviewed":
        return "reviewed"
    return "pending"


def _build_digest(summary: Dict[str, Any], action_counts: Dict[str, int]) -> list[str]:
    digest: list[str] = []
    if summary.get("pending_theme_candidates"):
        themes = [str(item.get("theme_name") or "") for item in summary.get("pending_theme_candidates", [])[:3] if str(item.get("theme_name") or "")]
        if themes:
            digest.append("题材候选: " + " / ".join(themes))
    if summary.get("pending_chain_sample"):
        nodes = [str(item.get("node_name") or "") for item in summary.get("pending_chain_sample", [])[:3] if str(item.get("node_name") or "")]
        if nodes:
            digest.append("链节点候选: " + " / ".join(nodes))
    if summary.get("pending_stock_sample"):
        stocks = [
            f"{str(item.get('stock_name') or '').strip()} {str(item.get('stock_code') or '').strip()}".strip()
            for item in summary.get("pending_stock_sample", [])[:3]
        ]
        stocks = [item for item in stocks if item]
        if stocks:
            digest.append("个股候选: " + " / ".join(stocks))
    if int(action_counts.get("followups", 0) or 0) > 0:
        digest.append(f"待回填任务: {int(action_counts.get('followups', 0) or 0)} 个")
    return digest[:4]


def build_domain_change_summary(domain_id: str, report_date: str, lookback_days: int = 7) -> Dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        cutoff = (date.fromisoformat(report_date) - timedelta(days=max(lookback_days, 1) - 1)).isoformat()
        runtime_rows = conn.execute(
            """SELECT theme_name, MAX(total_score) AS max_score, MAX(date) AS last_seen
               FROM theme_hot_score
               WHERE domain_id=? AND date>=? AND date<=?
               GROUP BY theme_name
               ORDER BY max_score DESC""",
            (domain_id, cutoff, report_date),
        ).fetchall()
        registry_rows = conn.execute(
            "SELECT theme_name, status, confidence, source, last_seen_date FROM theme_registry WHERE domain_id=?",
            (domain_id,),
        ).fetchall()
        registry_map = {row["theme_name"]: dict(row) for row in registry_rows}

        new_candidates: list[Dict[str, Any]] = []
        official_live: list[Dict[str, Any]] = []
        rejected_seen_again: list[Dict[str, Any]] = []
        for row in runtime_rows:
            item = {
                "theme_name": row["theme_name"],
                "max_score": float(row["max_score"] or 0.0),
                "last_seen": row["last_seen"],
            }
            registry_row = registry_map.get(row["theme_name"], {})
            status = registry_row.get("status")
            if status == "official":
                official_live.append(item)
            elif status == "rejected":
                rejected_seen_again.append(item)
            else:
                new_candidates.append(item)

        pending_theme_rows = conn.execute(
            """SELECT theme_name, source, confidence, first_seen_date, last_seen_date
               FROM theme_registry
               WHERE domain_id=? AND status='candidate'
               ORDER BY last_seen_date DESC, confidence DESC, theme_name
               LIMIT 8""",
            (domain_id,),
        ).fetchall()
        pending_chain_rows = conn.execute(
            """SELECT node_name, target_scope, target_subchain_id, reason, confidence
               FROM chain_candidate_node
               WHERE domain_id=? AND status='pending'
               ORDER BY created_at DESC, confidence DESC
               LIMIT 8""",
            (domain_id,),
        ).fetchall()
        pending_stock_rows = conn.execute(
            """SELECT stock_code, stock_name, theme_name, chain_node_id, reason, confidence
               FROM stock_candidate_pool
               WHERE domain_id=? AND status='pending'
               ORDER BY created_at DESC, confidence DESC, stock_code
               LIMIT 8""",
            (domain_id,),
        ).fetchall()

        live_counts = _get_live_action_counts(domain_id)
        summary = {
            "domain_id": domain_id,
            "report_date": report_date,
            "lookback_days": lookback_days,
            "official_live_count": len(official_live),
            "new_candidate_count": len(new_candidates),
            "rejected_seen_again_count": len(rejected_seen_again),
            "new_candidates": new_candidates[:12],
            "rejected_seen_again": rejected_seen_again[:12],
            "pending_theme_candidates": [dict(row) for row in pending_theme_rows],
            "pending_chain_sample": [dict(row) for row in pending_chain_rows],
            "pending_stock_sample": [dict(row) for row in pending_stock_rows],
            "pending_theme_candidates_count": live_counts["themes"],
            "pending_chain_candidates": live_counts["chains"],
            "pending_stock_candidates": live_counts["stocks"],
            "pending_followup_count": live_counts["followups"],
        }
        return summary
    finally:
        conn.close()


def create_or_update_domain_change_report(
    domain_id: str,
    *,
    report_date: Optional[str] = None,
    lookback_days: int = 7,
) -> Dict[str, Any]:
    ensure_governance_schema()
    report_date = report_date or date.today().isoformat()
    summary = build_domain_change_summary(domain_id, report_date, lookback_days=lookback_days)
    summary["llm_digest"] = _generate_llm_digest(domain_id, summary)
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT * FROM domain_change_report WHERE domain_id=? AND report_date=? AND report_type='mixed'",
            (domain_id, report_date),
        ).fetchone()
        if existing:
            before = dict(existing)
            next_status = _next_report_status(str(existing["status"] or "pending"), summary)
            conn.execute(
                """UPDATE domain_change_report
                   SET summary_json=?, status=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (_to_json(summary), next_status, existing["id"]),
            )
            row = conn.execute("SELECT * FROM domain_change_report WHERE id=?", (existing["id"],)).fetchone()
            _audit(conn, "domain_change_report", f"{domain_id}:{report_date}:mixed", domain_id, "refresh", before, dict(row), "report refresh")
        else:
            next_status = _next_report_status("pending", summary)
            conn.execute(
                """INSERT INTO domain_change_report
                   (domain_id, report_date, report_type, summary_json, status)
                   VALUES (?,?,?,?,?)""",
                (domain_id, report_date, "mixed", _to_json(summary), next_status),
            )
            row = conn.execute(
                "SELECT * FROM domain_change_report WHERE domain_id=? AND report_date=? AND report_type='mixed'",
                (domain_id, report_date),
            ).fetchone()
            _audit(conn, "domain_change_report", f"{domain_id}:{report_date}:mixed", domain_id, "insert", None, dict(row), "report insert")
        conn.commit()
        payload = dict(row)
        payload["summary"] = summary
        return payload
    finally:
        conn.close()


def list_domain_change_reports(domain_id: str, statuses: Optional[list[str]] = None, limit: int = 20) -> list[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: list[Any] = [domain_id]
        sql = "SELECT * FROM domain_change_report WHERE domain_id=?"
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY report_date DESC, created_at DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["summary"] = _from_json(item.get("summary_json"), {})
            result.append(item)
        return result
    finally:
        conn.close()


def set_domain_change_report_status(report_id: int, status: str, note: str = "") -> Dict[str, Any]:
    ensure_governance_schema()
    if status not in REPORT_STATUSES:
        raise ValueError(f"Unsupported change report status: {status}")
    conn = get_conn()
    try:
        existing = conn.execute("SELECT * FROM domain_change_report WHERE id=?", (report_id,)).fetchone()
        if existing is None:
            raise ValueError(f"Change report not found: {report_id}")
        before = dict(existing)
        conn.execute(
            """UPDATE domain_change_report
               SET status=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (status, report_id),
        )
        row = conn.execute("SELECT * FROM domain_change_report WHERE id=?", (report_id,)).fetchone()
        _audit(
            conn,
            "domain_change_report",
            f"{before.get('domain_id')}:{before.get('report_date')}:{before.get('report_type')}",
            str(before.get("domain_id") or ""),
            status,
            before,
            dict(row),
            note,
        )
        conn.commit()
        payload = dict(row)
        payload["summary"] = _from_json(payload.get("summary_json"), {})
        return payload
    finally:
        conn.close()


def get_latest_actionable_report(domain_id: str) -> Optional[Dict[str, Any]]:
    reports = list_domain_change_reports(domain_id, limit=1)
    if not reports:
        return None
    report = reports[0]
    summary = report.get("summary") or {}
    action_counts = _get_live_action_counts(domain_id)
    action_counts["total"] = sum(action_counts.values())
    if action_counts["total"] == 0:
        derived_status = "cleared"
    elif report.get("status") == "reviewed":
        derived_status = "in_progress"
    else:
        derived_status = str(report.get("status") or "pending")
    focus_section = _pick_focus_section(action_counts)
    highlights = [
        f"新增候选题材 {int(summary.get('new_candidate_count', 0) or 0)} 个",
        f"待审题材 {action_counts['themes']} 个",
        f"待审链节点 {action_counts['chains']} 个",
        f"待审个股 {action_counts['stocks']} 个",
        f"待回填任务 {action_counts['followups']} 个",
    ]
    enriched = dict(report)
    enriched["action_counts"] = action_counts
    enriched["derived_status"] = derived_status
    enriched["highlights"] = highlights
    enriched["focus_section"] = focus_section
    enriched["digest_lines"] = _build_digest(summary, action_counts)
    llm_digest = summary.get("llm_digest") or {}
    enriched["llm_digest"] = llm_digest
    enriched["llm_digest_text"] = str(llm_digest.get("text") or "").strip()
    return enriched


def sync_latest_domain_change_report(domain_id: str) -> Optional[Dict[str, Any]]:
    report = get_latest_actionable_report(domain_id)
    if report is None:
        return None
    if report.get("action_counts", {}).get("total", 0) == 0 and report.get("status") != "applied":
        return set_domain_change_report_status(int(report["id"]), "applied", note="auto-close after governance queue cleared")
    return report
