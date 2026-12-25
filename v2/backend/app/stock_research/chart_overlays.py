"""Read-Only Pro Chart Research Overlays Engine (SOP Wave 1 · Package V2).

Aggregates Serendipity's proprietary chart overlays for a stock symbol:
1. ``price_anchors``:
   - ``pe_3y_median_price``: 3Y PE-TTM median implied price (ADR-02 null-safe)
   - ``user_target_price`` / ``user_kill_price``: strictly explicit numeric prices
     parsed from ``user_research_note_v1.thesis_json`` (``None`` if absent/ambiguous)
2. ``events`` (chronologically sorted, strict ADR-01 PIT ``<= as_of_date``):
   - ``ex_dividend`` (from ``stock_adj_factor`` jump dates)
   - ``earnings`` (from ``stock_financial_current`` PIT ``notice_date <= as_of``)
   - ``unlock`` (from ``cn_restricted_release/share_float`` PIT ``ann_date <= as_of``)
   - ``inst_survey`` (from ``cn_governance/stk_surv`` PIT ``surv_date <= as_of``)
   - ``block_trade`` (from ``cn_block_trade`` PIT ``trade_date <= as_of``)
   - ``hypothesis`` (from ``research_event_v2`` + ``research_basket_v2`` +
     ``research_basket_return_v2`` showing T+5/T+10/T+20 realized returns)
3. ``range_flow_series`` (optional ``include_etf_flow=True``):
   - ``etf_passive_daily`` reusing ``universal_compare._load_etf_passive_batch``.

Strict invariants:
- ``writes_performed=False``, ``llm_calls=0``.
- ADR-01 PIT filtering, ADR-02 null-safe (no zero-fill for indices/ETFs),
  ADR-05 zero formal score mutation.
- Uses ``datetime.now(timezone.utc)`` exclusively.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
import statistics
from typing import Any

import duckdb

from app.db import connection as db_connection
from app.db.connection import get_market_db_path
from app.market_cockpit.queries import normalize_qdc_symbol
from app.platform_data.market_store import connect_ro as connect_market_ro
from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config
from app.stock_research.universal_compare import _load_etf_passive_batch, _parquet_files

_CODE6_RE = re.compile(r"(\d{6})")
# Match explicit price anchors only (e.g. "目标价 1800元", "¥1650.5", "跌破1400元", "止损价: 1350")
# Deliberately excludes multiples ("25x", "PE 30") and percentages ("-15%").
_PRICE_CUE_BEFORE_RE = re.compile(
    r"(?:目标价|止损价|证伪价|参考价|跌破|低于|高于|突破|价格|¥|￥)\s*[:：]?\s*(\d+(?:\.\d+)?)(?!\s*(?:%|倍|x|X|PE|PB|PS|亿|万))"
)
_PRICE_CUE_AFTER_RE = re.compile(
    r"(?<!\d)(\d+(?:\.\d+)?)\s*(?:元|块)(?![/／]股\s*EPS)"
)


def _clean_float(val: Any, digits: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _extract_explicit_price(text: str | None) -> float | None:
    """Extract an explicit numeric stock price from user thesis text, or None if ambiguous."""
    raw = str(text or "").strip()
    if not raw:
        return None
    m1 = _PRICE_CUE_BEFORE_RE.search(raw)
    if m1:
        val = _clean_float(m1.group(1), 2)
        if val is not None and val > 0:
            return val
    m2 = _PRICE_CUE_AFTER_RE.search(raw)
    if m2:
        val = _clean_float(m2.group(1), 2)
        if val is not None and val > 0:
            return val
    return None


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def get_stock_chart_overlays(
    symbol: str,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    as_of_date: str | None = None,
    include_etf_flow: bool = False,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
    app_db_path: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only proprietary research overlays for ProMarketChart (0 LLM, 0 writes)."""
    raw_s = str(symbol or "").strip()
    if not raw_s:
        raise ValueError("symbol is required")
    m = _CODE6_RE.search(raw_s.upper())
    if not m:
        raise ValueError(f"Invalid symbol: {symbol!r}")
    code6 = m.group(1)
    norm_in = f"{code6}.XBSE" if ("." not in raw_s and code6.startswith(("4", "8"))) else raw_s
    qdc_sym, resolved_type = normalize_qdc_symbol(norm_in, asset_type="auto")
    ts_code = (
        f"{code6}.SH"
        if qdc_sym.endswith(".XSHG")
        else (f"{code6}.BJ" if qdc_sym.endswith(".XBSE") else f"{code6}.SZ")
    )

    clean_as_of = (
        str(as_of_date).strip()[:10]
        if as_of_date and str(as_of_date).strip()
        else (
            str(end_date).strip()[:10]
            if end_date and str(end_date).strip()
            else datetime.now(timezone.utc).date().isoformat()
        )
    )
    date.fromisoformat(clean_as_of)

    eff_end = str(end_date).strip()[:10] if end_date and str(end_date).strip() else clean_as_of
    date.fromisoformat(eff_end)
    pit_end = min(eff_end, clean_as_of)

    eff_start = (
        str(start_date).strip()[:10]
        if start_date and str(start_date).strip()
        else (date.fromisoformat(eff_end) - timedelta(days=400)).isoformat()
    )
    date.fromisoformat(eff_start)

    price_anchors: dict[str, Any] = {
        "pe_3y_median_price": None,
        "pe_3y_median": None,
        "pe_3y_sample_count": 0,
        "user_target_price": None,
        "user_target_excerpt": None,
        "user_kill_price": None,
        "user_kill_excerpt": None,
    }
    events: list[dict[str, Any]] = []
    range_flow_series: dict[str, dict[str, float | None]] = {}
    sources: list[str] = []

    # ADR-02: Indices & ETFs do not have stock-specific fundamentals/unlocks/PE median anchors
    if resolved_type != "stock":
        return {
            "symbol": qdc_sym,
            "code6": code6,
            "asset_type": resolved_type,
            "start_date": eff_start,
            "end_date": eff_end,
            "as_of_date": clean_as_of,
            "price_anchors": price_anchors,
            "events": events,
            "range_flow_series": range_flow_series,
            "contract": {
                "writes_performed": False,
                "llm_calls": 0,
                "pit_policy": "adr01_ann_date_le_as_of",
                "missing_policy": "adr02_null_no_zero_fill",
                "sources": sources,
            },
        }

    mpath = Path(market_db_path).resolve() if market_db_path else get_market_db_path(configured_only=False)
    apath = Path(app_db_path).resolve() if app_db_path else db_connection.get_v2_db_path().resolve()
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    lake = Path(quant_lake_root).resolve() if quant_lake_root else get_quant_config().quant_lake_root

    cur_close: float | None = None
    cur_pe: float | None = None
    sqlite_pe_hist: list[float] = []
    raw_close_map: dict[str, float] = {}
    latest_circ_shares: float | None = None

    # ------------------------------------------------------------------
    # 1. qdc_market.sqlite (?mode=ro): ex-dividend jumps, earnings, latest PE
    # ------------------------------------------------------------------
    if mpath is not None and mpath.exists():
        mcon = connect_market_ro(mpath)
        try:
            sources.append("qdc_market.sqlite (?mode=ro)")

            # Latest valuation & fallback PE history (<= clean_as_of)
            val_3y_cut = (date.fromisoformat(clean_as_of) - timedelta(days=3 * 366)).isoformat()
            for r in mcon.execute(
                """
                SELECT trade_day, close, pe_ttm, circulating_shares
                FROM stock_valuation_daily
                WHERE instrument_id = ? AND trade_day >= ? AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                (qdc_sym, val_3y_cut, clean_as_of),
            ).fetchall():
                td_v = str(r[0])[:10]
                c_v = _clean_float(r[1], 4)
                p_v = _clean_float(r[2], 4)
                if c_v is not None and c_v > 0:
                    cur_close = c_v
                    raw_close_map[td_v] = c_v
                if p_v is not None:
                    cur_pe = p_v
                    if 0 < p_v <= 500:
                        sqlite_pe_hist.append(p_v)
                if r[3] is not None and float(r[3]) > 0:
                    latest_circ_shares = float(r[3])

            # Ex-dividend events from stock_adj_factor jumps
            adj_rows = mcon.execute(
                """
                SELECT effective_day, hfq_factor
                FROM stock_adj_factor
                WHERE instrument_id = ? AND effective_day <= ?
                ORDER BY effective_day ASC, publication_id ASC
                """,
                (qdc_sym, pit_end),
            ).fetchall()
            dedup_adj: dict[str, float] = {}
            for eff_d, hf in adj_rows:
                if hf is not None and math.isfinite(float(hf)) and float(hf) > 0:
                    dedup_adj[str(eff_d)[:10]] = float(hf)
            prev_hf: float | None = None
            for eff_d in sorted(dedup_adj.keys()):
                hf = dedup_adj[eff_d]
                if prev_hf is not None and abs((hf / prev_hf) - 1.0) > 1e-4:
                    if eff_start <= eff_d <= pit_end:
                        jump_pct = round(((hf / prev_hf) - 1.0) * 100.0, 2)
                        events.append(
                            {
                                "date": eff_d,
                                "category": "ex_dividend",
                                "badge": "除权",
                                "title": f"除权除息（复权因子变动 {jump_pct:+.2f}%）",
                                "detail": f"后复权因子由 {prev_hf:.4f} 调整至 {hf:.4f}",
                                "tone": "info",
                                "meta": {"prev_hfq": round(prev_hf, 6), "hfq_factor": round(hf, 6)},
                            }
                        )
                prev_hf = hf

            # PIT Earnings disclosures from stock_financial_current (notice_date <= clean_as_of)
            seen_fin_days: set[tuple[str, str]] = set()
            for r in mcon.execute(
                """
                SELECT report_period, report_type, notice_date,
                       total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct
                FROM stock_financial_current
                WHERE instrument_id = ?
                  AND notice_date IS NOT NULL AND notice_date <> ''
                  AND substr(notice_date, 1, 10) >= ?
                  AND substr(notice_date, 1, 10) <= ?
                ORDER BY notice_date ASC, publication_id ASC
                """,
                (qdc_sym, eff_start, pit_end),
            ).fetchall():
                rp = str(r[0] or "")
                rtype = str(r[1] or "财报")
                nd = str(r[2])[:10]
                if (nd, rp) in seen_fin_days:
                    continue
                seen_fin_days.add((nd, rp))
                rev_yoy = _clean_float(r[3], 1)
                np_yoy = _clean_float(r[4], 1)
                roe = _clean_float(r[5], 1)
                parts = []
                if rev_yoy is not None:
                    parts.append(f"营收同比 {rev_yoy:+.1f}%")
                if np_yoy is not None:
                    parts.append(f"净利同比 {np_yoy:+.1f}%")
                if roe is not None:
                    parts.append(f"ROE {roe:.1f}%")
                events.append(
                    {
                        "date": nd,
                        "category": "earnings",
                        "badge": "财报",
                        "title": f"{rp} {rtype}披露",
                        "detail": " · ".join(parts) if parts else "财务报告正式披露",
                        "tone": "positive" if (np_yoy is not None and np_yoy >= 0) else "warning",
                        "meta": {
                            "report_period": rp,
                            "revenue_yoy_pct": rev_yoy,
                            "netprofit_yoy_pct": np_yoy,
                            "roe_pct": roe,
                        },
                    }
                )
        finally:
            mcon.close()

    # ------------------------------------------------------------------
    # 2. DuckDB zero-copy reads (3Y PE median, PIT unlock / survey / block / optional ETF flow)
    # ------------------------------------------------------------------
    dcon = duckdb.connect(":memory:")
    try:
        # 2a. 3Y PE median implied price
        pe_vals: list[float] = []
        val_dir = root / "cn_valuation_1d" / "full"
        val_files = [p.as_posix() for p in sorted(val_dir.glob("*.parquet"))] if val_dir.exists() else []
        if not val_files:
            val_files = _parquet_files(root, "cn_valuation_1d", min_year=int(clean_as_of[:4]) - 3)
        if val_files:
            cutoff_3y = (date.fromisoformat(clean_as_of) - timedelta(days=3 * 366)).isoformat()
            try:
                rows = dcon.execute(
                    """
                    SELECT pe_ttm
                    FROM read_parquet($files, union_by_name=true)
                    WHERE symbol = $sym
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $d1
                      AND pe_ttm > 0 AND pe_ttm <= 500
                    """,
                    {"files": val_files, "sym": qdc_sym, "d0": cutoff_3y, "d1": clean_as_of},
                ).fetchall()
                pe_vals = [float(r[0]) for r in rows if r[0] is not None and math.isfinite(float(r[0]))]
                if pe_vals:
                    sources.append("QDC cn_valuation_1d (3Y PE median)")
            except Exception:
                pe_vals = []
        if not pe_vals and sqlite_pe_hist:
            pe_vals = sqlite_pe_hist

        if cur_close is not None and cur_close > 0 and cur_pe is not None and cur_pe > 0 and len(pe_vals) >= 5:
            med_pe = float(statistics.median(pe_vals))
            eps_ttm = cur_close / cur_pe
            price_anchors["pe_3y_median"] = _clean_float(med_pe, 2)
            price_anchors["pe_3y_median_price"] = _clean_float(eps_ttm * med_pe, 2)
            price_anchors["pe_3y_sample_count"] = len(pe_vals)

        # 2b. PIT Restricted share unlocks (ann_date <= clean_as_of)
        sf_files = _parquet_files(root, "cn_restricted_release/share_float")
        if sf_files:
            try:
                urows = dcon.execute(
                    """
                    WITH dedup AS (
                        SELECT
                            substr(CAST(float_date AS VARCHAR), 1, 10) AS flt_d,
                            COALESCE(CAST(holder_name AS VARCHAR), '--') AS hname,
                            COALESCE(CAST(share_type AS VARCHAR), '限售股') AS stype,
                            MAX(substr(CAST(ann_date AS VARCHAR), 1, 10)) AS ann_d,
                            MAX(CAST(float_ratio AS DOUBLE)) AS ratio
                        FROM read_parquet($files, union_by_name=true)
                        WHERE ts_code IN ($ts_code, $code6)
                          AND ann_date IS NOT NULL AND float_date IS NOT NULL
                          AND substr(CAST(ann_date AS VARCHAR), 1, 10) <= $as_of
                          AND substr(CAST(float_date AS VARCHAR), 1, 10) >= $d0
                          AND substr(CAST(float_date AS VARCHAR), 1, 10) <= $d1
                          AND CAST(float_ratio AS DOUBLE) > 0 AND CAST(float_ratio AS DOUBLE) <= 100.0
                        GROUP BY 1, 2, 3
                    )
                    SELECT flt_d, SUM(ratio) AS total_ratio, COUNT(*) AS cnt, MAX(ann_d) AS ann_d
                    FROM dedup
                    GROUP BY 1
                    ORDER BY 1 ASC
                    """,
                    {"files": sf_files, "ts_code": ts_code, "code6": code6, "as_of": clean_as_of, "d0": eff_start, "d1": eff_end},
                ).fetchall()
                if urows:
                    sources.append("QDC cn_restricted_release (PIT)")
                for flt_d, total_ratio, cnt, ann_d in urows:
                    ratio_v = _clean_float(total_ratio, 2)
                    events.append(
                        {
                            "date": str(flt_d)[:10],
                            "category": "unlock",
                            "badge": "解禁",
                            "title": f"限售解禁（占比 {ratio_v:.2f}%）" if ratio_v is not None else "限售解禁",
                            "detail": f"共 {int(cnt)} 笔限售股解禁（公告日 {str(ann_d)[:10]}）",
                            "tone": "warning",
                            "meta": {"float_ratio_pct": ratio_v, "count": int(cnt), "ann_date": str(ann_d)[:10]},
                        }
                    )
            except Exception:
                pass

        # 2c. PIT Institutional surveys (surv_date <= clean_as_of)
        min_yr = int(eff_start[:4])
        surv_files = _parquet_files(root, "cn_governance/stk_surv", min_year=min_yr)
        if surv_files:
            try:
                srows = dcon.execute(
                    """
                    SELECT substr(CAST(surv_date AS VARCHAR), 1, 10) AS sd, COUNT(*) AS cnt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE ts_code IN ($ts_code, $code6)
                      AND surv_date IS NOT NULL
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) <= $d1
                    GROUP BY 1
                    ORDER BY 1 ASC
                    """,
                    {"files": surv_files, "ts_code": ts_code, "code6": code6, "d0": eff_start, "d1": pit_end},
                ).fetchall()
                if srows:
                    sources.append("QDC cn_governance/stk_surv (PIT)")
                for sd, cnt in srows:
                    events.append(
                        {
                            "date": str(sd)[:10],
                            "category": "inst_survey",
                            "badge": "调研",
                            "title": f"机构调研（{int(cnt)} 家次）",
                            "detail": f"当日记录 {int(cnt)} 家机构参与调研",
                            "tone": "info",
                            "meta": {"survey_count": int(cnt)},
                        }
                    )
            except Exception:
                pass

        # 2d. PIT Block trades (trade_date <= clean_as_of)
        bt_files = _parquet_files(root, "cn_block_trade", min_year=min_yr)
        if bt_files:
            try:
                brows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                        SUM(CAST(amount AS DOUBLE)) AS tot_amt_wan,
                        SUM(CAST(discount_rate AS DOUBLE) * 100.0 * CAST(amount AS DOUBLE)) / NULLIF(SUM(CAST(amount AS DOUBLE)), 0) AS w_disc,
                        COUNT(*) AS cnt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE symbol IN ($sym, $ts_code, $code6)
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $d1
                      AND amount > 0
                    GROUP BY 1
                    ORDER BY 1 ASC
                    """,
                    {"files": bt_files, "sym": qdc_sym, "ts_code": ts_code, "code6": code6, "d0": eff_start, "d1": pit_end},
                ).fetchall()
                if brows:
                    sources.append("QDC cn_block_trade (PIT)")
                for td, amt_wan, w_disc, cnt in brows:
                    amt_v = _clean_float(amt_wan, 1)
                    disc_v = _clean_float(w_disc, 2)
                    disc_txt = f" · 折溢价 {disc_v:+.2f}%" if disc_v is not None else ""
                    events.append(
                        {
                            "date": str(td)[:10],
                            "category": "block_trade",
                            "badge": "大宗",
                            "title": f"大宗交易 {amt_v:.1f}万{disc_txt}" if amt_v is not None else "大宗交易",
                            "detail": f"当日 {int(cnt)} 笔大宗成交",
                            "tone": "neutral",
                            "meta": {"amount_wan": amt_v, "discount_rate_pct": disc_v, "count": int(cnt)},
                        }
                    )
            except Exception:
                pass

        # 2e. Optional ETF passive flow daily map (reusing universal_compare batch loader)
        if include_etf_flow:
            stock_flow, _, ep_src = _load_etf_passive_batch(
                dcon,
                root,
                lake,
                [(code6, qdc_sym, ts_code, "stock")],
                [],
                eff_start,
                pit_end,
                raw_close_by_sym={qdc_sym: raw_close_map} if raw_close_map else None,
                circ_shares_map={qdc_sym: latest_circ_shares} if latest_circ_shares else None,
            )
            if ep_src:
                sources.extend(ep_src)
            ep_map = stock_flow.get(qdc_sym) or {}
            range_flow_series["etf_passive_daily"] = {
                d: rec.get("passive_flow_yuan") for d, rec in sorted(ep_map.items())
            }
    finally:
        dcon.close()

    # ------------------------------------------------------------------
    # 3. serendipity_app.sqlite (?mode=ro): user thesis price anchors + research hypotheses
    # ------------------------------------------------------------------
    if apath.exists():
        acon = sqlite3.connect(f"file:{apath.as_posix()}?mode=ro", uri=True, timeout=15.0)
        acon.row_factory = sqlite3.Row
        try:
            # 3a. User research note thesis_json (user_target_price / user_kill_price)
            if _table_exists(acon, "user_research_note_v1"):
                cols = {
                    str(r[1])
                    for r in acon.execute("PRAGMA table_info(user_research_note_v1)").fetchall()
                }
                if "thesis_json" in cols:
                    nrow = acon.execute(
                        """
                        SELECT thesis_json
                        FROM user_research_note_v1
                        WHERE subject_type = 'stock' AND subject_key IN (?, ?)
                        ORDER BY updated_at DESC
                        LIMIT 1
                        """,
                        (code6, qdc_sym),
                    ).fetchone()
                    if nrow and nrow["thesis_json"]:
                        try:
                            thesis = json.loads(nrow["thesis_json"])
                            if isinstance(thesis, dict):
                                tv = str(thesis.get("target_valuation") or "").strip()
                                kc = str(thesis.get("kill_criteria") or "").strip()
                                if tv:
                                    price_anchors["user_target_excerpt"] = tv[:120]
                                    price_anchors["user_target_price"] = _extract_explicit_price(tv)
                                if kc:
                                    price_anchors["user_kill_excerpt"] = kc[:120]
                                    price_anchors["user_kill_price"] = _extract_explicit_price(kc)
                                sources.append("serendipity_app.sqlite:user_research_note_v1 (?mode=ro)")
                        except Exception:
                            pass

            # 3b. Personal research hypotheses & T+5/10/20 realized returns
            if _table_exists(acon, "research_event_v2") and _table_exists(acon, "research_basket_v2"):
                hrows = acon.execute(
                    """
                    SELECT
                        e.research_event_id,
                        e.event_type,
                        e.user_note,
                        b.entry_trade_date,
                        b.entry_price
                    FROM research_basket_v2 b
                    INNER JOIN research_event_v2 e ON e.research_event_id = b.research_event_id
                    WHERE b.stock_code IN (?, ?, ?)
                      AND b.entry_trade_date >= ?
                      AND b.entry_trade_date <= ?
                    ORDER BY b.entry_trade_date ASC
                    """,
                    (code6, qdc_sym, ts_code, eff_start, pit_end),
                ).fetchall()
                if hrows:
                    sources.append("serendipity_app.sqlite:research_event_v2 (?mode=ro)")
                    event_ids = [str(r["research_event_id"]) for r in hrows]
                    ret_map: dict[str, dict[int, float | None]] = {}
                    if _table_exists(acon, "research_basket_return_v2"):
                        ph = ",".join("?" for _ in event_ids)
                        for rr in acon.execute(
                            f"""
                            SELECT research_event_id, horizon_days, basket_return_pct
                            FROM research_basket_return_v2
                            WHERE research_event_id IN ({ph}) AND horizon_days IN (5, 10, 20)
                            ORDER BY calc_date ASC
                            """,
                            event_ids,
                        ).fetchall():
                            ret_map.setdefault(str(rr["research_event_id"]), {})[
                                int(rr["horizon_days"])
                            ] = _clean_float(rr["basket_return_pct"], 2)

                    for r in hrows:
                        eid = str(r["research_event_id"])
                        hrets = ret_map.get(eid) or {}
                        ret_parts = []
                        for h_d in (5, 10, 20):
                            rv = hrets.get(h_d)
                            if rv is not None:
                                ret_parts.append(f"T+{h_d}: {rv:+.2f}%")
                        note_str = str(r["user_note"] or "").strip()
                        title_str = note_str[:36] if note_str else f"研究假设建档 ({r['event_type']})"
                        detail_parts = []
                        if r["entry_price"] is not None:
                            detail_parts.append(f"建档价 {float(r['entry_price']):.2f}")
                        if ret_parts:
                            detail_parts.append(" / ".join(ret_parts))
                        events.append(
                            {
                                "date": str(r["entry_trade_date"])[:10],
                                "category": "hypothesis",
                                "badge": "假设",
                                "title": title_str,
                                "detail": " · ".join(detail_parts) if detail_parts else "已建档研究假设",
                                "tone": "accent",
                                "meta": {
                                    "research_event_id": eid,
                                    "entry_price": _clean_float(r["entry_price"], 2),
                                    "t5_return_pct": hrets.get(5),
                                    "t10_return_pct": hrets.get(10),
                                    "t20_return_pct": hrets.get(20),
                                },
                            }
                        )
        finally:
            acon.close()

    events.sort(key=lambda e: (str(e["date"]), str(e["category"])))

    return {
        "symbol": qdc_sym,
        "code6": code6,
        "asset_type": resolved_type,
        "start_date": eff_start,
        "end_date": eff_end,
        "as_of_date": clean_as_of,
        "price_anchors": price_anchors,
        "events": events,
        "range_flow_series": range_flow_series,
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
            "pit_policy": "adr01_ann_date_le_as_of",
            "missing_policy": "adr02_null_no_zero_fill",
            "sources": list(dict.fromkeys(sources)),
        },
    }
