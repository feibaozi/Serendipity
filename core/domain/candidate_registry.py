"""Candidate-governance registry for themes, chain nodes, and stock pools."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
import uuid
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from db.connection import get_conn, init_db, run_migrations
from core.stock.stock_resolver import is_a_share_code, resolve_a_share_name


VALID_STATUSES = {"official", "candidate", "pending", "rejected", "archived", "applied", "deferred", "reviewed"}


def ensure_governance_schema() -> None:
    """Ensure governance tables exist for long-lived local DBs."""
    try:
        run_migrations()
    except Exception:
        init_db()


def _to_json(payload: Any) -> str:
    return json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)


def _from_json(text: Any, default: Any) -> Any:
    if not text:
        return default
    if isinstance(text, (dict, list)):
        return text
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return default


def _normalize_stock_name(stock_code: str, stock_name: str) -> str:
    """Prefer a resolved A-share short name over an empty/code-only label."""
    code = str(stock_code or "").strip()
    name = str(stock_name or "").strip()
    if is_a_share_code(code) and (not name or name == code):
        resolved = resolve_a_share_name(code)
        if resolved and resolved != code:
            return resolved
    return name or code


def _audit(conn, entity_type: str, entity_key: str, domain_id: str, action: str, before: Any, after: Any, note: str = "") -> None:
    conn.execute(
        """INSERT INTO governance_audit_log
           (entity_type, entity_key, domain_id, action, before_json, after_json, note)
           VALUES (?,?,?,?,?,?,?)""",
        (
            entity_type,
            entity_key,
            domain_id,
            action,
            _to_json(before) if before is not None else None,
            _to_json(after) if after is not None else None,
            note,
        ),
    )


def get_domain_governance_summary(domain_id: str) -> Dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        theme_rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt
               FROM theme_registry
               WHERE domain_id=?
               GROUP BY status""",
            (domain_id,),
        ).fetchall()
        chain_rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt
               FROM chain_candidate_node
               WHERE domain_id=?
               GROUP BY status""",
            (domain_id,),
        ).fetchall()
        stock_rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt
               FROM stock_candidate_pool
               WHERE domain_id=?
               GROUP BY status""",
            (domain_id,),
        ).fetchall()
        report_rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt
               FROM domain_change_report
               WHERE domain_id=?
               GROUP BY status""",
            (domain_id,),
        ).fetchall()
        latest_report = conn.execute(
            """SELECT report_date, report_type, status
               FROM domain_change_report
               WHERE domain_id=?
               ORDER BY report_date DESC, created_at DESC
               LIMIT 1""",
            (domain_id,),
        ).fetchone()
        return {
            "themes": {row["status"]: int(row["cnt"]) for row in theme_rows},
            "chain_candidates": {row["status"]: int(row["cnt"]) for row in chain_rows},
            "stock_candidates": {row["status"]: int(row["cnt"]) for row in stock_rows},
            "reports": {row["status"]: int(row["cnt"]) for row in report_rows},
            "latest_report": dict(latest_report) if latest_report else None,
        }
    finally:
        conn.close()


def list_theme_registry(domain_id: str, statuses: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
        sql = """SELECT domain_id, theme_name, status, source, first_seen_date, last_seen_date,
                        linked_subchain_id, confidence, approval_note, created_at, updated_at
                 FROM theme_registry
                 WHERE domain_id=?"""
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY CASE status WHEN 'candidate' THEN 0 WHEN 'official' THEN 1 ELSE 2 END, last_seen_date DESC, confidence DESC, theme_name"
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def sync_domain_theme_registry(
    domain_id: str,
    lookback_days: int = 7,
    anchor_date: Optional[str] = None,
    auto_report: bool = False,
) -> Dict[str, Any]:
    """Seed or refresh theme registry from runtime themes and research promotions."""
    ensure_governance_schema()
    conn = get_conn()
    try:
        anchor = date.fromisoformat(anchor_date) if anchor_date else date.today()
        cutoff = (anchor - timedelta(days=max(lookback_days, 1) - 1)).isoformat()
        theme_rows = conn.execute(
            """SELECT theme_name,
                      MIN(date) AS first_seen,
                      MAX(date) AS last_seen,
                      MAX(total_score) AS max_score
               FROM theme_hot_score
               WHERE domain_id=? AND date>=? AND date<=?
               GROUP BY theme_name""",
            (domain_id, cutoff, anchor.isoformat()),
        ).fetchall()
        official_names = {
            row["theme_name"]
            for row in conn.execute(
                "SELECT theme_name FROM research_projects WHERE domain_id=? AND status!='archived'",
                (domain_id,),
            ).fetchall()
        }
        counts = {"inserted": 0, "updated": 0, "official": 0, "candidate": 0}
        for row in theme_rows:
            theme_name = str(row["theme_name"] or "").strip()
            if not theme_name:
                continue
            desired_status = "official" if theme_name in official_names else "candidate"
            confidence = round(min(1.0, float(row["max_score"] or 0.0) / 100.0), 3)
            existing = conn.execute(
                "SELECT * FROM theme_registry WHERE domain_id=? AND theme_name=?",
                (domain_id, theme_name),
            ).fetchone()
            payload = {
                "domain_id": domain_id,
                "theme_name": theme_name,
                "status": desired_status if existing is None or existing["status"] not in {"rejected", "archived"} else existing["status"],
                "source": "runtime_sync",
                "first_seen_date": row["first_seen"],
                "last_seen_date": row["last_seen"],
                "confidence": confidence,
            }
            if existing is None:
                conn.execute(
                    """INSERT INTO theme_registry
                       (domain_id, theme_name, status, source, first_seen_date, last_seen_date, confidence)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        payload["domain_id"],
                        payload["theme_name"],
                        payload["status"],
                        payload["source"],
                        payload["first_seen_date"],
                        payload["last_seen_date"],
                        payload["confidence"],
                    ),
                )
                _audit(conn, "theme_registry", f"{domain_id}:{theme_name}", domain_id, "insert", None, payload, "runtime sync")
                counts["inserted"] += 1
            else:
                before = dict(existing)
                next_status = payload["status"]
                if before["status"] in {"rejected", "archived"}:
                    next_status = before["status"]
                elif before["status"] == "official" or theme_name in official_names:
                    next_status = "official"
                conn.execute(
                    """UPDATE theme_registry
                       SET status=?, source=?, first_seen_date=COALESCE(first_seen_date, ?),
                           last_seen_date=?, confidence=?, updated_at=CURRENT_TIMESTAMP
                       WHERE domain_id=? AND theme_name=?""",
                    (
                        next_status,
                        "runtime_sync",
                        row["first_seen"],
                        row["last_seen"],
                        confidence,
                        domain_id,
                        theme_name,
                    ),
                )
                after = conn.execute(
                    "SELECT * FROM theme_registry WHERE domain_id=? AND theme_name=?",
                    (domain_id, theme_name),
                ).fetchone()
                _audit(conn, "theme_registry", f"{domain_id}:{theme_name}", domain_id, "sync", before, dict(after), "runtime sync")
                counts["updated"] += 1
            counts[payload["status"] if payload["status"] in counts else "candidate"] += 1
        conn.commit()
        counts["total_runtime_themes"] = len(theme_rows)
        if auto_report:
            generate_domain_change_report(domain_id, report_date=anchor.isoformat(), lookback_days=lookback_days)
        return counts
    finally:
        conn.close()


