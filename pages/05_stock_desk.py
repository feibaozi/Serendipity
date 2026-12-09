from __future__ import annotations

"""Stock research desk with explicit data-quality signals."""

import hashlib
from datetime import date
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.navigation import render_app_sidebar
from components.copy_helpers import empty_state, source_label, temporary_unavailable
from core.domain.candidate_registry import list_stock_candidates
from core.domain.domain_loader import get_domain_loader, load_domain
from core.domain.followup_tasks import list_followup_tasks, set_followup_task_status
from core.pipeline import get_pipeline
from core.stock.five_dim_scorer import score_stock
from core.stock.stock_resolver import is_a_share_code, resolve_a_share_name, resolve_a_share_ticker
from db.connection import get_conn
from utils.domain_health import render_domain_health_banner
from utils.governance_feedback import FeedbackSurface, feedback_key, render_feedback, result_details, set_feedback

st.set_page_config(page_title="\u4e2a\u80a1\u7814\u7a76\u53f0", page_icon="S", layout="wide")
render_app_sidebar()

FEEDBACK_KEY = feedback_key(FeedbackSurface.STOCK_DESK)


def fnum(value: Any, default: float = 0.0) -> float:
    try:
        return default if value in (None, "") else float(value)
    except (TypeError, ValueError):
        return default


def is_scoreable_a_share(code: str) -> bool:
    return is_a_share_code(str(code or "").strip())


def parse_stock(item: Any) -> dict[str, str]:
    if isinstance(item, dict):
        name = str(item.get("stock_name") or item.get("name") or "").strip()
        code = str(item.get("stock_code") or item.get("code") or "").strip()
    else:
        name, code = str(item or "").strip(), ""
    resolved = code if is_scoreable_a_share(code) else resolve_a_share_ticker(name)
    return {"stock_name": name, "stock_code": resolved if is_scoreable_a_share(resolved) else "", "raw_code": code}


