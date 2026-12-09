"""Runtime status helpers for operations views."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List


RUNTIME_TABLES = [
    ("market_snapshot", False),
    ("theme_hot_score", True),
    ("bottleneck_ranking", True),
    ("stock_five_dim_score", True),
    ("stock_daily", False),
    ("stock_basic", False),
    ("financial_data", False),
    ("news_flash", False),
    ("block_trade", False),
    ("international_signal", False),
    ("user_watchlist", True),
    ("task_queue", False),
]

TABLE_STALE_DAYS = {
    "financial_data": 220,
    "news_flash": 2,
    "international_signal": 2,
}

EMPTY_OK_TABLES = {"task_queue"}

DOMAIN_TABLES = [
    "theme_hot_score",
    "bottleneck_ranking",
    "stock_five_dim_score",
    "user_watchlist",
]

DATE_COLUMN_CANDIDATES = (
    "date",
    "publish_date",
    "report_date",
    "run_date",
    "created_date",
    "added_date",
    "updated_at",
    "created_at",
    "timestamp",
)

CORE_DOMAIN_DATE_TABLES = (
    "theme_hot_score",
    "stock_five_dim_score",
    "bottleneck_ranking",
)



def get_worker_health(*, timeout_sec: float = 0.4) -> dict[str, Any]:
    """Return the local worker API health used by background task execution."""

    port = int(os.getenv("SERENDIPITY_WORKER_PORT", "8000") or 8000)
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw[:200]}
        status = "ok" if isinstance(payload, dict) and payload.get("status") == "ok" else "warning"
        return {"status": status, "url": url, "detail": payload, "error": ""}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"status": "offline", "url": url, "detail": {}, "error": str(exc)}

def _normalize_date_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text[:10] if len(text) >= 10 else text


def _parse_date_text(value: Any) -> date | None:
    text = _normalize_date_text(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        try:
            return datetime.fromisoformat(str(value)).date()
        except ValueError:
            return None


def _days_since(value: Any) -> int | None:
    parsed = _parse_date_text(value)
    if parsed is None:
        return None
    return (date.today() - parsed).days


def _date_status(value: Any, *, stale_days: int = 7) -> str:
    days = _days_since(value)
    if days is None:
        return "missing"
    if days < 0:
        return "future"
    if days > stale_days:
        return "stale"
    return "ok"


def _pick_date_column(columns: list[str]) -> str:
    for candidate in DATE_COLUMN_CANDIDATES:
        if candidate in columns:
            return candidate
    return ""


def _latest_value(conn: Any, table: str, *, domain_id: str | None = None) -> tuple[str, str]:
    if not _table_exists(conn, table):
        return "", ""
    columns = _column_names(conn, table)
    date_column = _pick_date_column(columns)
    if not date_column:
        return "", ""
    params: list[Any] = []
    sql = f"SELECT MAX({date_column}) FROM {table}"
    if domain_id and "domain_id" in columns:
        sql += " WHERE domain_id=?"
        params.append(domain_id)
    row = conn.execute(sql, params).fetchone()
    return _normalize_date_text(row[0] if row else ""), date_column


def _max_date_text(values: list[Any]) -> str:
    parsed_values = [_parse_date_text(value) for value in values]
    valid = [value for value in parsed_values if value is not None]
    return max(valid).isoformat() if valid else ""


def _table_exists(conn: Any, table: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def _column_names(conn: Any, table: str) -> List[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _domain_chain_stock_records(chains: list[str]) -> list[dict[str, Any]]:
    try:
        from core.chain.chain_loader import get_chain_loader
    except Exception:
        return []
    loader = get_chain_loader()
    records: dict[str, dict[str, Any]] = {}
    for chain_ref in chains or []:
        chain_id = str(chain_ref).replace("chains/", "").replace(".json", "")
        try:
            nodes = loader.get_flat_node_list(chain_id)
        except Exception:
            continue
        for node in nodes:
            node_id = str(node.get("id") or node.get("node_id") or node.get("name") or "")
            node_name = str(node.get("name") or node_id)
            try:
                node_records = loader.get_a_share_records_for_node(chain_id, node_id)
            except Exception:
                node_records = []
            for record in node_records:
                code = str(record.get("stock_code") or "").strip()
                if not code:
                    continue
                records.setdefault(code, {
                    "stock_code": code,
                    "stock_name": str(record.get("stock_name") or code),
                    "chain_id": chain_id,
                    "node_id": node_id,
                    "node_name": node_name,
                })
    return list(records.values())


def _domain_data_gap_rows(conn: Any, domain_id: str, chains: list[str], *, limit: int = 200) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    records = _domain_chain_stock_records(chains)
    if not records:
        return rows
    has_daily = _table_exists(conn, "stock_daily")
    has_financial = _table_exists(conn, "financial_data")
    has_score = _table_exists(conn, "stock_five_dim_score")
    score_columns = set(_column_names(conn, "stock_five_dim_score")) if has_score else set()
    has_market_status = "market_data_status" in score_columns

    for record in records:
        if len(rows) >= limit:
            break
        code = record["stock_code"]
        base = {
            "domain_id": domain_id,
            "stock_code": code,
            "stock_name": record.get("stock_name") or code,
            "chain_id": record.get("chain_id", ""),
            "node_id": record.get("node_id", ""),
            "node_name": record.get("node_name", ""),
        }
        daily_date = None
        if has_daily:
            daily = conn.execute("SELECT MAX(date) FROM stock_daily WHERE stock_code=?", (code,)).fetchone()
            daily_date = _normalize_date_text(daily[0] if daily else "")
        if not daily_date:
            rows.append({**base, "gap_type": "missing_stock_daily", "latest_date": "", "detail": "No stock_daily rows"})

        financial_date = None
        if has_financial:
            fin = conn.execute("SELECT MAX(publish_date) FROM financial_data WHERE stock_code=?", (code,)).fetchone()
            financial_date = _normalize_date_text(fin[0] if fin else "")
        if not financial_date:
            rows.append({**base, "gap_type": "missing_financial_data", "latest_date": "", "detail": "No financial_data rows"})

        if has_score:
            if has_market_status:
                score = conn.execute(
                    "SELECT date, market_data_status, market_data_date FROM stock_five_dim_score WHERE domain_id=? AND stock_code=? ORDER BY date DESC LIMIT 1",
                    (domain_id, code),
                ).fetchone()
            else:
                score = conn.execute(
                    "SELECT date FROM stock_five_dim_score WHERE domain_id=? AND stock_code=? ORDER BY date DESC LIMIT 1",
                    (domain_id, code),
                ).fetchone()
            if not score:
                rows.append({**base, "gap_type": "missing_stock_score", "latest_date": "", "detail": "No stock_five_dim_score rows"})
            elif has_market_status and str(score["market_data_status"] or "unknown") != "complete":
                rows.append({
                    **base,
                    "gap_type": "score_market_not_complete",
                    "latest_date": _normalize_date_text(score["date"]),
                    "detail": f"market_status={score['market_data_status'] or 'unknown'}, market_date={score['market_data_date'] or '-'}",
                })
    return rows[:limit]


def _international_signal_degradation(conn: Any, latest_date: str) -> str:
    if not latest_date or not _table_exists(conn, "international_signal"):
        return ""
    columns = set(_column_names(conn, "international_signal"))
    if "date" not in columns or "signal_type" not in columns:
        return ""
    rows = conn.execute(
        "SELECT signal_type FROM international_signal WHERE date=?",
        (latest_date,),
    ).fetchall()
    signal_types = {str(row[0] or "").strip() for row in rows if str(row[0] or "").strip()}
    if signal_types and signal_types <= {"source_health"}:
        return "latest_international_signal_is_source_health_only"
    return ""


def _stock_score_data_date_summary(conn: Any, domain_id: str) -> dict[str, Any]:
    if not _table_exists(conn, "stock_five_dim_score"):
        return {"score_market_min_date": "", "score_market_max_date": "", "score_financial_max_date": ""}
    columns = set(_column_names(conn, "stock_five_dim_score"))
    if "market_data_date" not in columns:
        return {"score_market_min_date": "", "score_market_max_date": "", "score_financial_max_date": ""}
    financial_expr = "MAX(financial_data_date)" if "financial_data_date" in columns else "''"
    row = conn.execute(
        f"""SELECT MIN(market_data_date), MAX(market_data_date), {financial_expr}
           FROM stock_five_dim_score
           WHERE domain_id=? AND date=(SELECT MAX(date) FROM stock_five_dim_score WHERE domain_id=?)""",
        (domain_id, domain_id),
    ).fetchone()
    return {
        "score_market_min_date": _normalize_date_text(row[0] if row else ""),
        "score_market_max_date": _normalize_date_text(row[1] if row else ""),
        "score_financial_max_date": _normalize_date_text(row[2] if row else ""),
    }


def _stock_score_quality_counts(conn: Any, domain_id: str) -> dict[str, Any]:
    if not _table_exists(conn, "stock_five_dim_score"):
        return {"score_market_complete_rows": 0, "score_market_stale_rows": 0, "score_market_missing_rows": 0, "score_market_unknown_rows": 0, "score_market_complete_pct": 0.0}
    columns = set(_column_names(conn, "stock_five_dim_score"))
    if "market_data_status" not in columns:
        return {"score_market_complete_rows": 0, "score_market_stale_rows": 0, "score_market_missing_rows": 0, "score_market_unknown_rows": 0, "score_market_complete_pct": 0.0}
    rows = conn.execute(
        "SELECT COALESCE(market_data_status, 'unknown') AS status, COUNT(*) AS count FROM stock_five_dim_score WHERE domain_id=? GROUP BY COALESCE(market_data_status, 'unknown')",
        (domain_id,),
    ).fetchall()
    counts = {str(row["status"]): int(row["count"] or 0) for row in rows}
    total = sum(counts.values())
    complete = counts.get("complete", 0)
    return {
        "score_market_complete_rows": complete,
        "score_market_stale_rows": counts.get("stale", 0),
        "score_market_missing_rows": counts.get("missing", 0),
        "score_market_unknown_rows": counts.get("unknown", 0),
        "score_market_complete_pct": round(complete / total * 100, 1) if total else 0.0,
    }


def _theme_sector_quality_row(conn: Any, domain_id: str) -> dict[str, Any]:
    base = {
        "domain_id": domain_id,
        "theme_hot_latest_date": "",
        "sector_latest_date": _latest_value(conn, "sector_daily")[0],
        "theme_count": 0,
        "matched_sector_count": 0,
        "direct_match_count": 0,
        "alias_match_count": 0,
        "universe_match_count": 0,
        "unconfigured_theme_count": 0,
        "missing_sector_count": 0,
        "sector_coverage_pct": 0.0,
        "sector_universe_coverage_pct": 0.0,
        "credibility": "\u7f3a\u5931",
        "source_quality": "",
        "reason": "no_theme_hot_score",
        "missing_examples": "",
        "matched_examples": "",
        "universe_examples": "",
        "unconfigured_examples": "",
        "unconfigured_themes": [],
    }
    if not _table_exists(conn, "theme_hot_score"):
        base["reason"] = "missing_theme_hot_score_table"
        return base
    latest = conn.execute(
        "SELECT MAX(date) FROM theme_hot_score WHERE domain_id=?",
        (domain_id,),
    ).fetchone()
    latest_date = _normalize_date_text(latest[0] if latest else "")
    if not latest_date:
        return base
    base["theme_hot_latest_date"] = latest_date
    theme_rows = conn.execute(
        "SELECT DISTINCT theme_name FROM theme_hot_score WHERE domain_id=? AND date=? ORDER BY total_score DESC, theme_name ASC",
        (domain_id, latest_date),
    ).fetchall()
    themes = [str(row[0] or "").strip() for row in theme_rows if str(row[0] or "").strip()]
    base["theme_count"] = len(themes)
    if "source_quality" in _column_names(conn, "theme_hot_score"):
        source_rows = conn.execute(
            """SELECT COALESCE(NULLIF(source_quality, ''), 'unknown') AS source_quality, COUNT(*) AS cnt
               FROM theme_hot_score
               WHERE domain_id=? AND date=?
               GROUP BY COALESCE(NULLIF(source_quality, ''), 'unknown')
               ORDER BY cnt DESC, source_quality ASC""",
            (domain_id, latest_date),
        ).fetchall()
        base["source_quality"] = ", ".join(f"{row[0]}:{row[1]}" for row in source_rows[:4])
    if not themes:
        return base
    if not _table_exists(conn, "sector_daily"):
        base["reason"] = "missing_sector_daily_table"
        base["missing_sector_count"] = len(themes)
        base["missing_examples"] = ", ".join(themes[:5])
        return base
    sector_date = _normalize_date_text(base.get("sector_latest_date", ""))
    sector_rows = conn.execute(
        "SELECT DISTINCT sector_name FROM sector_daily WHERE date=?",
        (sector_date,),
    ).fetchall()
    sector_names = {str(row[0] or "").strip() for row in sector_rows if str(row[0] or "").strip()}
    try:
        from core.theme.sector_aliases import load_theme_sector_alias_map

        alias_map = load_theme_sector_alias_map().get(domain_id, {})
    except Exception:
        alias_map = {}

    try:
        from core.theme.sector_universe import list_sector_universe_names

        universe_names = list_sector_universe_names(conn)
    except Exception:
        universe_names = set()

    direct_matches: list[str] = []
    alias_matches: list[tuple[str, str]] = []
    universe_matches: list[tuple[str, str]] = []
    missing: list[str] = []
    for theme in themes:
        aliases = [str(alias).strip() for alias in alias_map.get(theme, []) if str(alias).strip()]
        if theme in sector_names:
            direct_matches.append(theme)
            continue
        matched_alias = next((alias for alias in aliases if alias in sector_names), "")
        if matched_alias:
            alias_matches.append((theme, matched_alias))
            continue
        if theme in universe_names:
            universe_matches.append((theme, theme))
            missing.append(theme)
            continue
        universe_alias = next((alias for alias in aliases if alias in universe_names), "")
        if universe_alias:
            universe_matches.append((theme, universe_alias))
        missing.append(theme)
    matched_count = len(direct_matches) + len(alias_matches)
    universe_covered_count = matched_count + len(universe_matches)
    coverage = round(matched_count / len(themes) * 100, 1) if themes else 0.0
    universe_coverage = round(universe_covered_count / len(themes) * 100, 1) if themes else 0.0
    unconfigured = [theme for theme in missing if not any(pair[0] == theme for pair in universe_matches)]
    freshness = _date_status(latest_date, stale_days=7)
    if freshness == "stale":
        credibility = "\u6570\u636e\u504f\u65e7"
        reason = "stale_theme_hot_score"
    elif coverage >= 80.0:
        credibility = "\u53ef\u4fe1"
        reason = "sector_daily_matched"
    elif coverage > 0:
        credibility = "\u90e8\u5206\u53ef\u4fe1"
        reason = "partial_sector_daily_match"
    else:
        credibility = "\u7f3a\u5c11\u677f\u5757\u652f\u6491"
        reason = "no_matching_sector_daily"
    base.update({
        "matched_sector_count": matched_count,
        "direct_match_count": len(direct_matches),
        "alias_match_count": len(alias_matches),
        "universe_match_count": len(universe_matches),
        "unconfigured_theme_count": len(unconfigured),
        "missing_sector_count": len(missing),
        "sector_coverage_pct": coverage,
        "sector_universe_coverage_pct": universe_coverage,
        "credibility": credibility,
        "reason": reason,
        "missing_examples": ", ".join(missing[:5]),
        "matched_examples": ", ".join((direct_matches[:3] + [f"{theme}->{alias}" for theme, alias in alias_matches[:3]])[:5]),
        "universe_examples": ", ".join([f"{theme}->{sector}" for theme, sector in universe_matches[:5]]),
        "unconfigured_examples": ", ".join(unconfigured[:5]),
        "unconfigured_themes": unconfigured,
    })
    return base


def _theme_sector_quality_rows(conn: Any, domain_ids: list[str]) -> list[dict[str, Any]]:
    return [_theme_sector_quality_row(conn, domain_id) for domain_id in domain_ids]


def list_governance_refresh_runs(domain_id: str | None = None, limit: int = 20) -> List[Dict[str, Any]]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        if not _table_exists(conn, "governance_refresh_run"):
            return []
        params: list[Any] = []
        sql = (
            "SELECT run_date, domain_id, status, runtime_theme_count, theme_inserts, theme_updates, "
            "official_theme_count, candidate_theme_count, chain_candidate_inserts, stock_candidate_inserts, "
            "pending_chain_nodes, pending_stock_candidates, pending_followups, report_status, error_text, updated_at "
            "FROM governance_refresh_run"
        )
        if domain_id:
            sql += " WHERE domain_id=?"
            params.append(domain_id)
        sql += " ORDER BY run_date DESC, domain_id ASC LIMIT ?"
        params.append(limit)
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def list_stock_quality_gate_runs(limit: int = 20) -> List[Dict[str, Any]]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        if not _table_exists(conn, "stock_quality_gate_run"):
            return []
        rows = conn.execute(
            """SELECT run_date, status, domain_count, repaired_count, skipped_count,
                      error_count, summary_json, error_text, updated_at
               FROM stock_quality_gate_run
               ORDER BY updated_at DESC, id DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_runtime_status() -> Dict[str, Any]:
    from db.connection import get_conn
    from core.domain.domain_loader import get_domain_loader
    from core.domain.domain_validator import get_domain_financial_coverage, get_domain_stock_score_coverage
    from core.scheduler.jobs import list_all_jobs

    conn = get_conn()
    try:
        table_rows = []
        stale_count = 0
        dated_tables = 0
        stale_cutoff = (date.today() - timedelta(days=7)).isoformat()

        for table, domain_scoped in RUNTIME_TABLES:
            if not _table_exists(conn, table):
                table_rows.append({
                    "table": table,
                    "status": "missing",
                    "rows": 0,
                    "last_date": "",
                    "domain_scoped": domain_scoped,
                })
                stale_count += 1
                continue

            columns = _column_names(conn, table)
            rows = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            last_date, date_column = _latest_value(conn, table)
            status = "ok"
            if rows == 0 and table in EMPTY_OK_TABLES:
                status = "ok"
            elif date_column:
                dated_tables += 1
                status = _date_status(last_date, stale_days=TABLE_STALE_DAYS.get(table, 7))
                if status in {"missing", "stale"}:
                    stale_count += 1
            elif rows == 0:
                status = "empty"

            quality_reason = ""
            if table == "international_signal" and status == "ok":
                quality_reason = _international_signal_degradation(conn, last_date)
                if quality_reason:
                    status = "degraded"

            table_rows.append({
                "table": table,
                "status": status,
                "rows": rows,
                "last_date": last_date,
                "date_column": date_column,
                "domain_scoped": domain_scoped,
                "quality_reason": quality_reason,
            })

        loader = get_domain_loader()
        domain_configs = loader.load_all()
        domain_rows = []
        for domain_id, cfg in domain_configs.items():
            counts = {}
            nonzero_tables = 0
            for table in DOMAIN_TABLES:
                if not _table_exists(conn, table):
                    counts[table] = 0
                    continue
                count = conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE domain_id=?",
                    (domain_id,),
                ).fetchone()[0]
                counts[table] = count
                if count > 0:
                    nonzero_tables += 1

            chain_refs = list(getattr(cfg, "chains", []) or [])
            financial_coverage = get_domain_financial_coverage(domain_id, chain_refs, conn=conn)
            stock_score_coverage = get_domain_stock_score_coverage(domain_id, chain_refs, conn=conn)
            score_quality_counts = _stock_score_quality_counts(conn, domain_id)
            score_data_dates = _stock_score_data_date_summary(conn, domain_id)
            data_gap_rows = _domain_data_gap_rows(conn, domain_id, chain_refs)
            domain_latest_dates = {
                table: _latest_value(conn, table, domain_id=domain_id)[0]
                for table in CORE_DOMAIN_DATE_TABLES
            }
            domain_latest_date = _max_date_text(list(domain_latest_dates.values()))
            freshness_status = _date_status(domain_latest_date, stale_days=7)
            chain_ticker_count = int(financial_coverage["chain_ticker_count"] or 0)
            financial_pct = float(financial_coverage["financial_coverage_pct"] or 0)
            stock_score_pct = float(stock_score_coverage["stock_score_coverage_pct"] or 0)
            has_runtime_rows = any(counts.get(table, 0) > 0 for table in CORE_DOMAIN_DATE_TABLES)
            if not has_runtime_rows:
                quality_status = "pending"
            elif freshness_status in {"missing", "stale"}:
                quality_status = "stale"
            elif chain_ticker_count and (financial_pct < 80.0 or stock_score_pct < 80.0):
                quality_status = "coverage_gap"
            elif (
                score_quality_counts.get("score_market_complete_rows", 0)
                + score_quality_counts.get("score_market_stale_rows", 0)
                + score_quality_counts.get("score_market_missing_rows", 0)
            ) and score_quality_counts.get("score_market_complete_pct", 0.0) < 50.0:
                quality_status = "coverage_gap"
            else:
                quality_status = "ok"

            governance_counts = {
                "official_themes": 0,
                "candidate_themes": 0,
                "pending_chain_nodes": 0,
                "pending_stock_candidates": 0,
                "pending_followups": 0,
                "latest_report_status": "",
            }
            if _table_exists(conn, "theme_registry"):
                governance_counts["official_themes"] = conn.execute(
                    "SELECT COUNT(*) FROM theme_registry WHERE domain_id=? AND status='official'",
                    (domain_id,),
                ).fetchone()[0]
                governance_counts["candidate_themes"] = conn.execute(
                    "SELECT COUNT(*) FROM theme_registry WHERE domain_id=? AND status='candidate'",
                    (domain_id,),
                ).fetchone()[0]
            if _table_exists(conn, "chain_candidate_node"):
                governance_counts["pending_chain_nodes"] = conn.execute(
                    "SELECT COUNT(*) FROM chain_candidate_node WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
            if _table_exists(conn, "stock_candidate_pool"):
                governance_counts["pending_stock_candidates"] = conn.execute(
                    "SELECT COUNT(*) FROM stock_candidate_pool WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
            if _table_exists(conn, "governance_followup_task"):
                governance_counts["pending_followups"] = conn.execute(
                    "SELECT COUNT(*) FROM governance_followup_task WHERE domain_id=? AND status='pending'",
                    (domain_id,),
                ).fetchone()[0]
            if _table_exists(conn, "domain_change_report"):
                row = conn.execute(
                    "SELECT status FROM domain_change_report WHERE domain_id=? ORDER BY report_date DESC, created_at DESC LIMIT 1",
                    (domain_id,),
                ).fetchone()
                governance_counts["latest_report_status"] = row[0] if row else ""

            domain_rows.append({
                "domain_id": domain_id,
                "domain_name": cfg.name,
                "theme_hot_rows": counts["theme_hot_score"],
                "bottleneck_rows": counts["bottleneck_ranking"],
                "stock_score_rows": counts["stock_five_dim_score"],
                "watchlist_rows": counts["user_watchlist"],
                "chain_ticker_count": financial_coverage["chain_ticker_count"],
                "financial_covered_ticker_count": financial_coverage["financial_covered_ticker_count"],
                "financial_missing_ticker_count": financial_coverage["financial_missing_ticker_count"],
                "financial_coverage_pct": financial_coverage["financial_coverage_pct"],
                "stock_score_covered_ticker_count": stock_score_coverage["stock_score_covered_ticker_count"],
                "stock_score_missing_ticker_count": stock_score_coverage["stock_score_missing_ticker_count"],
                "stock_score_coverage_pct": stock_score_coverage["stock_score_coverage_pct"],
                "score_market_complete_rows": score_quality_counts["score_market_complete_rows"],
                "score_market_stale_rows": score_quality_counts["score_market_stale_rows"],
                "score_market_missing_rows": score_quality_counts["score_market_missing_rows"],
                "score_market_unknown_rows": score_quality_counts["score_market_unknown_rows"],
                "score_market_complete_pct": score_quality_counts["score_market_complete_pct"],
                "score_market_min_date": score_data_dates["score_market_min_date"],
                "score_market_max_date": score_data_dates["score_market_max_date"],
                "score_financial_max_date": score_data_dates["score_financial_max_date"],
                "theme_hot_latest_date": domain_latest_dates["theme_hot_score"],
                "stock_score_latest_date": domain_latest_dates["stock_five_dim_score"],
                "bottleneck_latest_date": domain_latest_dates["bottleneck_ranking"],
                "domain_latest_date": domain_latest_date,
                "freshness_status": freshness_status,
                "quality_status": quality_status,
                "official_themes": governance_counts["official_themes"],
                "candidate_themes": governance_counts["candidate_themes"],
                "pending_chain_nodes": governance_counts["pending_chain_nodes"],
                "pending_stock_candidates": governance_counts["pending_stock_candidates"],
                "pending_followups": governance_counts["pending_followups"],
                "latest_report_status": governance_counts["latest_report_status"],
                "data_gap_count": len(data_gap_rows),
                "coverage_pct": round(nonzero_tables / len(DOMAIN_TABLES) * 100, 1),
            })

        task_rows = []
        task_counts = {}
        if _table_exists(conn, "task_queue"):
            for status, count in conn.execute(
                "SELECT status, COUNT(*) FROM task_queue GROUP BY status"
            ).fetchall():
                task_counts[status] = count
            for row in conn.execute(
                """SELECT task_id, task_type, status, priority, progress_pct,
                          created_at, started_at, completed_at, error_message
                   FROM task_queue
                   ORDER BY COALESCE(created_at, started_at, completed_at) DESC
                   LIMIT 20"""
            ).fetchall():
                task_rows.append(dict(row))

        governance_run_rows = []
        governance_run_summary = {"success": 0, "failed": 0}
        if _table_exists(conn, "governance_refresh_run"):
            for status, count in conn.execute(
                "SELECT status, COUNT(*) FROM governance_refresh_run WHERE run_date=(SELECT MAX(run_date) FROM governance_refresh_run) GROUP BY status"
            ).fetchall():
                governance_run_summary[status] = count
            for row in conn.execute(
                """SELECT run_date, domain_id, status, runtime_theme_count, theme_inserts, theme_updates,
                          official_theme_count, candidate_theme_count, chain_candidate_inserts, stock_candidate_inserts,
                          pending_chain_nodes, pending_stock_candidates, pending_followups, report_status, error_text, updated_at
                   FROM governance_refresh_run
                   ORDER BY run_date DESC, domain_id ASC
                   LIMIT 20"""
            ).fetchall():
                governance_run_rows.append(dict(row))

        stock_quality_gate_runs = []
        if _table_exists(conn, "stock_quality_gate_run"):
            stock_quality_gate_runs = [dict(row) for row in conn.execute(
                """SELECT run_date, status, domain_count, repaired_count, skipped_count,
                          error_count, summary_json, error_text, updated_at
                   FROM stock_quality_gate_run
                   ORDER BY updated_at DESC, id DESC
                   LIMIT 10"""
            ).fetchall()]

        try:
            from core.theme.sector_universe import sector_universe_summary

            universe_summary = sector_universe_summary(conn)
        except Exception:
            universe_summary = {"sector_universe_count": 0, "sector_universe_latest_date": "", "sector_universe_sources": ""}

        theme_sector_quality_rows = _theme_sector_quality_rows(conn, list(domain_configs.keys()))
        theme_sector_quality_by_domain = {row["domain_id"]: row for row in theme_sector_quality_rows}
        for row in domain_rows:
            sector_quality = theme_sector_quality_by_domain.get(row["domain_id"], {})
            row["theme_sector_credibility"] = sector_quality.get("credibility", "-")
            row["theme_sector_coverage_pct"] = sector_quality.get("sector_coverage_pct", 0.0)
            row["theme_sector_universe_coverage_pct"] = sector_quality.get("sector_universe_coverage_pct", 0.0)
            row["theme_sector_unconfigured_count"] = sector_quality.get("unconfigured_theme_count", 0)

        table_issue_rows = [row for row in table_rows if row.get("status") not in {"ok", "future"}]
        domain_issue_rows = [row for row in domain_rows if row.get("quality_status") != "ok"]
        latest_runtime_date = _max_date_text([row.get("last_date") for row in table_rows])
        latest_domain_date = _max_date_text([row.get("domain_latest_date") for row in domain_rows])
        data_gap_rows = []
        for domain_id, cfg in domain_configs.items():
            data_gap_rows.extend(_domain_data_gap_rows(conn, domain_id, list(getattr(cfg, "chains", []) or []), limit=80))

        quality_summary = {
            "latest_runtime_date": latest_runtime_date,
            "latest_domain_date": latest_domain_date,
            "ok_domain_count": sum(1 for row in domain_rows if row.get("quality_status") == "ok"),
            "issue_domain_count": len(domain_issue_rows),
            "table_issue_count": len(table_issue_rows),
            "avg_financial_coverage_pct": round(sum(float(row.get("financial_coverage_pct", 0) or 0) for row in domain_rows) / len(domain_rows), 1) if domain_rows else 0.0,
            "avg_stock_score_coverage_pct": round(sum(float(row.get("stock_score_coverage_pct", 0) or 0) for row in domain_rows) / len(domain_rows), 1) if domain_rows else 0.0,
            "avg_score_market_complete_pct": round(sum(float(row.get("score_market_complete_pct", 0) or 0) for row in domain_rows) / len(domain_rows), 1) if domain_rows else 0.0,
            "avg_theme_sector_coverage_pct": round(sum(float(row.get("theme_sector_coverage_pct", 0) or 0) for row in domain_rows) / len(domain_rows), 1) if domain_rows else 0.0,
            "avg_theme_sector_universe_coverage_pct": round(sum(float(row.get("theme_sector_universe_coverage_pct", 0) or 0) for row in domain_rows) / len(domain_rows), 1) if domain_rows else 0.0,
            **universe_summary,
        }

        worker_health = get_worker_health()

        return {
            "tables": table_rows,
            "domains": domain_rows,
            "tasks": task_rows,
            "task_counts": task_counts,
            "worker_health": worker_health,
            "governance_runs": governance_run_rows,
            "governance_run_summary": governance_run_summary,
            "stock_quality_gate_runs": stock_quality_gate_runs,
            "jobs": list_all_jobs(),
            "quality_panel": {
                "summary": quality_summary,
                "domain_rows": domain_rows,
                "table_rows": table_rows,
                "domain_issues": domain_issue_rows,
                "table_issues": table_issue_rows,
                "data_gap_rows": data_gap_rows,
                "theme_sector_quality_rows": theme_sector_quality_rows,
            },
            "summary": {
                "table_count": len(table_rows),
                "dated_table_count": dated_tables,
                "stale_table_count": stale_count,
                "domain_count": len(domain_rows),
                "ok_domain_count": quality_summary["ok_domain_count"],
                "issue_domain_count": quality_summary["issue_domain_count"],
            },
        }
    finally:
        conn.close()