def set_theme_registry_status(domain_id: str, theme_name: str, status: str, note: str = "") -> Dict[str, Any]:
    ensure_governance_schema()
    if status not in VALID_STATUSES:
        raise ValueError(f"Unsupported theme registry status: {status}")
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT * FROM theme_registry WHERE domain_id=? AND theme_name=?",
            (domain_id, theme_name),
        ).fetchone()
        if existing is None:
            conn.execute(
                """INSERT INTO theme_registry
                   (domain_id, theme_name, status, source, approval_note, first_seen_date, last_seen_date)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    domain_id,
                    theme_name,
                    status,
                    "manual",
                    note,
                    date.today().isoformat(),
                    date.today().isoformat(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM theme_registry WHERE domain_id=? AND theme_name=?",
                (domain_id, theme_name),
            ).fetchone()
            _audit(conn, "theme_registry", f"{domain_id}:{theme_name}", domain_id, "insert", None, dict(row), note)
        else:
            before = dict(existing)
            conn.execute(
                """UPDATE theme_registry
                   SET status=?, approval_note=?, updated_at=CURRENT_TIMESTAMP
                   WHERE domain_id=? AND theme_name=?""",
                (status, note, domain_id, theme_name),
            )
            row = conn.execute(
                "SELECT * FROM theme_registry WHERE domain_id=? AND theme_name=?",
                (domain_id, theme_name),
            ).fetchone()
            _audit(conn, "theme_registry", f"{domain_id}:{theme_name}", domain_id, status, before, dict(row), note)
        conn.commit()
        return dict(row)
    finally:
        conn.close()


def register_chain_candidate(
    domain_id: str,
    node_name: str,
    target_scope: str = "global",
    target_subchain_id: str = "",
    reason: str = "",
    confidence: float = 0.0,
    source_payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        candidate_id = str(uuid.uuid4())
        source_payload_json = _to_json(source_payload)
        existing = conn.execute(
            """SELECT * FROM chain_candidate_node
               WHERE domain_id=? AND node_name=? AND COALESCE(target_subchain_id,'')=?
                     AND COALESCE(source_payload,'')=?""",
            (domain_id, node_name, target_subchain_id or "", source_payload_json),
        ).fetchone()
        if existing:
            before = dict(existing)
            conn.execute(
                """UPDATE chain_candidate_node
                   SET target_scope=?, reason=?, status='pending', confidence=?,
                       source_payload=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (
                    target_scope,
                    reason,
                    confidence,
                    source_payload_json,
                    existing["id"],
                ),
            )
            row = conn.execute("SELECT * FROM chain_candidate_node WHERE id=?", (existing["id"],)).fetchone()
            _audit(conn, "chain_candidate_node", str(existing["id"]), domain_id, "refresh", before, dict(row), reason)
            conn.commit()
            payload = dict(row)
            payload["_action"] = "refresh"
            return payload
        conn.execute(
            """INSERT INTO chain_candidate_node
               (domain_id, candidate_id, target_scope, target_subchain_id, node_name,
                parent_hint, reason, status, confidence, source_payload)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                domain_id,
                candidate_id,
                target_scope,
                target_subchain_id or None,
                node_name,
                "",
                reason,
                "pending",
                confidence,
                source_payload_json,
            ),
        )
        row = conn.execute("SELECT * FROM chain_candidate_node WHERE candidate_id=?", (candidate_id,)).fetchone()
        _audit(conn, "chain_candidate_node", candidate_id, domain_id, "insert", None, dict(row), reason)
        conn.commit()
        payload = dict(row)
        payload["_action"] = "insert"
        return payload
    finally:
        conn.close()


def sync_graph_supplement_candidates(domain_id: str) -> Dict[str, int]:
    """Promote pending graph supplement suggestions into governance candidate rows."""
    ensure_governance_schema()
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT suggestion_id, subchain_id, project_chain_id, confidence, status, payload_json
               FROM graph_supplement_suggestions
               WHERE domain_id=? AND status IN ('pending', 'auto_merge')
               ORDER BY created_at DESC""",
            (domain_id,),
        ).fetchall()
        inserted = 0
        refreshed = 0
        for row in rows:
            payload = _from_json(row["payload_json"], {})
            node_name = str(payload.get("node_label") or payload.get("payload", {}).get("label") or "").strip()
            if not node_name:
                continue
            suggestion_key = str(row["suggestion_id"])
            existing = conn.execute(
                "SELECT * FROM chain_candidate_node WHERE candidate_id=?",
                (suggestion_key,),
            ).fetchone()
            reason = f"项目链补图建议 | project={row['project_chain_id'] or '-'}"
            source_payload = payload.get("payload") or payload
            if existing:
                before = dict(existing)
                conn.execute(
                    """UPDATE chain_candidate_node
                       SET target_scope=?, target_subchain_id=?, node_name=?, reason=?,
                           status='pending', confidence=?, source_payload=?, updated_at=CURRENT_TIMESTAMP
                       WHERE candidate_id=?""",
                    (
                        "subchain" if row["subchain_id"] else "project",
                        row["subchain_id"],
                        node_name,
                        reason,
                        float(row["confidence"] or 0.0),
                        _to_json(source_payload),
                        suggestion_key,
                    ),
                )
                after = conn.execute(
                    "SELECT * FROM chain_candidate_node WHERE candidate_id=?",
                    (suggestion_key,),
                ).fetchone()
                _audit(conn, "chain_candidate_node", suggestion_key, domain_id, "refresh", before, dict(after), reason)
                refreshed += 1
            else:
                conn.execute(
                    """INSERT INTO chain_candidate_node
                       (domain_id, candidate_id, target_scope, target_subchain_id, node_name,
                        parent_hint, reason, status, confidence, source_payload)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (
                        domain_id,
                        suggestion_key,
                        "subchain" if row["subchain_id"] else "project",
                        row["subchain_id"],
                        node_name,
                        "",
                        reason,
                        "pending",
                        float(row["confidence"] or 0.0),
                        _to_json(source_payload),
                    ),
                )
                created = conn.execute(
                    "SELECT * FROM chain_candidate_node WHERE candidate_id=?",
                    (suggestion_key,),
                ).fetchone()
                _audit(conn, "chain_candidate_node", suggestion_key, domain_id, "insert", None, dict(created), reason)
                inserted += 1
        conn.commit()
        return {"scanned": len(rows), "inserted": inserted, "refreshed": refreshed}
    finally:
        conn.close()


def register_stock_candidate(
    domain_id: str,
    stock_code: str,
    stock_name: str,
    theme_name: str = "",
    chain_node_id: str = "",
    reason: str = "",
    confidence: float = 0.0,
    source: str = "manual",
) -> Dict[str, Any]:
    ensure_governance_schema()
    stock_name = _normalize_stock_name(stock_code, stock_name)
    conn = get_conn()
    try:
        existing = conn.execute(
            """SELECT * FROM stock_candidate_pool
               WHERE domain_id=? AND stock_code=? AND COALESCE(theme_name,'')=? AND COALESCE(chain_node_id,'')=?""",
            (domain_id, stock_code, theme_name or "", chain_node_id or ""),
        ).fetchone()
        if existing:
            before = dict(existing)
            conn.execute(
                """UPDATE stock_candidate_pool
                   SET stock_name=?, reason=?, confidence=?, source=?, status='pending', updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (stock_name, reason, confidence, source, existing["id"]),
            )
            row = conn.execute("SELECT * FROM stock_candidate_pool WHERE id=?", (existing["id"],)).fetchone()
            _audit(conn, "stock_candidate_pool", f"{domain_id}:{stock_code}:{theme_name}:{chain_node_id}", domain_id, "refresh", before, dict(row), reason)
            action = "refresh"
        else:
            conn.execute(
                """INSERT INTO stock_candidate_pool
                   (domain_id, theme_name, stock_code, stock_name, chain_node_id, status, reason, confidence, source)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (domain_id, theme_name or None, stock_code, stock_name, chain_node_id or None, "pending", reason, confidence, source),
            )
            row = conn.execute(
                """SELECT * FROM stock_candidate_pool
                   WHERE domain_id=? AND stock_code=? AND COALESCE(theme_name,'')=? AND COALESCE(chain_node_id,'')=?""",
                (domain_id, stock_code, theme_name or "", chain_node_id or ""),
            ).fetchone()
            _audit(conn, "stock_candidate_pool", f"{domain_id}:{stock_code}:{theme_name}:{chain_node_id}", domain_id, "insert", None, dict(row), reason)
            action = "insert"
        conn.commit()
        payload = dict(row)
        payload["_action"] = action
        return payload
    finally:
        conn.close()


def sync_stock_candidates_from_scores(
    domain_id: str,
    anchor_date: Optional[str] = None,
    score_threshold: float = 55.0,
    per_theme_limit: int = 3,
) -> Dict[str, int]:
    """Seed candidate stock pool from latest scored names that are not already in watchlist."""
    ensure_governance_schema()
    conn = get_conn()
    try:
        latest_date = anchor_date or conn.execute(
            "SELECT MAX(date) FROM stock_five_dim_score WHERE domain_id=?",
            (domain_id,),
        ).fetchone()[0]
        if not latest_date:
            return {"latest_date": 0, "inserted": 0, "refreshed": 0, "themes": 0}

        rows = conn.execute(
            """SELECT date, stock_code, stock_name, theme_name, chain_node_id, total_score
               FROM stock_five_dim_score
               WHERE domain_id=? AND date=? AND total_score>=?
               ORDER BY theme_name, total_score DESC, stock_code""",
            (domain_id, latest_date, score_threshold),
        ).fetchall()
        watchlist = {
            (str(r["stock_code"] or "").strip(), str(r["theme_name"] or "").strip(), str(r["chain_node_id"] or "").strip())
            for r in conn.execute(
                """SELECT stock_code, theme_name, chain_node_id
                   FROM user_watchlist
                   WHERE domain_id=? AND status='watching'""",
                (domain_id,),
            ).fetchall()
        }
        per_theme_seen: Dict[str, int] = {}
        inserted = 0
        refreshed = 0
        theme_counter = set()
        for row in rows:
            theme_name = str(row["theme_name"] or "").strip()
            stock_code = str(row["stock_code"] or "").strip()
            chain_node_id = str(row["chain_node_id"] or "").strip()
            if not stock_code or not theme_name:
                continue
            if (stock_code, theme_name, chain_node_id) in watchlist:
                continue
            if per_theme_seen.get(theme_name, 0) >= per_theme_limit:
                continue
            result = register_stock_candidate(
                domain_id,
                stock_code,
                _normalize_stock_name(stock_code, str(row["stock_name"] or "")),
                theme_name=theme_name,
                chain_node_id=chain_node_id,
                reason=f"最新五维分 {float(row['total_score'] or 0):.1f} | date={latest_date}",
                confidence=round(min(1.0, float(row["total_score"] or 0.0) / 100.0), 3),
                source="score_sync",
            )
            if result.get("_action") == "insert":
                inserted += 1
            else:
                refreshed += 1
            per_theme_seen[theme_name] = per_theme_seen.get(theme_name, 0) + 1
            theme_counter.add(theme_name)
        return {
            "latest_date": latest_date,
            "inserted": inserted,
            "refreshed": refreshed,
            "themes": len(theme_counter),
        }
    finally:
        conn.close()


def list_chain_candidates(domain_id: str, statuses: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
        sql = "SELECT * FROM chain_candidate_node WHERE domain_id=?"
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY created_at DESC, confidence DESC"
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def list_stock_candidates(domain_id: str, statuses: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
        sql = "SELECT * FROM stock_candidate_pool WHERE domain_id=?"
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY created_at DESC, confidence DESC, stock_code"
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def set_candidate_row_status(table_name: str, row_id: int, status: str, note: str = "") -> Dict[str, Any]:
    ensure_governance_schema()
    if status not in VALID_STATUSES:
        raise ValueError(f"Unsupported candidate status: {status}")
    table = {
        "chain_candidate_node": ("id", "domain_id"),
        "stock_candidate_pool": ("id", "domain_id"),
        "domain_change_report": ("id", "domain_id"),
    }.get(table_name)
    if table is None:
        raise ValueError(f"Unsupported governance table: {table_name}")
    pk_col, domain_col = table
    conn = get_conn()
    try:
        existing = conn.execute(f"SELECT * FROM {table_name} WHERE {pk_col}=?", (row_id,)).fetchone()
        if existing is None:
            raise ValueError(f"Governance row not found in {table_name}: {row_id}")
        before = dict(existing)
        note_column = "approval_note" if "approval_note" in before else None
        if note_column:
            conn.execute(
                f"UPDATE {table_name} SET status=?, {note_column}=?, updated_at=CURRENT_TIMESTAMP WHERE {pk_col}=?",
                (status, note, row_id),
            )
        else:
            conn.execute(
                f"UPDATE {table_name} SET status=?, updated_at=CURRENT_TIMESTAMP WHERE {pk_col}=?",
                (status, row_id),
            )
        row = conn.execute(f"SELECT * FROM {table_name} WHERE {pk_col}=?", (row_id,)).fetchone()
        _audit(conn, table_name, str(row_id), str(before.get(domain_col) or ""), status, before, dict(row), note)
        conn.commit()
        return dict(row)
    finally:
        conn.close()


def generate_domain_change_report(domain_id: str, report_date: Optional[str] = None, lookback_days: int = 7) -> Dict[str, Any]:
    """Summarize runtime-vs-registry drift for one domain."""
    ensure_governance_schema()
    report_date = report_date or date.today().isoformat()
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
            "SELECT theme_name, status FROM theme_registry WHERE domain_id=?",
            (domain_id,),
        ).fetchall()
        registry_map = {row["theme_name"]: row["status"] for row in registry_rows}
        new_candidates: List[Dict[str, Any]] = []
        official_live: List[Dict[str, Any]] = []
        rejected_seen_again: List[Dict[str, Any]] = []
        for row in runtime_rows:
            item = {
                "theme_name": row["theme_name"],
                "max_score": float(row["max_score"] or 0.0),
                "last_seen": row["last_seen"],
            }
            status = registry_map.get(row["theme_name"])
            if status == "official":
                official_live.append(item)
            elif status == "rejected":
                rejected_seen_again.append(item)
            else:
                new_candidates.append(item)
        summary = {
            "domain_id": domain_id,
            "report_date": report_date,
            "lookback_days": lookback_days,
            "official_live_count": len(official_live),
            "new_candidate_count": len(new_candidates),
            "rejected_seen_again_count": len(rejected_seen_again),
            "new_candidates": new_candidates[:12],
            "rejected_seen_again": rejected_seen_again[:12],
            "pending_chain_candidates": conn.execute(
                "SELECT COUNT(*) FROM chain_candidate_node WHERE domain_id=? AND status='pending'",
                (domain_id,),
            ).fetchone()[0],
            "pending_stock_candidates": conn.execute(
                "SELECT COUNT(*) FROM stock_candidate_pool WHERE domain_id=? AND status='pending'",
                (domain_id,),
            ).fetchone()[0],
        }
        existing = conn.execute(
            "SELECT * FROM domain_change_report WHERE domain_id=? AND report_date=? AND report_type='mixed'",
            (domain_id, report_date),
        ).fetchone()
        if existing:
            before = dict(existing)
            conn.execute(
                """UPDATE domain_change_report
                   SET summary_json=?, status='pending', updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (_to_json(summary), existing["id"]),
            )
            row = conn.execute("SELECT * FROM domain_change_report WHERE id=?", (existing["id"],)).fetchone()
            _audit(conn, "domain_change_report", f"{domain_id}:{report_date}:mixed", domain_id, "refresh", before, dict(row), "report refresh")
        else:
            conn.execute(
                """INSERT INTO domain_change_report
                   (domain_id, report_date, report_type, summary_json, status)
                   VALUES (?,?,?,?,?)""",
                (domain_id, report_date, "mixed", _to_json(summary), "pending"),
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


def list_domain_change_reports(domain_id: str, statuses: Optional[List[str]] = None, limit: int = 20) -> List[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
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




def _get_governance_runtime_settings() -> Dict[str, Any]:
    try:
        from core.llm.key_pool import KeyPool

        return KeyPool().get_runtime_settings()
    except Exception:
        return {
            "default_timeout_sec": 90,
            "retry_count": 1,
            "retry_backoff_sec": 1.5,
            "max_workers": 4,
            "governance_domain_workers": 2,
        }


def _run_governance_components(
    domain_id: str,
    *,
    anchor_date: Optional[str] = None,
    lookback_days: int = 7,
    score_threshold: float = 55.0,
    component_workers: Optional[int] = None,
) -> Dict[str, Any]:
    runtime = _get_governance_runtime_settings()
    max_workers = component_workers or runtime.get("governance_component_workers") or 3
    max_workers = max(1, min(int(max_workers), 3))

    tasks = {
        "themes": lambda: sync_domain_theme_registry(
            domain_id,
            lookback_days=lookback_days,
            anchor_date=anchor_date,
            auto_report=False,
        ),
        "chain_candidates": lambda: sync_graph_supplement_candidates(domain_id),
        "stock_candidates": lambda: sync_stock_candidates_from_scores(
            domain_id,
            anchor_date=anchor_date,
            score_threshold=score_threshold,
        ),
    }

    results: Dict[str, Any] = {}
    if max_workers == 1:
        for key, fn in tasks.items():
            results[key] = fn()
        return results

    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="governance-component") as executor:
        future_map = {executor.submit(fn): key for key, fn in tasks.items()}
        for future in as_completed(future_map):
            key = future_map[future]
            results[key] = future.result()

    return {
        "themes": results.get("themes") or {},
        "chain_candidates": results.get("chain_candidates") or {},
        "stock_candidates": results.get("stock_candidates") or {},
    }

def _build_governance_artifact_summary(
    domain_id: str,
    component_results: Dict[str, Any],
    report: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    governance = get_domain_governance_summary(domain_id)
    theme_counts = governance.get("themes") or {}
    chain_counts = governance.get("chain_candidates") or {}
    stock_counts = governance.get("stock_candidates") or {}
    report_counts = governance.get("reports") or {}
    latest_report = governance.get("latest_report") or {}
    report_summary = (report or {}).get("summary") or {}
    theme_runtime = component_results.get("themes") or {}
    chain_runtime = component_results.get("chain_candidates") or {}
    stock_runtime = component_results.get("stock_candidates") or {}
    return {
        "official": {
            "themes": int(theme_counts.get("official", 0) or 0),
        },
        "candidate": {
            "themes": int(theme_counts.get("candidate", 0) or 0),
            "chain_nodes": int(chain_counts.get("pending", 0) or 0),
            "stocks": int(stock_counts.get("pending", 0) or 0),
        },
        "followups": {
            "pending": int(report_summary.get("pending_followup_count", 0) or 0),
        },
        "reports": {
            "pending": int(report_counts.get("pending", 0) or 0),
            "latest_status": str(latest_report.get("status") or ""),
        },
        "runtime": {
            "theme_registry_inserts": int(theme_runtime.get("inserted", 0) or 0),
            "theme_registry_updates": int(theme_runtime.get("updated", 0) or 0),
            "official_themes_seen": int(theme_runtime.get("official", 0) or 0),
            "candidate_themes_seen": int(theme_runtime.get("candidate", 0) or 0),
            "chain_candidate_inserts": int(chain_runtime.get("inserted", 0) or 0),
            "stock_candidate_inserts": int(stock_runtime.get("inserted", 0) or 0),
        },
    }


def refresh_domain_governance(
    domain_id: str,
    *,
    anchor_date: Optional[str] = None,
    lookback_days: int = 7,
    auto_report: bool = True,
    score_threshold: float = 55.0,
    component_workers: Optional[int] = None,
) -> Dict[str, Any]:
    """Refresh all currently-supported governance candidate sources for a domain."""
    component_results = _run_governance_components(
        domain_id,
        anchor_date=anchor_date,
        lookback_days=lookback_days,
        score_threshold=score_threshold,
        component_workers=component_workers,
    )
    report = None
    if auto_report:
        report = generate_domain_change_report(
            domain_id,
            report_date=anchor_date,
            lookback_days=lookback_days,
        )
    artifact_summary = _build_governance_artifact_summary(domain_id, component_results, report)
    return {
        "themes": component_results.get("themes") or {},
        "chain_candidates": component_results.get("chain_candidates") or {},
        "stock_candidates": component_results.get("stock_candidates") or {},
        "report": report,
        "artifact_summary": artifact_summary,
    }


def generate_domain_change_report(domain_id: str, report_date: Optional[str] = None, lookback_days: int = 7) -> Dict[str, Any]:
    """Summarize runtime-vs-registry drift for one domain."""
    from core.domain.change_report import create_or_update_domain_change_report

    return create_or_update_domain_change_report(
        domain_id,
        report_date=report_date,
        lookback_days=lookback_days,
    )



def list_domain_change_reports(domain_id: str, statuses: Optional[List[str]] = None, limit: int = 20) -> List[Dict[str, Any]]:
    from core.domain.change_report import list_domain_change_reports as _list_domain_change_reports

    return _list_domain_change_reports(domain_id, statuses=statuses, limit=limit)