def normalize_watch(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    parsed = parse_stock(item)
    item["stock_code"] = parsed["stock_code"]
    item["raw_stock_code"] = str(row.get("stock_code") or "")
    item["is_a_share"] = bool(parsed["stock_code"])
    return item


def load_watchlist(domain_id: str) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT stock_code, stock_name, domain_id, theme_name, chain_node_id, added_date, status
            FROM user_watchlist
            WHERE status='watching' AND domain_id=?
            ORDER BY chain_node_id, stock_name
            """,
            (domain_id,),
        ).fetchall()
    finally:
        conn.close()
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        item = normalize_watch(dict(row))
        key = (str(item.get("stock_code") or item.get("stock_name") or ""), str(item.get("chain_node_id") or ""), str(item.get("status") or ""))
        if key not in best or str(item.get("added_date") or "") > str(best[key].get("added_date") or ""):
            best[key] = item
    return list(best.values())


def governance(domain_id: str) -> dict[str, Any]:
    try:
        candidates = list_stock_candidates(domain_id, statuses=["pending", "applied", "rejected"])
    except Exception:
        candidates = []
    try:
        followups = [
            row for row in list_followup_tasks(domain_id, statuses=["pending", "completed", "waived"], limit=500)
            if str(row.get("entity_type") or "") == "stock" and str(row.get("task_type") or "") == "stock_score_backfill"
        ]
    except Exception:
        followups = []
    by_code = {str(row.get("stock_code") or ""): row for row in candidates if row.get("stock_code")}
    fu_by_code = {str(row.get("entity_key") or ""): row for row in followups if row.get("entity_key")}
    return {
        "candidate_by_code": by_code,
        "followup_by_code": fu_by_code,
        "pending_candidates": [r for r in candidates if r.get("status") == "pending"],
        "pending_followups": [r for r in followups if r.get("status") == "pending"],
        "completed_followups": len([r for r in followups if r.get("status") == "completed"]),
    }


def source_text(status: str | None) -> str:
    return {"applied": "\u5019\u9009\u8f6c\u6b63", "pending": "\u5019\u9009\u6c60", "rejected": "\u5df2\u62d2\u7edd\u5019\u9009"}.get(str(status or ""), "\u6b63\u5f0f\u8ddf\u8e2a\u6c60")


def decorate(row: dict[str, Any], ctx: dict[str, Any], src: str | None = None) -> dict[str, Any]:
    code = str(row.get("stock_code") or "").strip()
    cand = ctx.get("candidate_by_code", {}).get(code)
    fu = ctx.get("followup_by_code", {}).get(code)
    item = dict(row)
    item["candidate_status"] = cand.get("status") if cand else None
    item["source_label"] = src or source_text(item.get("candidate_status"))
    item["followup_task"] = fu
    item["followup_status"] = fu.get("status") if fu else None
    item["governance_status"] = "\u6b63\u5f0f\u8ddf\u8e2a"
    return item


def group_rows(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("chain_node_id") or "\u672a\u5206\u7c7b"), []).append(row)
    return grouped


def market_snapshot(code: str, as_of: str | None = None) -> dict[str, Any]:
    if not is_scoreable_a_share(code):
        return {"rows": 0, "latest_date": None, "latest_close": None, "exact": False}
    conn = get_conn()
    try:
        count = conn.execute("SELECT COUNT(*) FROM stock_daily WHERE stock_code=?", (code,)).fetchone()[0]
        if as_of:
            latest = conn.execute("SELECT date, close FROM stock_daily WHERE stock_code=? AND date<=? ORDER BY date DESC LIMIT 1", (code, as_of)).fetchone()
            exact = conn.execute("SELECT 1 FROM stock_daily WHERE stock_code=? AND date=? LIMIT 1", (code, as_of)).fetchone()
        else:
            latest = conn.execute("SELECT date, close FROM stock_daily WHERE stock_code=? ORDER BY date DESC LIMIT 1", (code,)).fetchone()
            exact = None
    finally:
        conn.close()
    return {"rows": int(count or 0), "latest_date": latest["date"] if latest else None, "latest_close": fnum(latest["close"], None) if latest else None, "exact": bool(exact)}


def financial_snapshot(code: str, as_of: str | None = None) -> dict[str, Any]:
    if not is_scoreable_a_share(code):
        return {"rows": 0, "report": None, "publish": None, "eps": None}
    conn = get_conn()
    try:
        count = conn.execute("SELECT COUNT(*) FROM financial_data WHERE stock_code=?", (code,)).fetchone()[0]
        sql = "SELECT report_period, publish_date, eps FROM financial_data WHERE stock_code=?"
        args: tuple[Any, ...] = (code,)
        if as_of:
            sql += " AND publish_date<=?"
            args = (code, as_of)
        sql += " ORDER BY report_period DESC, publish_date DESC LIMIT 1"
        latest = conn.execute(sql, args).fetchone()
    finally:
        conn.close()
    return {"rows": int(count or 0), "report": latest["report_period"] if latest else None, "publish": latest["publish_date"] if latest else None, "eps": fnum(latest["eps"], None) if latest else None}


def enrich_score(row: dict[str, Any], score_source: str) -> dict[str, Any]:
    item = dict(row)
    code = str(item.get("stock_code") or "")
    score_date = str(item.get("date") or date.today().isoformat())
    warnings: list[str] = []
    stored_market_status = str(item.get("market_data_status") or "").strip()
    stored_financial_status = str(item.get("financial_data_status") or "").strip()

    if score_source == "db" and stored_market_status and stored_market_status != "unknown":
        market_date = item.get("market_data_date")
        financial_date = item.get("financial_data_date")
        if stored_market_status == "complete":
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u884c\u60c5\u5b8c\u6574"
        elif stored_market_status == "stale":
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u884c\u60c5\u975e\u5f53\u65e5"
            warnings.append(f"\u8bc4\u5206\u65e5 {score_date}\uff0c\u6700\u8fd1\u884c\u60c5\u65e5 {market_date or '-'}\u3002")
        else:
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u7f3a\u884c\u60c5"
            warnings.append("\u627e\u4e0d\u5230 stock_daily\uff0c\u6280\u672f\u548c\u91cf\u80fd\u7ef4\u5ea6\u53ef\u80fd\u6765\u81ea\u9ed8\u8ba4\u503c\u3002")
        if stored_financial_status == "missing":
            warnings.append("\u627e\u4e0d\u5230 financial_data\uff0c\u8d22\u52a1\u7ef4\u5ea6\u9700\u8981\u56de\u586b\u3002")
        item.update({"score_source": score_source, "score_date": score_date, "score_quality_label": label, "score_quality_warnings": warnings, "market_latest_date": market_date, "financial_latest_report": financial_date})
        return item

    mkt = market_snapshot(code, score_date)
    fin = financial_snapshot(code, score_date)
    if score_source == "db":
        if not mkt["rows"]:
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u7f3a\u884c\u60c5"
            warnings.append("\u627e\u4e0d\u5230 stock_daily\uff0c\u6280\u672f\u548c\u91cf\u80fd\u7ef4\u5ea6\u53ef\u80fd\u6765\u81ea\u9ed8\u8ba4\u503c\u3002")
        elif mkt["exact"]:
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u884c\u60c5\u5b8c\u6574"
        else:
            label = "\u6b63\u5f0f\u8bc4\u5206 / \u884c\u60c5\u975e\u5f53\u65e5"
            warnings.append(f"\u8bc4\u5206\u65e5 {score_date}\uff0c\u6700\u8fd1\u884c\u60c5\u65e5 {mkt.get('latest_date') or '-'}\u3002")
        if not fin["rows"]:
            warnings.append("\u627e\u4e0d\u5230 financial_data\uff0c\u8d22\u52a1\u7ef4\u5ea6\u9700\u8981\u56de\u586b\u3002")
    else:
        label = "\u5373\u65f6\u4f30\u7b97 / \u672a\u5199\u5165\u6b63\u5f0f\u6d41\u6c34"
        warnings.append("\u672a\u627e\u5230\u6b63\u5f0f\u4e94\u7ef4\u8bc4\u5206\u8bb0\u5f55\uff0c\u4ec5\u4f9b\u9875\u9762\u53c2\u8003\u3002")
    item.update({"score_source": score_source, "score_date": score_date, "score_quality_label": label, "score_quality_warnings": warnings, "market_latest_date": mkt.get("latest_date"), "financial_latest_report": fin.get("report")})
    return item


def latest_db_score(code: str, name: str, domain_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = None
        if is_scoreable_a_share(code):
            row = conn.execute("SELECT * FROM stock_five_dim_score WHERE stock_code=? AND domain_id=? ORDER BY date DESC LIMIT 1", (code, domain_id)).fetchone()
        if row is None and name:
            row = conn.execute("SELECT * FROM stock_five_dim_score WHERE stock_name=? AND domain_id=? ORDER BY date DESC LIMIT 1", (name, domain_id)).fetchone()
    finally:
        conn.close()
    return enrich_score(dict(row), "db") if row else None


def estimate_score(name: str, code: str, node: str, domain_id: str, config: Any) -> dict[str, Any]:
    if not is_scoreable_a_share(code):
        raise ValueError("stock_code must be a 6-digit A-share code")
    seed = int(hashlib.md5((code or name).encode("utf-8")).hexdigest()[:8], 16) % 100
    result = score_stock(
        stock_code=code, stock_name=name or code, theme_name=node, domain_id=domain_id, d=date.today(), config=config,
        theme_revenue_pct=50 + seed * 0.3, has_core_customer_cert=seed > 30, has_expansion_plan=seed > 20, is_top3_in_sector=seed > 40,
        revenue_yoy=50 + seed * 2, net_profit_yoy=30 + seed * 3, gross_margin=20 + seed * 0.3, roe=5 + seed * 0.25,
        operating_cf_ratio=0.5 + seed * 0.01, debt_ratio=60 - seed * 0.3, goodwill_ratio=max(0, 40 - seed * 0.4), pledge_ratio=max(0, 50 - seed * 0.5),
        lhb_net_buy_30d=seed * 200, lhb_institution_count=int(seed / 15), north_flow_30d=seed * 500, institution_visit_count=int(seed / 8), shareholder_count_change=-seed * 0.4,
        pct_from_ma20=15 - seed * 0.2, volume_trend=0.5 + seed * 0.02, monthly_return=seed * 0.5, has_violation_record=seed < 5,
    )
    quality = enrich_score({"stock_code": code, "date": date.today().isoformat()}, "estimated")
    return {"name": name or code, "stock_code": code, "score": fnum(result.total_score), "grade": str(result.purity_grade), "cn": True, "purity": fnum(result.score_purity), "financial": fnum(result.score_financial), "capital": fnum(result.score_capital), "technical": fnum(result.score_technical), "risk": fnum(result.score_risk), **quality}


def score_entry(name: str, code: str, node: str, domain_id: str, config: Any) -> dict[str, Any]:
    hit = latest_db_score(code, name, domain_id)
    if hit and hit.get("total_score") is not None:
        return {"name": name or hit.get("stock_name") or code, "stock_code": hit.get("stock_code") or code, "score": fnum(hit.get("total_score")), "grade": str(hit.get("purity_grade") or "B"), "cn": True, "purity": fnum(hit.get("score_purity")), "financial": fnum(hit.get("score_financial")), "capital": fnum(hit.get("score_capital")), "technical": fnum(hit.get("score_technical")), "risk": fnum(hit.get("score_risk")), **hit}
    return estimate_score(name, code, node, domain_id, config)


def render_quality(row: dict[str, Any], *, compact: bool = False) -> None:
    st.caption(str(row.get("score_quality_label") or "-"))
    warnings = [str(w) for w in (row.get("score_quality_warnings") or []) if str(w)]
    if not warnings:
        return
    if compact:
        st.caption("\u6570\u636e\u63d0\u793a: " + " | ".join(warnings[:2]))
    else:
        for warning in warnings:
            st.warning(warning, icon=None)


def render_followups(ctx: dict[str, Any]) -> None:
    pending = ctx.get("pending_followups", [])
    if not pending:
        return
    with st.expander(f"\u5f85\u56de\u586b\u4e2a\u80a1\u4efb\u52a1 ({len(pending)})"):
        for row in pending[:12]:
            details = row.get("details") or {}
            code = str(details.get("stock_code") or row.get("entity_key") or "")
            name = str(details.get("stock_name") or code)
            c1, c2, c3 = st.columns([4, 1, 1])
            c1.markdown(f"**{name}** `{code}`")
            if c2.button("\u5b8c\u6210", key=f"done_{row['id']}", width="stretch"):
                updated = set_followup_task_status(int(row["id"]), "completed", note="stock desk completion")
                set_feedback(FEEDBACK_KEY, "success", f"\u5df2\u6807\u8bb0 {name} \u5b8c\u6210\u56de\u586b\u3002", result_details(updated))
                st.rerun()
            if c3.button("\u8c41\u514d", key=f"skip_{row['id']}", width="stretch"):
                updated = set_followup_task_status(int(row["id"]), "waived", note="stock desk waived")
                set_feedback(FEEDBACK_KEY, "warning", f"\u5df2\u6807\u8bb0 {name} \u65e0\u9700\u5904\u7406\u3002", result_details(updated))
                st.rerun()


def valuation_box(code: str, financial_score: float) -> None:
    st.subheader("\u4f30\u503c\u6570\u636e")
    try:
        val = get_pipeline().get_stock_valuation(code)
    except Exception:
        val = None
    if val:
        v = dict(val)
        a, b, c = st.columns(3)
        a.metric("\u5f53\u524d\u4ef7", f"{fnum(v.get('current_price')):.2f}" if v.get("current_price") else "-")
        b.metric("PE TTM", f"{fnum(v.get('pe_ttm')):.1f}x" if v.get("pe_ttm") else "-")
        c.metric("\u4f30\u503c\u533a\u95f4", str(v.get("current_zone") or "-"))
        st.caption(source_label("stock_valuation"))
        return
    mkt, fin = market_snapshot(code), financial_snapshot(code)
    if mkt.get("latest_close") and fin.get("eps") and fin["eps"] > 0:
        pe = float(mkt["latest_close"]) / float(fin["eps"])
        a, b, c = st.columns(3)
        a.metric("\u6700\u65b0\u6536\u76d8", f"{mkt['latest_close']:.2f}")
        b.metric("\u7b80\u5355PE", f"{pe:.1f}x")
        c.metric("\u8d22\u52a1\u5206", f"{financial_score:.0f}")
        st.caption("\u7531\u884c\u60c5\u548cEPS\u63a8\u5bfc\uff0c\u4e0d\u662f\u6b63\u5f0f\u4f30\u503c\u8868\u3002")
    else:
        st.info("\u6682\u65e0\u53ef\u7528\u4f30\u503c\u6570\u636e\u3002")


def finance_table(code: str, name: str) -> None:
    st.subheader("\u8d22\u52a1\u6458\u8981")
    conn = get_conn()
    try:
        rows = conn.execute("""
            SELECT report_period, publish_date, revenue, revenue_yoy, net_profit, net_profit_yoy,
                   gross_margin, net_margin, roe, debt_ratio, eps, bps
            FROM financial_data WHERE stock_code=? OR stock_name=?
            ORDER BY report_period DESC, publish_date DESC LIMIT 5
        """, (code, name)).fetchall()
    finally:
        conn.close()
    if not rows:
        st.caption(empty_state("\u6682\u65e0\u8d22\u52a1\u6570\u636e\uff0c\u7b49\u5f85\u56de\u586b\u6216\u65e5\u5e38\u540c\u6b65\u3002"))
        return
    df = pd.DataFrame([dict(r) for r in rows]).rename(columns={"report_period":"\u62a5\u544a\u671f", "publish_date":"\u62ab\u9732\u65e5", "revenue":"\u8425\u6536", "revenue_yoy":"\u8425\u6536YoY%", "net_profit":"\u51c0\u5229\u6da6", "net_profit_yoy":"\u51c0\u5229YoY%", "gross_margin":"\u6bdb\u5229\u7387%", "net_margin":"\u51c0\u5229\u7387%", "roe":"ROE%", "debt_ratio":"\u8d1f\u503a\u7387%"})
    st.dataframe(df, width="stretch", hide_index=True)


def batch_view(domain_id: str, domain_label: str, stocks: dict[str, list[dict[str, Any]]], watch_rows: list[dict[str, Any]], ctx: dict[str, Any]) -> None:
    try:
        config = load_domain(domain_id)
    except Exception as exc:
        st.error(temporary_unavailable("\u9886\u57df\u914d\u7f6e", str(exc)))
        return
    st.title("\u4ea7\u4e1a\u94fe\u4e2a\u80a1\u7814\u5224")
    total = sum(len(v) for v in stocks.values())
    a, b, c, d, e = st.columns(5)
    a.metric("\u8ddf\u8e2a\u4e2a\u80a1", len(watch_rows)); b.metric("\u5c55\u793a\u6807\u7684", total); c.metric("\u5f85\u5ba1\u5019\u9009", len(ctx.get("pending_candidates", []))); d.metric("\u5f85\u56de\u586b", len(ctx.get("pending_followups", []))); e.metric("\u5df2\u5b8c\u6210", ctx.get("completed_followups", 0))
    c1, c2 = st.columns([1, 3])
    if c1.button("\u8fdb\u5165\u5355\u80a1\u67e5\u8be2", width="stretch"):
        st.session_state.batch_stocks = None; st.session_state._force_single_stock = True; st.rerun()
    c2.caption("A\u80a1\u4f18\u5148\u8bfb\u53d6\u6b63\u5f0f\u8bc4\u5206\uff0c\u7f3a\u5931\u65f6\u663e\u793a\u5373\u65f6\u4f30\u7b97\u548c\u6570\u636e\u8d28\u91cf\u63d0\u793a\u3002")
    sig = hashlib.md5(repr(sorted((k, len(v)) for k, v in stocks.items())).encode("utf-8")).hexdigest()
    key = f"{domain_id}:{sig}:{date.today().isoformat()}"
    cache = st.session_state.get("stock_desk_batch_cache") or {}
    refresh_batch = st.button("\u91cd\u65b0\u8bc4\u5206", width="stretch")
    if refresh_batch or key not in cache:
        results: dict[str, list[dict[str, Any]]] = {}
        cn = foreign = scored = 0
        for node, rows in stocks.items():
            out = []
            for raw in rows:
                entry = parse_stock(raw)
                name, code = entry["stock_name"], entry["stock_code"]
                if not is_scoreable_a_share(code):
                    foreign += 1; out.append({"name": name, "stock_code": code, "cn": False, "score": None, "score_quality_label": "\u53c2\u8003\u6807\u7684 / \u975eA\u80a1"}); continue
                cn += 1
                try:
                    item = score_entry(name, code, node, domain_id, config); scored += 1
                except Exception as exc:
                    item = {"name": name, "stock_code": code, "cn": True, "score": 0, "grade": "N/A", "purity": 0, "financial": 0, "capital": 0, "technical": 0, "risk": 0, "score_quality_label": "\u8bc4\u5206\u5931\u8d25", "score_quality_warnings": [str(exc)]}
                out.append({**(raw if isinstance(raw, dict) else {}), **item})
            out.sort(key=lambda x: (bool(x.get("cn")), fnum(x.get("score"))), reverse=True)
            results[node] = out
        avg = sum(fnum(x.get("score")) for rows in results.values() for x in rows if x.get("cn")) / scored if scored else 0
        cache[key] = {"results": results, "cn": cn, "foreign": foreign, "avg": avg}
        st.session_state["stock_desk_batch_cache"] = cache
    payload = cache[key]
    x1, x2, x3 = st.columns(3)
    x1.metric("A\u80a1\u53ef\u8bc4", payload["cn"]); x2.metric("\u53c2\u8003\u6807\u7684", payload["foreign"]); x3.metric("A\u80a1\u5747\u5206", f"{payload['avg']:.0f}" if payload["cn"] else "-")
    for node, rows in payload["results"].items():
        with st.expander(f"{node} | {len(rows)} \u53ea", expanded=len(payload["results"]) <= 3):
            seen = set()
            for i, row in enumerate(rows):
                code = str(row.get("stock_code") or row.get("name") or "")
                if code in seen:
                    continue
                seen.add(code)
                if not row.get("cn"):
                    st.caption(f"\u53c2\u8003\u516c\u53f8: {row.get('name', '')}")
                    continue
                l, m, r = st.columns([3, 1, 1])
                l.markdown(f"**{row.get('grade','B')}** {row.get('name','')} `{row.get('stock_code','')}`")
                l.caption(f"\u7eaf\u5ea6 {fnum(row.get('purity')):.0f} | \u8d22\u52a1 {fnum(row.get('financial')):.0f} | \u4e3b\u529b {fnum(row.get('capital')):.0f} | \u6280\u672f {fnum(row.get('technical')):.0f} | \u98ce\u9669 {fnum(row.get('risk')):.0f}")
                with l: render_quality(row, compact=True)
                m.metric("\u603b\u5206", f"{fnum(row.get('score')):.0f}")
                if r.button("\u6df1\u5ea6\u5206\u6790", key=f"bs_{node}_{i}_{code}", width="stretch"):
                    st.session_state.selected_batch_stock = row.get("name", ""); st.session_state.selected_batch_stock_code = row.get("stock_code", ""); st.session_state._force_single_stock = True; st.session_state.batch_stocks = None; st.rerun()
    st.stop()


def single_view(domain_id: str, watch_rows: list[dict[str, Any]], ctx: dict[str, Any]) -> None:
    st.title("\u4e2a\u80a1\u7814\u7a76\u53f0")
    st.caption("\u4e94\u7ef4\u8bc4\u5206 | \u6570\u636e\u8d28\u91cf | \u8d8b\u52bf | \u8d22\u52a1")
    if watch_rows and st.button("\u8fd4\u56de\u8ddf\u8e2a\u6c60", width="stretch"):
        st.session_state._force_single_stock = False; st.rerun()
    picked_name = st.session_state.pop("selected_batch_stock", None)
    picked_code = st.session_state.pop("selected_batch_stock_code", "")
    default_name, default_code = "\u4e2d\u9645\u65ed\u521b", "300308"
    if is_scoreable_a_share(picked_code):
        default_code = picked_code
        resolved_name = resolve_a_share_name(picked_code)
        default_name = resolved_name if resolved_name and resolved_name != picked_code else (picked_name or default_name)
    elif picked_name:
        default_name, default_code = picked_name, ""
    elif watch_rows:
        default_name = str(watch_rows[0].get("stock_name") or default_name); default_code = str(watch_rows[0].get("stock_code") or default_code)
    q1, q2 = st.columns([1, 2])
    code = q1.text_input("\u80a1\u7968\u4ee3\u7801", default_code)
    name = q2.text_input("\u80a1\u7968\u540d\u79f0", default_name)
    if name and not is_scoreable_a_share(code):
        resolved = resolve_a_share_ticker(name)
        if is_scoreable_a_share(resolved):
            code = resolved; st.caption(f"\u5df2\u89e3\u6790A\u80a1\u4ee3\u7801: {code}")
    if not is_scoreable_a_share(code):
        st.warning("\u8bf7\u8f93\u51656\u4f4dA\u80a1\u4ee3\u7801\u6216\u53ef\u89e3\u6790\u7684A\u80a1\u540d\u79f0\u3002", icon=None); st.stop()
    try:
        config = load_domain(domain_id)
    except Exception as exc:
        st.error(temporary_unavailable("\u9886\u57df\u914d\u7f6e", str(exc))); return
    task = ctx.get("followup_by_code", {}).get(code)
    if task and task.get("status") == "pending":
        st.info("\u8be5\u4e2a\u80a1\u6709\u5f85\u56de\u586b\u4efb\u52a1\u3002")
        if st.button("\u6807\u8bb0\u56de\u586b\u5df2\u5b8c\u6210", width="stretch"):
            updated = set_followup_task_status(int(task["id"]), "completed", note="single stock page completion")
            set_feedback(FEEDBACK_KEY, "success", "\u5df2\u6807\u8bb0\u4e3a\u5b8c\u6210\u3002", result_details(updated)); st.rerun()
    raw = None
    try:
        raw = get_pipeline().get_stock_score(code, domain_id)
    except Exception:
        raw = None
    score = enrich_score(dict(raw), "db") if raw else latest_db_score(code, name, domain_id)
    if not score:
        st.caption("\u6570\u636e\u6765\u6e90: \u5373\u65f6\u4f30\u7b97")
        est = estimate_score(name or code, code, "\u7528\u6237\u67e5\u8be2", domain_id, config)
        score = {"total_score": est["score"], "score_purity": est["purity"], "score_financial": est["financial"], "score_capital": est["capital"], "score_technical": est["technical"], "score_risk": est["risk"], "purity_grade": est["grade"], "stock_name": name or code, **est}
    else:
        st.caption("\u6570\u636e\u6765\u6e90: \u6b63\u5f0f\u8bc4\u5206\u8bb0\u5f55")
    total, purity, financial, capital, technical, risk = [fnum(score.get(k)) for k in ["total_score", "score_purity", "score_financial", "score_capital", "score_technical", "score_risk"]]
    display = str(score.get("stock_name") or name or code)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("\u4e94\u7ef4\u603b\u5206", f"{total:.0f}/100", delta=f"\u8bc4\u7ea7 {score.get('purity_grade') or score.get('grade') or 'B'}")
    k2.metric("\u8bc4\u5206\u65e5", str(score.get("date") or score.get("score_date") or "-")); k3.metric("\u884c\u60c5\u65e5", str(score.get("market_latest_date") or "-")); k4.metric("\u6807\u7684", display[:12])
    render_quality(score)
    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("\u4e94\u7ef4\u96f7\u8fbe")
        fig = go.Figure(go.Scatterpolar(r=[purity / 25 * 100, financial / 20 * 100, capital / 20 * 100, technical / 20 * 100, risk / 15 * 100], theta=["\u9898\u6750\u7eaf\u5ea6", "\u8d22\u52a1", "\u4e3b\u529b", "\u6280\u672f", "\u98ce\u9669"], fill="toself", name=display))
        fig.update_layout(polar={"radialaxis": {"range": [0, 100]}}, height=420)
        st.plotly_chart(fig, width="stretch")
    with right:
        valuation_box(code, financial)
    st.divider()
    st.subheader("\u4e94\u7ef4\u8bc4\u5206\u8d8b\u52bf")
    try:
        hist = get_pipeline().get_stock_score_history(code, domain_id, 90)
        if hist and len(hist) >= 2:
            df = pd.DataFrame(hist)
            cols = [c for c in ["total_score", "score_purity", "score_capital", "score_technical", "score_risk"] if c in df.columns]
            st.plotly_chart(px.line(df, x="date", y=cols, height=380), width="stretch")
            st.caption(source_label("stock_five_dim_score"))
        else:
            st.info("\u8bc4\u5206\u5386\u53f2\u8fd8\u4e0d\u591f\u5b8c\u6574\u3002")
    except Exception as exc:
        st.info(temporary_unavailable("\u8bc4\u5206\u8d8b\u52bf", str(exc)))
    st.divider(); finance_table(code, display)


loader = get_domain_loader()
domains = loader.load_all()
labels = {did: f"{cfg.icon} {cfg.name}" for did, cfg in domains.items()} or {"ai_hardware": "AI\u7b97\u529b\u786c\u4ef6"}
ids = list(labels.keys())
default = st.session_state.get("batch_domain", st.session_state.get("stock_domain", ids[0]))
selected = st.selectbox("\u9886\u57df", ids, index=ids.index(default) if default in ids else 0, format_func=lambda x: labels.get(x, x), key="stock_domain")
render_feedback(FEEDBACK_KEY)
render_domain_health_banner(selected, include_data=True)
ctx = governance(selected)
watch_rows = [decorate(r, ctx) for r in load_watchlist(selected)]
render_followups(ctx)

source_stocks: dict[str, list[dict[str, Any]]] = {}
if st.session_state.get("batch_stocks"):
    for node, suppliers in (st.session_state.batch_stocks or {}).items():
        source_stocks[node] = [decorate({"chain_node_id": node, **parse_stock(s)}, ctx, "\u5f53\u524d\u4f1a\u8bdd\u63a8\u9001") for s in suppliers]
elif watch_rows and not st.session_state.get("_force_single_stock"):
    source_stocks = group_rows(watch_rows)

if source_stocks:
    batch_view(selected, labels.get(selected, selected), source_stocks, watch_rows, ctx)
else:
    single_view(selected, watch_rows, ctx)
