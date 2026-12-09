"""Research workflow persistence and review helpers."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

from core.pipeline import resolve_domain_id
from db.connection import get_conn
from core.backtest.decision_quality import evaluate_decision_quality

ACTION_ALIASES = {
    "promoted": "promote_to_module2",
    "watched": "watch",
    "ignored": "ignore",
    "promote": "promote_to_module2",
}

ACTION_LABELS = {
    "promote_to_module2": "推送研究",
    "watch": "加入观察",
    "ignore": "忽略",
    "archive_research": "归档研究",
}


def _deduplicate_active_research_projects(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT domain_id, theme_name, GROUP_CONCAT(id) AS ids
        FROM research_projects
        WHERE COALESCE(status, 'active') != 'archived'
        GROUP BY domain_id, theme_name
        HAVING COUNT(*) > 1
        """
    ).fetchall()
    for row in rows:
        ids = [int(item) for item in str(row["ids"] or "").split(",") if str(item).strip()]
        if len(ids) <= 1:
            continue
        keep_id = max(ids)
        archive_ids = [item for item in ids if item != keep_id]
        conn.executemany(
            """
            UPDATE research_projects
            SET status='archived', last_updated=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            [(item,) for item in archive_ids],
        )


def _normalize_action_type(action_type: str) -> str:
    return ACTION_ALIASES.get(str(action_type or "").strip(), str(action_type or "").strip())


def ensure_runtime_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(theme_pool_actions)")}
        if "domain_id" not in columns:
            conn.execute("ALTER TABLE theme_pool_actions ADD COLUMN domain_id VARCHAR(30)")
        project_columns = {row["name"] for row in conn.execute("PRAGMA table_info(research_projects)")}
        for column_name, ddl in [
            ("subchain_id", "ALTER TABLE research_projects ADD COLUMN subchain_id VARCHAR(120)"),
            ("project_chain_id", "ALTER TABLE research_projects ADD COLUMN project_chain_id VARCHAR(120)"),
            ("project_chain_status", "ALTER TABLE research_projects ADD COLUMN project_chain_status VARCHAR(20) DEFAULT 'pending'"),
            ("chain_focus_node_id", "ALTER TABLE research_projects ADD COLUMN chain_focus_node_id VARCHAR(120)"),
            ("basket_status", "ALTER TABLE research_projects ADD COLUMN basket_status VARCHAR(20) DEFAULT 'pending'"),
            ("current_basket_return", "ALTER TABLE research_projects ADD COLUMN current_basket_return REAL"),
            ("current_excess_return", "ALTER TABLE research_projects ADD COLUMN current_excess_return REAL"),
            ("current_max_drawdown", "ALTER TABLE research_projects ADD COLUMN current_max_drawdown REAL"),
            ("settled_basket_return", "ALTER TABLE research_projects ADD COLUMN settled_basket_return REAL"),
            ("settled_excess_return", "ALTER TABLE research_projects ADD COLUMN settled_excess_return REAL"),
            ("settled_max_drawdown", "ALTER TABLE research_projects ADD COLUMN settled_max_drawdown REAL"),
            ("basket_holding_days", "ALTER TABLE research_projects ADD COLUMN basket_holding_days INTEGER DEFAULT 20"),
            ("basket_days_elapsed", "ALTER TABLE research_projects ADD COLUMN basket_days_elapsed INTEGER DEFAULT 0"),
            ("hot_score_latest", "ALTER TABLE research_projects ADD COLUMN hot_score_latest REAL"),
            ("lifecycle_stage", "ALTER TABLE research_projects ADD COLUMN lifecycle_stage VARCHAR(30)"),
            ("theme_return_30d", "ALTER TABLE research_projects ADD COLUMN theme_return_30d REAL"),
            ("decision_correct", "ALTER TABLE research_projects ADD COLUMN decision_correct INTEGER"),
            ("last_action_label", "ALTER TABLE research_projects ADD COLUMN last_action_label VARCHAR(50)"),
            ("last_action_date", "ALTER TABLE research_projects ADD COLUMN last_action_date VARCHAR(30)"),
        ]:
            if column_name not in project_columns:
                conn.execute(ddl)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_theme_pool_actions_domain_date "
            "ON theme_pool_actions(domain_id, date)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_theme_pool_actions_theme_domain "
            "ON theme_pool_actions(theme_name, domain_id)"
        )
        _deduplicate_active_research_projects(conn)
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_research_projects_active_domain_theme "
            "ON research_projects(domain_id, theme_name) "
            "WHERE COALESCE(status, 'active') != 'archived'"
        )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()


def _as_iso(value: Optional[date | str]) -> str:
    if value is None:
        return date.today().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _fetch_theme_snapshot(
    conn: sqlite3.Connection,
    domain_id: str,
    theme_name: str,
    anchor_date: str,
    *,
    forward: bool,
) -> Optional[dict]:
    comparator = ">=" if forward else "<="
    order = "ASC" if forward else "DESC"
    row = conn.execute(
        f"""
        SELECT date, total_score, lifecycle_stage
        FROM theme_hot_score
        WHERE domain_id=? AND theme_name=? AND date {comparator} ?
        ORDER BY date {order}
        LIMIT 1
        """,
        (domain_id, theme_name, anchor_date),
    ).fetchone()
    # Fallback: use domain_id as theme_name
    if not row:
        row = conn.execute(
            f"""
            SELECT date, total_score, lifecycle_stage
            FROM theme_hot_score
            WHERE domain_id=? AND theme_name=? AND date {comparator} ?
            ORDER BY date {order}
            LIMIT 1
            """,
            (domain_id, domain_id, anchor_date),
        ).fetchone()
    return dict(row) if row else None


def _safe_return(base_score: Optional[float], future_score: Optional[float]) -> Optional[float]:
    if base_score in (None, 0) or future_score is None:
        return None
    return round((float(future_score) - float(base_score)) / float(base_score), 4)


def _decision_correct(action_type: str, return_30d: Optional[float]) -> Optional[int]:
    if return_30d is None:
        return None
    action_type = _normalize_action_type(action_type)
    if action_type == "promote_to_module2":
        return int(return_30d > 0)
    if action_type == "ignore":
        return int(return_30d <= 0.02)
    return None


def upsert_research_project(
    theme_name: str,
    domain_id: str,
    *,
    source: str = "from_pool",
    status: str = "active",
    source_pool_conversation: Optional[str] = None,
    created_date: Optional[date | str] = None,
) -> None:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        created_iso = _as_iso(created_date)
        row = conn.execute(
            """
            SELECT id, created_date
            FROM research_projects
            WHERE domain_id=? AND theme_name=?
            ORDER BY id DESC
            LIMIT 1
            """,
            (domain_id, theme_name),
        ).fetchone()
        if row:
            conn.execute(
                """
                UPDATE research_projects
                SET source=?, source_pool_conversation=?, status=?, last_updated=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (source, source_pool_conversation, status, row["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO research_projects
                    (created_date, domain_id, theme_name, source, source_pool_conversation, status)
                VALUES (?,?,?,?,?,?)
                """,
                (created_iso, domain_id, theme_name, source, source_pool_conversation, status),
            )
        conn.commit()
    finally:
        conn.close()


def update_research_project_graph_context(
    theme_name: str,
    domain_id: str,
    *,
    subchain_id: Optional[str] = None,
    project_chain_id: Optional[str] = None,
    project_chain_status: Optional[str] = None,
    chain_focus_node_id: Optional[str] = None,
    project_id: Optional[int] = None,
) -> None:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        if project_id is not None:
            row = conn.execute(
                """
                SELECT id
                FROM research_projects
                WHERE id=? AND domain_id=? AND theme_name=?
                LIMIT 1
                """,
                (project_id, domain_id, theme_name),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT id
                FROM research_projects
                WHERE domain_id=? AND theme_name=?
                ORDER BY id DESC
                LIMIT 1
                """,
                (domain_id, theme_name),
            ).fetchone()
        if not row:
            return
        conn.execute(
            """
            UPDATE research_projects
            SET subchain_id=?, project_chain_id=?, project_chain_status=?,
                chain_focus_node_id=?, last_updated=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (subchain_id, project_chain_id, project_chain_status, chain_focus_node_id, row["id"]),
        )
        conn.commit()
    finally:
        conn.close()


def record_theme_action(
    theme_name: str,
    domain_id: str,
    action_type: str,
    *,
    user_note: Optional[str] = None,
    action_date: Optional[date | str] = None,
) -> None:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        action_type = _normalize_action_type(action_type)
        action_day = _as_iso(action_date)
        snapshot = _fetch_theme_snapshot(conn, domain_id, theme_name, action_day, forward=False) or {}
        conn.execute(
            """
            INSERT INTO theme_pool_actions
                (timestamp, date, domain_id, theme_name, action_type,
                 hot_score_at_action, lifecycle_at_action, user_note)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                datetime.now().replace(microsecond=0).isoformat(),
                action_day,
                domain_id,
                theme_name,
                action_type,
                snapshot.get("total_score"),
                snapshot.get("lifecycle_stage"),
                user_note,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def archive_research_project(theme_name: str, domain_id: Optional[str] = None) -> None:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        if domain_id:
            conn.execute(
                """
                UPDATE research_projects
                SET status='archived', last_updated=CURRENT_TIMESTAMP
                WHERE theme_name=? AND domain_id=?
                """,
                (theme_name, domain_id),
            )
        else:
            conn.execute(
                """
                UPDATE research_projects
                SET status='archived', last_updated=CURRENT_TIMESTAMP
                WHERE theme_name=?
                """,
                (theme_name,),
            )
        conn.commit()
    finally:
        conn.close()


def hydrate_action_reviews(domain_id: Optional[str] = None, lookback_days: int = 180) -> None:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        params = [(date.today() - timedelta(days=lookback_days)).isoformat()]
        where = ["date >= ?"]
        if domain_id:
            where.append("COALESCE(domain_id, '') = ?")
            params.append(domain_id)
        rows = conn.execute(
            f"""
            SELECT id, date, domain_id, theme_name, action_type,
                   hot_score_at_action, lifecycle_at_action,
                   theme_return_30d, theme_return_60d, theme_return_90d
            FROM theme_pool_actions
            WHERE {' AND '.join(where)}
            ORDER BY timestamp DESC
            """,
            tuple(params),
        ).fetchall()

        for row in rows:
            record = dict(row)
            action_domain = resolve_domain_id(record.get("domain_id") or domain_id)
            base = _fetch_theme_snapshot(conn, action_domain, record["theme_name"], record["date"], forward=False) or {}
            base_score = record.get("hot_score_at_action")
            if base_score in (None, 0):
                base_score = base.get("total_score")

            update_payload = {
                "hot_score_at_action": base_score,
                "lifecycle_at_action": record.get("lifecycle_at_action") or base.get("lifecycle_stage"),
            }

            action_day = date.fromisoformat(str(record["date"]))
            for horizon in (30, 60, 90):
                future_anchor = (action_day + timedelta(days=horizon)).isoformat()
                future = _fetch_theme_snapshot(conn, action_domain, record["theme_name"], future_anchor, forward=True) or {}
                update_payload[f"theme_return_{horizon}d"] = _safe_return(base_score, future.get("total_score"))

            update_payload["decision_correct"] = _decision_correct(
                record["action_type"], update_payload.get("theme_return_30d")
            )

            conn.execute(
                """
                UPDATE theme_pool_actions
                SET domain_id=?, hot_score_at_action=?, lifecycle_at_action=?,
                    theme_return_30d=?, theme_return_60d=?, theme_return_90d=?, decision_correct=?
                WHERE id=?
                """,
                (
                    action_domain,
                    update_payload.get("hot_score_at_action"),
                    update_payload.get("lifecycle_at_action"),
                    update_payload.get("theme_return_30d"),
                    update_payload.get("theme_return_60d"),
                    update_payload.get("theme_return_90d"),
                    update_payload.get("decision_correct"),
                    record["id"],
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _load_actions_df(domain_id: Optional[str] = None, lookback_days: int = 180) -> pd.DataFrame:
    hydrate_action_reviews(domain_id=domain_id, lookback_days=lookback_days)
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        params = [(date.today() - timedelta(days=lookback_days)).isoformat()]
        where = ["date >= ?"]
        if domain_id:
            where.append("COALESCE(domain_id, '') = ?")
            params.append(domain_id)
        rows = conn.execute(
            f"""
            SELECT id, timestamp, date, COALESCE(domain_id, '') AS domain_id,
                   theme_name, action_type, hot_score_at_action, lifecycle_at_action,
                   user_note, theme_return_30d, theme_return_60d, theme_return_90d,
                   decision_correct
            FROM theme_pool_actions
            WHERE {' AND '.join(where)}
            ORDER BY timestamp DESC
            """,
            tuple(params),
        ).fetchall()
        return pd.DataFrame([dict(r) for r in rows])
    finally:
        conn.close()



def sync_basket_replay_to_project(replay: dict) -> None:
    """Sync computed basket replay results back to research_projects table."""
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        theme_name = replay.get("theme_name")
        domain_id = replay.get("domain_id")
        if not theme_name or not domain_id:
            return
        
        # Map replay fields to research_projects columns
        conn.execute(
            """
            UPDATE research_projects
            SET basket_status = ?,
                current_basket_return = ?,
                current_excess_return = ?,
                current_max_drawdown = ?,
                settled_basket_return = ?,
                settled_excess_return = ?,
                settled_max_drawdown = ?,
                basket_holding_days = ?,
                basket_days_elapsed = ?,
                hot_score_latest = ?,
                lifecycle_stage = ?,
                last_updated = CURRENT_TIMESTAMP
            WHERE domain_id = ? AND theme_name = ?
            """,
            (
                replay.get("status", "pending"),
                replay.get("current_basket_return"),
                replay.get("current_excess_return"),
                replay.get("current_max_drawdown"),
                replay.get("basket_return"),
                replay.get("excess_return"),
                replay.get("max_drawdown"),
                replay.get("holding_days", 20),
                replay.get("days_elapsed", 0),
                replay.get("hot_score_at_anchor"),
                replay.get("lifecycle_at_anchor"),
                domain_id,
                theme_name,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_decision_quality_summary(domain_id: Optional[str] = None, lookback_days: int = 180) -> dict:
    actions_df = _load_actions_df(domain_id=domain_id, lookback_days=lookback_days)
    if actions_df.empty:
        return {
            "promoted_count": 0,
            "promoted_accuracy": None,
            "ignored_count": 0,
            "ignored_accuracy": None,
            "missed_opportunities": 0,
            "total_decisions": 0,
            "trend": "积累中",
            "actions": [],
        }

    summary = evaluate_decision_quality(actions_df, pd.DataFrame())
    display_df = actions_df.copy()
    display_df["action_label"] = display_df["action_type"].map(ACTION_LABELS).fillna(display_df["action_type"])
    display_df["review_30d_label"] = display_df["theme_return_30d"].apply(
        lambda x: "--" if pd.isna(x) else f"{float(x):+.1%}"
    )
    display_df["decision_label"] = display_df["decision_correct"].apply(
        lambda x: "--" if pd.isna(x) else ("命中" if int(x) == 1 else "待改进")
    )
    summary["actions"] = display_df[
        [
            "date",
            "theme_name",
            "action_label",
            "hot_score_at_action",
            "lifecycle_at_action",
            "review_30d_label",
            "decision_label",
        ]
    ].to_dict("records")
    return summary


def get_latest_theme_action_map(domain_id: Optional[str] = None) -> dict:
    actions_df = _load_actions_df(domain_id=domain_id, lookback_days=365)
    if actions_df.empty:
        return {}
    latest = {}
    for _, row in actions_df.iterrows():
        key = f"{row['domain_id']}:{row['theme_name']}"
        if key not in latest:
            latest[key] = _normalize_action_type(row["action_type"])
    return latest


def get_research_projects(domain_id: Optional[str] = None, include_archived: bool = True) -> list[dict]:
    hydrate_action_reviews(domain_id=domain_id, lookback_days=365)
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        params = []
        where = ["1=1"]
        if domain_id:
            where.append("domain_id=?")
            params.append(domain_id)
        if not include_archived:
            where.append("status != 'archived'")
        rows = conn.execute(
            f"""
            SELECT id, created_date, domain_id, theme_name, source,
                   source_pool_conversation, status, bottleneck_count,
                   stock_count, s_grade_count, data_freshness_pct, last_updated,
                   subchain_id, project_chain_id, project_chain_status, chain_focus_node_id
            FROM research_projects
            WHERE {' AND '.join(where)}
            ORDER BY last_updated DESC, id DESC
            """,
            tuple(params),
        ).fetchall()

        projects = []
        for row in rows:
            record = dict(row)
            latest_theme = _fetch_theme_snapshot(
                conn,
                record["domain_id"],
                record["theme_name"],
                date.today().isoformat(),
                forward=False,
            ) or {}
            last_action = conn.execute(
                """
                SELECT action_type, date, theme_return_30d, decision_correct
                FROM theme_pool_actions
                WHERE COALESCE(domain_id, '')=? AND theme_name=?
                ORDER BY timestamp DESC
                LIMIT 1
                """,
                (record["domain_id"], record["theme_name"]),
            ).fetchone()
            action_data = dict(last_action) if last_action else {}
            basket_review = compute_theme_basket_replay(
                record["theme_name"],
                record["domain_id"],
                action_data.get("date") or record.get("created_date") or date.today().isoformat(),
            )
            projects.append(
                {
                    **record,
                    "added_date": record.get("created_date"),
                    "hot_score_latest": latest_theme.get("total_score"),
                    "lifecycle_stage": latest_theme.get("lifecycle_stage"),
                    "last_action_type": action_data.get("action_type"),
                    "last_action_label": ACTION_LABELS.get(action_data.get("action_type"), action_data.get("action_type", "--")),
                    "last_action_date": action_data.get("date"),
                    "theme_return_30d": action_data.get("theme_return_30d"),
                    "decision_correct": action_data.get("decision_correct"),
                    "basket_review": basket_review,
                    "basket_status": basket_review.get("status", "pending"),
                    "basket_days_elapsed": basket_review.get("days_elapsed", 0),
                    "basket_holding_days": basket_review.get("holding_days", 20),
                    "current_basket_return": basket_review.get("current_basket_return"),
                    "current_excess_return": basket_review.get("current_excess_return"),
                    "settled_basket_return": basket_review.get("basket_return"),
                    "settled_excess_return": basket_review.get("excess_return"),
                    "settled_max_drawdown": basket_review.get("max_drawdown"),
                }
            )
        return projects
    finally:
        conn.close()



def refresh_research_project_basket_replays(
    domain_id: Optional[str] = None,
    *,
    include_archived: bool = False,
) -> dict:
    """Explicitly recompute and persist basket replay fields for research projects."""
    projects = get_research_projects(domain_id=domain_id, include_archived=include_archived)
    synced = 0
    errors: list[str] = []
    for project in projects:
        replay = project.get("basket_review") or {}
        if not replay:
            continue
        try:
            sync_basket_replay_to_project(replay)
            synced += 1
        except Exception as exc:
            errors.append(f"{project.get('domain_id')}:{project.get('theme_name')}: {exc}")
    return {
        "domain_id": domain_id,
        "project_count": len(projects),
        "synced": synced,
        "errors": errors,
        "ok": not errors,
    }



def get_theme_pool_snapshot(domain_id: str, as_of_date: date | str, days: int = 7, limit: int = 15) -> list[dict]:
    from core.pipeline import get_pipeline

    anchor = date.fromisoformat(_as_iso(as_of_date))
    themes = get_pipeline().get_theme_pool(domain_id, days=days, as_of_date=anchor)
    return themes[:limit]


def _fetch_stock_score_snapshot(
    conn: sqlite3.Connection,
    theme_name: str,
    domain_id: str,
    anchor_date: str,
    basket_size: int,
) -> list[dict]:
    # Try exact theme_name match first
    rows = conn.execute(
        """
        SELECT date, stock_code, stock_name, total_score, purity_grade
        FROM stock_five_dim_score
        WHERE domain_id=? AND theme_name=? AND date<=?
        ORDER BY date DESC, total_score DESC
        """,
        (domain_id, theme_name, anchor_date),
    ).fetchall()
    # Fallback 1: use domain_id as theme_name (scores often keyed by domain_id)
    if not rows:
        rows = conn.execute(
            """
            SELECT date, stock_code, stock_name, total_score, purity_grade
            FROM stock_five_dim_score
            WHERE domain_id=? AND theme_name=? AND date<=?
            ORDER BY date DESC, total_score DESC
            """,
            (domain_id, domain_id, anchor_date),
        ).fetchall()
    # Fallback 2: any theme in this domain
    if not rows:
        rows = conn.execute(
            """
            SELECT date, stock_code, stock_name, total_score, purity_grade
            FROM stock_five_dim_score
            WHERE domain_id=? AND date<=?
            ORDER BY date DESC, total_score DESC
            LIMIT ?
            """,
            (domain_id, anchor_date, basket_size * 3),
        ).fetchall()
    if not rows:
        return []

    latest_date = rows[0]["date"]
    snapshot = [dict(row) for row in rows if row["date"] == latest_date]
    return snapshot[:basket_size]


def _get_trading_date(conn: sqlite3.Connection, start_date: str, offset: int = 0) -> Optional[str]:
    row = conn.execute(
        "SELECT DISTINCT date FROM stock_daily WHERE date>=? ORDER BY date LIMIT 1 OFFSET ?",
        (start_date, max(offset, 0)),
    ).fetchone()
    return row[0] if row else None


def _fetch_close_map(conn: sqlite3.Connection, stock_codes: list[str], target_date: str) -> dict[str, float]:
    if not stock_codes:
        return {}
    placeholders = ",".join(["?"] * len(stock_codes))
    rows = conn.execute(
        f"SELECT stock_code, close FROM stock_daily WHERE date=? AND stock_code IN ({placeholders})",
        (target_date, *stock_codes),
    ).fetchall()
    return {str(row["stock_code"]): float(row["close"]) for row in rows if row["close"] not in (None, 0)}


def _count_trading_days(conn: sqlite3.Connection, start_date: str, end_date: str) -> int:
    row = conn.execute(
        "SELECT COUNT(DISTINCT date) FROM stock_daily WHERE date>=? AND date<=?",
        (start_date, end_date),
    ).fetchone()
    return int(row[0] or 0) if row else 0


def _latest_trading_date(conn: sqlite3.Connection, start_date: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(date) FROM stock_daily WHERE date>=?",
        (start_date,),
    ).fetchone()
    return row[0] if row and row[0] else None


def _compute_basket_max_drawdown(
    conn: sqlite3.Connection,
    stock_codes: list[str],
    buy_date: str,
    exit_date: str,
) -> Optional[float]:
    if not stock_codes:
        return None
    placeholders = ",".join(["?"] * len(stock_codes))
    df = pd.read_sql_query(
        f"""
        SELECT date, stock_code, close
        FROM stock_daily
        WHERE date>=? AND date<=? AND stock_code IN ({placeholders})
        ORDER BY date, stock_code
        """,
        conn,
        params=(buy_date, exit_date, *stock_codes),
    )
    if df.empty:
        return None

    pivot = df.pivot(index="date", columns="stock_code", values="close").sort_index().ffill()
    pivot = pivot.dropna(how="all")
    if pivot.empty:
        return None

    base = pivot.iloc[0].replace(0, pd.NA)
    normalized = pivot.divide(base)
    basket_curve = normalized.mean(axis=1, skipna=True).dropna()
    if basket_curve.empty:
        return None

    running_max = basket_curve.cummax()
    drawdown = (basket_curve - running_max) / running_max
    return round(float(drawdown.min()), 4)


def _compute_market_benchmark(conn: sqlite3.Connection, buy_date: str, exit_date: str) -> Optional[float]:
    row = conn.execute(
        """
        SELECT AVG((b.close - a.close) / NULLIF(a.close, 0.0))
        FROM stock_daily a
        JOIN stock_daily b ON a.stock_code = b.stock_code
        WHERE a.date=? AND b.date=?
        """,
        (buy_date, exit_date),
    ).fetchone()
    if not row or row[0] is None:
        return None
    return round(float(row[0]), 4)


def _evaluate_basket_window(
    conn: sqlite3.Connection,
    constituents: list[dict],
    buy_date: Optional[str],
    mark_date: Optional[str],
) -> dict:
    if not buy_date or not mark_date or not constituents:
        return {
            "return": None,
            "benchmark_return": None,
            "excess_return": None,
            "max_drawdown": None,
            "constituents": constituents,
            "priced_constituent_count": 0,
        }

    codes = [str(item.get("stock_code", "")) for item in constituents if item.get("stock_code")]
    buy_map = _fetch_close_map(conn, codes, buy_date)
    mark_map = _fetch_close_map(conn, codes, mark_date)

    priced_constituents = []
    for item in constituents:
        code = str(item.get("stock_code", ""))
        if code not in buy_map or code not in mark_map:
            continue
        stock_return = round((mark_map[code] - buy_map[code]) / buy_map[code], 4)
        priced_constituents.append(
            {
                **item,
                "buy_close": round(buy_map[code], 3),
                "exit_close": round(mark_map[code], 3),
                "holding_return": stock_return,
            }
        )

    if not priced_constituents:
        return {
            "return": None,
            "benchmark_return": None,
            "excess_return": None,
            "max_drawdown": None,
            "constituents": constituents,
            "priced_constituent_count": 0,
        }

    basket_return = round(
        sum(item["holding_return"] for item in priced_constituents) / len(priced_constituents),
        4,
    )
    benchmark_return = _compute_market_benchmark(conn, buy_date, mark_date)
    excess_return = round(basket_return - benchmark_return, 4) if benchmark_return is not None else None
    max_drawdown = _compute_basket_max_drawdown(
        conn,
        [str(item["stock_code"]) for item in priced_constituents],
        buy_date,
        mark_date,
    )
    return {
        "return": basket_return,
        "benchmark_return": benchmark_return,
        "excess_return": excess_return,
        "max_drawdown": max_drawdown,
        "constituents": priced_constituents,
        "priced_constituent_count": len(priced_constituents),
    }


def compute_theme_basket_replay(
    theme_name: str,
    domain_id: str,
    anchor_date: date | str,
    holding_days: int = 20,
    basket_size: int = 5,
) -> dict:
    conn = get_conn()
    try:
        ensure_runtime_schema(conn)
        anchor_iso = _as_iso(anchor_date)
        anchor_dt = date.fromisoformat(anchor_iso)
        future_anchor = (anchor_dt + timedelta(days=holding_days)).isoformat()

        theme_snapshot = _fetch_theme_snapshot(conn, domain_id, theme_name, anchor_iso, forward=False) or {}
        future_theme = _fetch_theme_snapshot(conn, domain_id, theme_name, future_anchor, forward=True) or {}
        constituents = _fetch_stock_score_snapshot(conn, theme_name, domain_id, anchor_iso, basket_size)

        buy_date = _get_trading_date(conn, (anchor_dt + timedelta(days=1)).isoformat(), 0)
        # Fallback: if no trading data after anchor, use the latest available trading date
        if not buy_date:
            buy_date = _latest_trading_date(conn, anchor_iso) or _latest_trading_date(conn, "2020-01-01")
        exit_date = _get_trading_date(conn, buy_date, max(holding_days - 1, 0)) if buy_date else None
        latest_mark_date = _latest_trading_date(conn, buy_date) if buy_date else None

        status = "pending" if not buy_date else ("tracking" if not exit_date else "settled")
        current_window = _evaluate_basket_window(conn, constituents, buy_date, latest_mark_date)
        settled_window = _evaluate_basket_window(conn, constituents, buy_date, exit_date)
        days_elapsed = _count_trading_days(conn, buy_date, latest_mark_date) if buy_date and latest_mark_date else 0

        active_return = current_window["return"]
        active_benchmark_return = current_window["benchmark_return"]
        active_excess_return = current_window["excess_return"]
        active_max_drawdown = current_window["max_drawdown"]

        settled_return = settled_window["return"]
        settled_benchmark_return = settled_window["benchmark_return"]
        settled_excess_return = settled_window["excess_return"]
        settled_max_drawdown = settled_window["max_drawdown"]

        return {
            "theme_name": theme_name,
            "domain_id": domain_id,
            "anchor_date": anchor_iso,
            "theme_snapshot_date": theme_snapshot.get("date"),
            "future_theme_date": future_theme.get("date"),
            "holding_days": holding_days,
            "basket_size": basket_size,
            "status": status,
            "buy_date": buy_date,
            "exit_date": exit_date,
            "latest_mark_date": latest_mark_date,
            "days_elapsed": days_elapsed,
            "hot_score_at_anchor": theme_snapshot.get("total_score"),
            "hot_score_future": future_theme.get("total_score"),
            "lifecycle_at_anchor": theme_snapshot.get("lifecycle_stage"),
            "lifecycle_future": future_theme.get("lifecycle_stage"),
            "theme_score_return": _safe_return(theme_snapshot.get("total_score"), future_theme.get("total_score")),
            "basket_return": settled_return,
            "benchmark_return": settled_benchmark_return,
            "excess_return": settled_excess_return,
            "max_drawdown": settled_max_drawdown,
            "current_basket_return": active_return,
            "current_benchmark_return": active_benchmark_return,
            "current_excess_return": active_excess_return,
            "current_max_drawdown": active_max_drawdown,
            "constituents": settled_window["constituents"] if status == "settled" else current_window["constituents"],
            "constituent_count": len(constituents),
            "priced_constituent_count": settled_window["priced_constituent_count"] if status == "settled" else current_window["priced_constituent_count"],
        }
    finally:
        conn.close()


def _build_average_curve(conn: sqlite3.Connection, stock_codes: list[str], start_date: str, end_date: str) -> pd.Series:
    if not stock_codes:
        return pd.Series(dtype=float)
    placeholders = ",".join(["?"] * len(stock_codes))
    df = pd.read_sql_query(
        f"""
        SELECT date, stock_code, close
        FROM stock_daily
        WHERE date>=? AND date<=? AND stock_code IN ({placeholders})
        ORDER BY date, stock_code
        """,
        conn,
        params=(start_date, end_date, *stock_codes),
    )
    if df.empty:
        return pd.Series(dtype=float)

    pivot = df.pivot(index="date", columns="stock_code", values="close").sort_index().ffill()
    pivot = pivot.dropna(how="all")
    if pivot.empty:
        return pd.Series(dtype=float)

    base = pivot.iloc[0].replace(0, pd.NA)
    normalized = pivot.divide(base)
    return normalized.mean(axis=1, skipna=True).dropna()


def _build_benchmark_curve(conn: sqlite3.Connection, start_date: str, end_date: str) -> pd.Series:
    df = pd.read_sql_query(
        """
        SELECT date, stock_code, close
        FROM stock_daily
        WHERE date>=? AND date<=?
        ORDER BY date, stock_code
        """,
        conn,
        params=(start_date, end_date),
    )
    if df.empty:
        return pd.Series(dtype=float)

    pivot = df.pivot(index="date", columns="stock_code", values="close").sort_index().ffill()
    pivot = pivot.dropna(how="all")
    if pivot.empty:
        return pd.Series(dtype=float)

    base = pivot.iloc[0].replace(0, pd.NA)
    normalized = pivot.divide(base)
    return normalized.mean(axis=1, skipna=True).dropna()


def get_theme_basket_timeseries(
    theme_name: str,
    domain_id: str,
    anchor_date: date | str,
    holding_days: int = 20,
    basket_size: int = 5,
) -> list[dict]:
    replay = compute_theme_basket_replay(theme_name, domain_id, anchor_date, holding_days=holding_days, basket_size=basket_size)
    buy_date = replay.get("buy_date")
    mark_date = replay.get("exit_date") or replay.get("latest_mark_date")
    constituents = replay.get("constituents") or []
    codes = [str(item.get("stock_code", "")) for item in constituents if item.get("stock_code")]
    if not buy_date or not mark_date or not codes:
        return []

    conn = get_conn()
    try:
        basket_curve = _build_average_curve(conn, codes, buy_date, mark_date)
        benchmark_curve = _build_benchmark_curve(conn, buy_date, mark_date)
        if basket_curve.empty:
            return []

        frame = pd.DataFrame({"basket_curve": basket_curve})
        if not benchmark_curve.empty:
            frame["benchmark_curve"] = benchmark_curve
        frame = frame.reset_index().rename(columns={"index": "date"})
        if not benchmark_curve.empty:
            frame["excess_curve"] = frame["basket_curve"] - frame["benchmark_curve"]
        return frame.to_dict("records")
    finally:
        conn.close()


def get_bottleneck_score_timeseries(
    domain_id: str,
    *,
    node_ids: Optional[list[str]] = None,
    lookback_days: int = 120,
    top_n: int = 8,
) -> list[dict]:
    """Return persisted bottleneck scores as a time series for workbench charts."""
    domain_id = resolve_domain_id(domain_id)
    start_date = (date.today() - timedelta(days=max(int(lookback_days or 120), 1))).isoformat()
    conn = get_conn()
    try:
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='bottleneck_ranking'"
        ).fetchone()
        if not table_exists:
            return []

        params: list[object] = [domain_id, start_date]
        node_clause = ""
        normalized_node_ids = [str(item) for item in (node_ids or []) if str(item or "").strip()]
        if normalized_node_ids:
            placeholders = ",".join("?" for _ in normalized_node_ids)
            node_clause = f" AND node_id IN ({placeholders})"
            params.extend(normalized_node_ids)

        query = f"""
            SELECT date, domain_id, theme_name, node_id, node_name, total_score, rank_position
            FROM bottleneck_ranking
            WHERE domain_id=? AND date>=?{node_clause}
            ORDER BY date ASC, rank_position ASC, total_score DESC
        """
        rows = [dict(row) for row in conn.execute(query, params).fetchall()]
        if not rows:
            return []

        latest_date = max(str(row.get("date")) for row in rows if row.get("date"))
        latest_rows = [row for row in rows if str(row.get("date")) == latest_date]
        ranked_ids = [str(row.get("node_id")) for row in sorted(
            latest_rows,
            key=lambda item: (
                int(item.get("rank_position") or 9999),
                -float(item.get("total_score") or 0.0),
            ),
        )[: max(int(top_n or 8), 1)]]
        keep = set(normalized_node_ids or ranked_ids)
        if not normalized_node_ids:
            rows = [row for row in rows if str(row.get("node_id")) in keep]
        return rows
    finally:
        conn.close()


def get_research_project(theme_name: str, domain_id: Optional[str] = None, include_archived: bool = True) -> Optional[dict]:
    projects = get_research_projects(domain_id=domain_id, include_archived=include_archived)
    for project in projects:
        if project.get("theme_name") == theme_name:
            return project
    return None


def record_backtest_run(
    result: dict,
    domain_id: str,
    user_profile: str,
    score_threshold: float,
    holding_days: int,
    *,
    extra_params: Optional[dict] = None,
) -> Optional[str]:
    strategy = result.get("strategy") or {}
    if not strategy:
        return None

    conn = get_conn()
    try:
        run_id = str(uuid.uuid4())
        params_json = json.dumps(extra_params or {}, ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO backtest_run
                (run_id, run_timestamp, domain_id, user_profile,
                 start_date, end_date, rebalance_freq, holding_period_days,
                 score_threshold, annual_return, benchmark_return,
                 excess_return, sharpe_ratio, max_drawdown,
                 monthly_win_rate, params_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                run_id,
                datetime.now().replace(microsecond=0).isoformat(),
                domain_id,
                user_profile,
                result.get("start_date"),
                result.get("end_date"),
                "20d",
                holding_days,
                score_threshold,
                strategy.get("annual_return"),
                result.get("benchmark"),
                result.get("excess_return"),
                strategy.get("sharpe"),
                strategy.get("max_drawdown"),
                strategy.get("monthly_win_rate"),
                params_json,
            ),
        )
        conn.commit()
        return run_id
    finally:
        conn.close()

