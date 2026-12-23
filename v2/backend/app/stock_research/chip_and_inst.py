"""Chip Supply Risk Clearance & Institutional Dark-Line Resonance Engine (Package E2 · Module C).

Design & Glass-Box Guarantees:
- Zero new database disk usage: DuckDB zero-copy read-only queries over `D:\\数据\\QDCData`.
- Strict Point-in-Time (PIT) anti-lookahead filtering:
  * `cn_restricted_release/share_float`: `ann_date <= as_of_date AND float_date > as_of_date`
  * `cn_holder_num`: `shareholder_cnt_ann_date <= as_of_date`
  * `cn_top_holders/free_top10`: `announce_date <= as_of_date`
  * `cn_equity_events`: `ann_date <= as_of_date`
  * `cn_governance/stk_surv`: `surv_date <= as_of_date`
  * `cn_governance/broker_recommend`: `month <= YYYYMM(as_of_date)`
- Zero black-box scores: presents raw itemized schedules, objective ratios, and explicit
  quarterly reporting lag notices.
- `writes_performed=False`, `llm_calls=0`.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
from typing import Any, Sequence

import duckdb

from app.platform_data.sync_engine import default_qdc_root

_CODE6_RE = re.compile(r"(\d{6})")


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _normalize_symbol_pair(raw: str) -> tuple[str, str]:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    if not m:
        raise ValueError(f"Invalid A-share symbol: {raw!r}")
    code6 = m.group(1)
    if ".SH" in text or ".XSHG" in text:
        ts_code = f"{code6}.SH"
    elif ".SZ" in text or ".XSHE" in text:
        ts_code = f"{code6}.SZ"
    elif ".BJ" in text or ".XBSE" in text:
        ts_code = f"{code6}.BJ"
    elif code6.startswith(("6", "9")):
        ts_code = f"{code6}.SH"
    elif code6.startswith(("4", "8")):
        ts_code = f"{code6}.BJ"
    else:
        ts_code = f"{code6}.SZ"
    return code6, ts_code


def _resolve_as_of(as_of_date: str | None) -> str:
    if as_of_date and str(as_of_date).strip():
        cleaned = str(as_of_date).strip()[:10]
        date.fromisoformat(cleaned)
        return cleaned
    return datetime.now(timezone.utc).date().isoformat()


def _parquet_files(qdc_root: Path, dataset: str) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    return [p.as_posix() for p in sorted(ds_dir.rglob("*.parquet"))]


def _parquet_files_since_year(qdc_root: Path, dataset: str, min_year: int) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    out: list[str] = []
    for p in sorted(ds_dir.rglob("*.parquet")):
        stem = p.stem
        if stem == "all" or not stem[:4].isdigit():
            out.append(p.as_posix())
        elif int(stem[:4]) >= min_year:
            out.append(p.as_posix())
    return out


def _prev_ym(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[4:6])
    if m == 1:
        return f"{y - 1:04d}12"
    return f"{y:04d}{m - 1:02d}"


def get_stock_chip_and_inst_intel(
    symbol: str,
    *,
    as_of_date: str | None = None,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only single-stock chip supply & institutional dark-line intelligence (strict PIT)."""
    code6, ts_code = _normalize_symbol_pair(symbol)
    as_of = _resolve_as_of(as_of_date)
    as_of_dt = date.fromisoformat(as_of)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    d30 = (as_of_dt + timedelta(days=30)).isoformat()
    d90 = (as_of_dt + timedelta(days=90)).isoformat()
    d180 = (as_of_dt + timedelta(days=180)).isoformat()
    past_30d = (as_of_dt - timedelta(days=30)).isoformat()
    past_180d = (as_of_dt - timedelta(days=180)).isoformat()
    past_365d = (as_of_dt - timedelta(days=365)).isoformat()
    target_ym = f"{as_of_dt.year:04d}{as_of_dt.month:02d}"

    con = duckdb.connect()
    try:
        # 1. Future restricted share unlocks (strict PIT: ann_date <= as_of AND float_date > as_of)
        unlock_items: list[dict[str, Any]] = []
        unlock_summary = {
            "ratio_30d_pct": 0.0,
            "share_30d": 0.0,
            "count_30d": 0,
            "ratio_90d_pct": 0.0,
            "share_90d": 0.0,
            "count_90d": 0,
            "ratio_180d_pct": 0.0,
            "share_180d": 0.0,
            "count_180d": 0,
            "by_share_type": [],
        }
        sf_files = _parquet_files(root, "cn_restricted_release/share_float")
        if sf_files:
            rows = con.execute(
                """
                WITH dedup AS (
                    SELECT
                        substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                        substr(CAST(float_date AS VARCHAR), 1, 10) AS flt_d,
                        COALESCE(CAST(holder_name AS VARCHAR), '--') AS holder_name,
                        COALESCE(CAST(share_type AS VARCHAR), '其他限售') AS share_type,
                        MAX(substr(CAST(ann_date AS VARCHAR), 1, 10)) AS ann_d,
                        MAX(CAST(float_share AS DOUBLE)) AS flt_share,
                        MAX(CAST(float_ratio AS DOUBLE)) AS flt_ratio
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = $code6
                      AND ann_date IS NOT NULL
                      AND float_date IS NOT NULL
                      AND CAST(float_ratio AS DOUBLE) > 0
                      AND CAST(float_ratio AS DOUBLE) <= 100.0
                      AND substr(CAST(ann_date AS VARCHAR), 1, 10) <= $as_of
                      AND substr(CAST(float_date AS VARCHAR), 1, 10) > $as_of
                    GROUP BY 1, 2, 3, 4
                )
                SELECT ann_d, flt_d, flt_share, flt_ratio, holder_name, share_type
                FROM dedup
                ORDER BY flt_d ASC, flt_ratio DESC
                """,
                {"files": sf_files, "code6": code6, "as_of": as_of},
            ).fetchall()
            type_agg: dict[str, dict[str, Any]] = {}
            for ann_d, flt_d, flt_share, flt_ratio, holder, stype in rows:
                fd_s = str(flt_d)[:10]
                ad_s = str(ann_d)[:10]
                ratio = float(flt_ratio) if flt_ratio is not None and math.isfinite(float(flt_ratio)) else 0.0
                shares = float(flt_share) if flt_share is not None and math.isfinite(float(flt_share)) else 0.0
                days_left = (date.fromisoformat(fd_s) - as_of_dt).days
                st_label = str(stype or "其他限售")
                if fd_s <= d30:
                    unlock_summary["ratio_30d_pct"] += ratio
                    unlock_summary["share_30d"] += shares
                    unlock_summary["count_30d"] += 1
                if fd_s <= d90:
                    unlock_summary["ratio_90d_pct"] += ratio
                    unlock_summary["share_90d"] += shares
                    unlock_summary["count_90d"] += 1
                if fd_s <= d180:
                    unlock_summary["ratio_180d_pct"] += ratio
                    unlock_summary["share_180d"] += shares
                    unlock_summary["count_180d"] += 1
                    bucket = type_agg.setdefault(st_label, {"share_type": st_label, "ratio_180d_pct": 0.0, "count": 0})
                    bucket["ratio_180d_pct"] += ratio
                    bucket["count"] += 1
                if len(unlock_items) < 40:
                    unlock_items.append(
                        {
                            "float_date": fd_s,
                            "ann_date": ad_s,
                            "days_to_float": days_left,
                            "holder_name": str(holder or "--"),
                            "share_type": st_label,
                            "float_share": _clean_float(shares, 2),
                            "float_ratio_pct": _clean_float(ratio, 4),
                        }
                    )
            for k in ("ratio_30d_pct", "ratio_90d_pct", "ratio_180d_pct"):
                unlock_summary[k] = round(float(unlock_summary[k]), 4)
            for k in ("share_30d", "share_90d", "share_180d"):
                unlock_summary[k] = round(float(unlock_summary[k]), 2)
            unlock_summary["by_share_type"] = sorted(
                [
                    {
                        "share_type": b["share_type"],
                        "ratio_180d_pct": round(b["ratio_180d_pct"], 4),
                        "count": b["count"],
                    }
                    for b in type_agg.values()
                ],
                key=lambda x: x["ratio_180d_pct"],
                reverse=True,
            )

        # 2. Recent 20-trading-day (~30 calendar day) Block Trades
        block_items: list[dict[str, Any]] = []
        block_summary: dict[str, Any] = {
            "trade_count": 0,
            "total_amount_wan": 0.0,
            "weighted_discount_rate_pct": None,
            "cum_float_mcap_ratio_pct": 0.0,
        }
        bt_files = _parquet_files_since_year(root, "cn_block_trade", as_of_dt.year - 1)
        if bt_files:
            rows = con.execute(
                """
                SELECT
                    substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                    CAST(close AS DOUBLE) AS close_px,
                    CAST(trade_price AS DOUBLE) AS trade_px,
                    CAST(discount_rate AS DOUBLE) AS disc,
                    CAST(trade_count AS BIGINT) AS cnt,
                    CAST(volume AS DOUBLE) AS vol,
                    CAST(amount AS DOUBLE) AS amt,
                    CAST(turnover_to_circulating_market_cap AS DOUBLE) AS mcap_ratio
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                  AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $as_of
                  AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $past_30d
                ORDER BY td DESC
                LIMIT 30
                """,
                {"files": bt_files, "code6": code6, "as_of": as_of, "past_30d": past_30d},
            ).fetchall()
            w_disc_num = 0.0
            w_disc_den = 0.0
            for td, cpx, tpx, disc, cnt, vol, amt, mratio in rows:
                amt_v = float(amt) if amt is not None and math.isfinite(float(amt)) else 0.0
                # QDC `cn_block_trade.discount_rate` is a decimal fraction (e.g. -0.1590 = -15.90%)
                disc_pct = (
                    float(disc) * 100.0
                    if disc is not None and math.isfinite(float(disc))
                    else None
                )
                mr_v = float(mratio) if mratio is not None and math.isfinite(float(mratio)) else 0.0
                block_summary["trade_count"] += int(cnt or 1)
                block_summary["total_amount_wan"] += amt_v
                block_summary["cum_float_mcap_ratio_pct"] += mr_v
                if disc_pct is not None and amt_v > 0:
                    w_disc_num += disc_pct * amt_v
                    w_disc_den += amt_v
                block_items.append(
                    {
                        "trade_date": str(td),
                        "close": _clean_float(cpx, 3),
                        "trade_price": _clean_float(tpx, 3),
                        "discount_rate_pct": _clean_float(disc_pct, 2),
                        "trade_count": int(cnt or 1),
                        "volume_wan_shares": _clean_float(vol, 2),
                        "amount_wan": _clean_float(amt_v, 2),
                        "float_mcap_ratio_pct": _clean_float(mr_v, 4),
                    }
                )
            block_summary["total_amount_wan"] = round(block_summary["total_amount_wan"], 2)
            block_summary["cum_float_mcap_ratio_pct"] = round(block_summary["cum_float_mcap_ratio_pct"], 4)
            if w_disc_den > 0:
                block_summary["weighted_discount_rate_pct"] = round(w_disc_num / w_disc_den, 2)

        # 3. Recent Major Shareholder Increases/Decreases (strict PIT: ann_date <= as_of)
        # Read ONLY `stk_holdertrade` so `repurchase`/`pledge`/`buyback` rows are never misclassified as reductions
        equity_events: list[dict[str, Any]] = []
        eq_files = _parquet_files(root, "cn_equity_events/stk_holdertrade")
        if eq_files:
            rows = con.execute(
                """
                SELECT
                    substr(CAST(ann_date AS VARCHAR), 1, 10) AS ad,
                    CAST(holder_name AS VARCHAR) AS hname,
                    CAST(holder_type AS VARCHAR) AS htype,
                    UPPER(CAST(in_de AS VARCHAR)) AS in_de,
                    CAST(change_vol AS DOUBLE) AS cvol,
                    CAST(change_ratio AS DOUBLE) AS cratio,
                    CAST(avg_price AS DOUBLE) AS avg_px
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = $code6
                  AND ann_date IS NOT NULL
                  AND in_de IS NOT NULL
                  AND UPPER(CAST(in_de AS VARCHAR)) IN ('IN', 'DE')
                  AND substr(CAST(ann_date AS VARCHAR), 1, 10) <= $as_of
                  AND substr(CAST(ann_date AS VARCHAR), 1, 10) >= $past_180d
                ORDER BY ad DESC
                LIMIT 20
                """,
                {"files": eq_files, "code6": code6, "as_of": as_of, "past_180d": past_180d},
            ).fetchall()
            for ad, hname, htype, inde, cvol, cratio, avg_px in rows:
                equity_events.append(
                    {
                        "ann_date": str(ad),
                        "holder_name": str(hname or "--"),
                        "holder_type": str(htype or "--"),
                        "direction": "增持" if str(inde or "").upper() == "IN" else "减持",
                        "change_vol": _clean_float(cvol, 2),
                        "change_ratio_pct": _clean_float(cratio, 4),
                        "avg_price": _clean_float(avg_px, 3),
                    }
                )

        # 4. Shareholder Count Trend (strict PIT: shareholder_cnt_ann_date <= as_of)
        holder_periods: list[dict[str, Any]] = []
        hn_files = _parquet_files_since_year(root, "cn_holder_num", as_of_dt.year - 3)
        if hn_files:
            rows = con.execute(
                """
                SELECT
                    substr(CAST(report_date AS VARCHAR), 1, 10) AS rdate,
                    substr(CAST(shareholder_cnt_ann_date AS VARCHAR), 1, 10) AS adate,
                    CAST(shareholder_cnt_current AS DOUBLE) AS cnt,
                    CAST(shareholder_cnt_change_ratio AS DOUBLE) AS chg_ratio,
                    CAST(avg_holdings_market_value AS DOUBLE) AS avg_mv,
                    CAST(avg_holdings_shares AS DOUBLE) AS avg_sh
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                  AND shareholder_cnt_ann_date IS NOT NULL
                  AND trim(CAST(shareholder_cnt_ann_date AS VARCHAR)) <> ''
                  AND substr(CAST(shareholder_cnt_ann_date AS VARCHAR), 1, 10) <= $as_of
                ORDER BY rdate DESC
                LIMIT 6
                """,
                {"files": hn_files, "code6": code6, "as_of": as_of},
            ).fetchall()
            # Deduplicate by report_date and order chronologically ASC
            seen_rd: set[str] = set()
            ordered_rows = []
            for r in rows:
                rd = str(r[0])
                if rd not in seen_rd:
                    seen_rd.add(rd)
                    ordered_rows.append(r)
            ordered_rows.reverse()
            for rdate, adate, cnt, chg_ratio, avg_mv, avg_sh in ordered_rows:
                holder_periods.append(
                    {
                        "report_date": str(rdate),
                        "ann_date": str(adate),
                        "holder_count": int(round(float(cnt))) if cnt is not None else None,
                        "change_ratio_pct": _clean_float(chg_ratio, 2),
                        "avg_holdings_market_value": _clean_float(avg_mv, 2),
                        "avg_holdings_shares": _clean_float(avg_sh, 2),
                    }
                )
        consec_dec = 0
        for item in reversed(holder_periods):
            cr = item.get("change_ratio_pct")
            if cr is not None and cr < 0:
                consec_dec += 1
            else:
                break

        # 5. Institutional Surveys (strict PIT: surv_date <= as_of)
        survey_items: list[dict[str, Any]] = []
        survey_summary: dict[str, Any] = {
            "recent_30d_count": 0,
            "past_12m_total_count": 0,
            "past_12m_monthly_avg": 0.0,
            "surv_surge_ratio": None,
            "org_type_breakdown": [],
        }
        surv_files = _parquet_files_since_year(root, "cn_governance/stk_surv", as_of_dt.year - 2)
        if surv_files:
            rows = con.execute(
                """
                SELECT
                    substr(CAST(surv_date AS VARCHAR), 1, 10) AS sd,
                    CAST(rece_org AS VARCHAR) AS org,
                    CAST(org_type AS VARCHAR) AS otype,
                    CAST(rece_mode AS VARCHAR) AS rmode,
                    CAST(rece_place AS VARCHAR) AS rplace
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = $code6
                  AND surv_date IS NOT NULL
                  AND substr(CAST(surv_date AS VARCHAR), 1, 10) <= $as_of
                  AND substr(CAST(surv_date AS VARCHAR), 1, 10) > $past_365d
                ORDER BY sd DESC
                """,
                {"files": surv_files, "code6": code6, "as_of": as_of, "past_365d": past_365d},
            ).fetchall()
            past_12m_total = len(rows)
            recent_30d_rows = [r for r in rows if str(r[0]) > past_30d]
            recent_30d_cnt = len(recent_30d_rows)
            monthly_avg = round(past_12m_total / 12.0, 2)
            surge_ratio = round(recent_30d_cnt / monthly_avg, 2) if monthly_avg > 0 else None

            org_counts: dict[str, int] = {}
            for r in recent_30d_rows:
                ot = str(r[2] or "其他机构").strip()
                if ot in ("", "--", "None"):
                    ot = "其他机构"
                org_counts[ot] = org_counts.get(ot, 0) + 1

            survey_summary = {
                "recent_30d_count": recent_30d_cnt,
                "past_12m_total_count": past_12m_total,
                "past_12m_monthly_avg": monthly_avg,
                "surv_surge_ratio": surge_ratio,
                "org_type_breakdown": sorted(
                    [{"org_type": k, "count": v} for k, v in org_counts.items()],
                    key=lambda x: x["count"],
                    reverse=True,
                ),
            }
            for sd, org, otype, rmode, rplace in rows[:40]:
                survey_items.append(
                    {
                        "surv_date": str(sd),
                        "rece_org": str(org or "--"),
                        "org_type": str(otype or "--"),
                        "rece_mode": str(rmode or "--"),
                        "rece_place": str(rplace or "--"),
                    }
                )

        # 6. Broker Monthly Top Picks (strict PIT: month <= target_ym)
        broker_summary: dict[str, Any] = {
            "target_month": target_ym,
            "current_month_broker_count": 0,
            "current_month_brokers": [],
            "consecutive_months": 0,
            "crowding_label": "本月未入选",
            "recent_months": [],
        }
        br_files = _parquet_files(root, "cn_governance/broker_recommend")
        if br_files:
            rows = con.execute(
                """
                SELECT CAST(month AS VARCHAR) AS ym, CAST(broker AS VARCHAR) AS broker
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = $code6
                  AND CAST(month AS VARCHAR) <= $target_ym
                ORDER BY ym DESC, broker ASC
                """,
                {"files": br_files, "code6": code6, "target_ym": target_ym},
            ).fetchall()
            by_ym: dict[str, list[str]] = {}
            for ym, broker in rows:
                ym_s = str(ym)[:6]
                b_s = str(broker or "").strip()
                if b_s:
                    lst = by_ym.setdefault(ym_s, [])
                    if b_s not in lst:
                        lst.append(b_s)
            cur_brokers = by_ym.get(target_ym, [])
            consec_months = 0
            cursor_ym = target_ym
            while cursor_ym in by_ym and len(by_ym[cursor_ym]) > 0:
                consec_months += 1
                cursor_ym = _prev_ym(cursor_ym)
            cur_cnt = len(cur_brokers)
            if cur_cnt >= 2 and consec_months == 1:
                crowding = "新晋共识"
            elif cur_cnt >= 1 and consec_months >= 2:
                crowding = "连推关注"
            elif cur_cnt == 1:
                crowding = "单家推荐"
            else:
                crowding = "本月未入选"
            recent_months = [
                {"month": ym, "broker_count": len(blist), "brokers": blist}
                for ym, blist in sorted(by_ym.items(), reverse=True)[:6]
            ]
            broker_summary = {
                "target_month": target_ym,
                "current_month_broker_count": cur_cnt,
                "current_month_brokers": cur_brokers,
                "consecutive_months": consec_months,
                "crowding_label": crowding,
                "recent_months": recent_months,
            }

        # 7. Quarterly Institutional Holdings Reference (explicit lag disclosure)
        fund_latest: dict[str, Any] | None = None
        fh_files = _parquet_files(root, "cn_fund_holdings/stock_fund_summary")
        if fh_files:
            row = con.execute(
                """
                SELECT
                    substr(CAST(report_period AS VARCHAR), 1, 10) AS rp,
                    CAST(fund_holder_count AS BIGINT),
                    CAST(holding_shares AS BIGINT),
                    CAST(holding_market_cap AS DOUBLE),
                    CAST(share_change AS VARCHAR),
                    CAST(share_change_ratio AS DOUBLE)
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                  AND substr(CAST(report_period AS VARCHAR), 1, 10) <= $as_of
                ORDER BY rp DESC
                LIMIT 1
                """,
                {"files": fh_files, "code6": code6, "as_of": as_of},
            ).fetchone()
            if row:
                fund_latest = {
                    "report_period": str(row[0]),
                    "fund_holder_count": int(row[1]) if row[1] is not None else None,
                    "holding_shares": int(row[2]) if row[2] is not None else None,
                    "holding_market_cap": _clean_float(row[3], 2),
                    "share_change": str(row[4] or "--"),
                    "share_change_ratio_pct": _clean_float(row[5], 2),
                }

        top10_holders: list[dict[str, Any]] = []
        top10_meta: dict[str, Any] = {"report_period": None, "announce_date": None}
        th_files = _parquet_files(root, "cn_top_holders/free_top10")
        if th_files:
            meta_row = con.execute(
                """
                SELECT
                    CAST(report_period AS VARCHAR) AS rp,
                    MAX(substr(CAST(announce_date AS VARCHAR), 1, 10)) AS ad
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                  AND announce_date IS NOT NULL
                  AND substr(CAST(announce_date AS VARCHAR), 1, 10) <= $as_of
                GROUP BY 1
                ORDER BY 1 DESC
                LIMIT 1
                """,
                {"files": th_files, "code6": code6, "as_of": as_of},
            ).fetchone()
            if meta_row:
                top10_meta = {"report_period": str(meta_row[0]), "announce_date": str(meta_row[1])}
                t_rows = con.execute(
                    """
                    SELECT
                        CAST(shareholder_name AS VARCHAR),
                        CAST(shareholder_type AS VARCHAR),
                        CAST(end_holding_qty AS BIGINT),
                        CAST(end_holding_change AS VARCHAR),
                        CAST(end_holding_qty_change_ratio AS DOUBLE),
                        CAST(end_holding_market_cap AS DOUBLE)
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                      AND CAST(report_period AS VARCHAR) = $rp
                      AND substr(CAST(announce_date AS VARCHAR), 1, 10) <= $as_of
                    ORDER BY seq_no ASC
                    LIMIT 10
                    """,
                    {"files": th_files, "code6": code6, "rp": str(meta_row[0]), "as_of": as_of},
                ).fetchall()
                for sname, stype, qty, chg, chg_r, mv in t_rows:
                    top10_holders.append(
                        {
                            "shareholder_name": str(sname or "--"),
                            "shareholder_type": str(stype or "--"),
                            "end_holding_qty": int(qty) if qty is not None else None,
                            "end_holding_change": str(chg or "--"),
                            "change_ratio_pct": _clean_float(chg_r, 2),
                            "market_cap": _clean_float(mv, 2),
                        }
                    )
    finally:
        con.close()

    formula = (
        "未来N日解禁占比 = Σ(float_ratio | ann_date ≤ as_of ∧ as_of < float_date ≤ as_of+N)；"
        "大宗加权折价率 = Σ(discount_rate × amount) / Σ(amount)；"
        "调研飙升倍数 = 近30日调研家次 / (近12个月调研总数 / 12)"
    )
    substitution = (
        f"截至 {as_of}：未来30/90/180日解禁占比 = {unlock_summary['ratio_30d_pct']}% / "
        f"{unlock_summary['ratio_90d_pct']}% / {unlock_summary['ratio_180d_pct']}%；"
        f"近30日大宗 {block_summary['trade_count']} 笔（总额 {block_summary['total_amount_wan']} 万元，"
        f"加权折价 {block_summary['weighted_discount_rate_pct'] if block_summary['weighted_discount_rate_pct'] is not None else '无'}%）；"
        f"近30日机构调研 {survey_summary['recent_30d_count']} 家次 / 月均 {survey_summary['past_12m_monthly_avg']} 家次"
        f"（倍数 {survey_summary['surv_surge_ratio'] if survey_summary['surv_surge_ratio'] is not None else 'N/A'}x）；"
        f"{target_ym} 券商金股推荐 {broker_summary['current_month_broker_count']} 家（{broker_summary['crowding_label']}）"
    )

    return {
        "symbol": ts_code,
        "code6": code6,
        "as_of_date": as_of,
        "unlocks": {
            "summary": unlock_summary,
            "items": unlock_items,
        },
        "block_trades": {
            "summary": block_summary,
            "items": block_items,
        },
        "equity_events": equity_events,
        "holder_num": {
            "periods": holder_periods,
            "latest_change_ratio_pct": holder_periods[-1]["change_ratio_pct"] if holder_periods else None,
            "consecutive_decrease_periods": consec_dec,
        },
        "surveys": {
            "summary": survey_summary,
            "items": survey_items,
        },
        "broker_recommend": broker_summary,
        "quarterly_holdings": {
            "quarterly_lag_notice": "季报基金汇总与前十大流通股东存在 1–4 个月披露滞后，仅供底仓结构参考，绝不代表当日实时持仓。",
            "fund_summary": fund_latest,
            "free_top10_meta": top10_meta,
            "free_top10": top10_holders,
        },
        "glassbox": {
            "formula": formula,
            "substitution": substitution,
            "lineage": {
                "datasets": [
                    "cn_restricted_release/share_float",
                    "cn_block_trade",
                    "cn_equity_events/stk_holdertrade",
                    "cn_holder_num",
                    "cn_governance/stk_surv",
                    "cn_governance/broker_recommend",
                    "cn_fund_holdings/stock_fund_summary",
                    "cn_top_holders/free_top10",
                ],
                "as_of_date": as_of,
                "availability_note": "所有解禁/股东户数/前十大流通股东均严格按公告日(ann_date/shareholder_cnt_ann_date/announce_date) <= 基准日执行 PIT 过滤；季报持仓已显式标注滞后。",
                "limitations": [
                    "大宗交易与解禁仅反映供给侧事实，不代表必然减持或必然下跌。",
                    "机构调研频次与券商金股家数存在行业周期偏差，已完整列出机构与券商原名供独立核查。",
                ],
            },
        },
        "writes_performed": False,
        "llm_calls": 0,
    }


def get_market_chip_inst_radars(
    *,
    trade_date: str | None = None,
    limit: int = 30,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only market-wide 3-list radar (strict PIT): Broker New Consensus, Survey Surge, 30D Unlock Warning."""
    as_of = _resolve_as_of(trade_date)
    as_of_dt = date.fromisoformat(as_of)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    d30 = (as_of_dt + timedelta(days=30)).isoformat()
    past_30d = (as_of_dt - timedelta(days=30)).isoformat()
    past_365d = (as_of_dt - timedelta(days=365)).isoformat()
    target_ym = f"{as_of_dt.year:04d}{as_of_dt.month:02d}"

    broker_consensus: list[dict[str, Any]] = []
    broker_effective_month: str | None = None
    survey_surge: list[dict[str, Any]] = []
    unlock_warnings: list[dict[str, Any]] = []

    con = duckdb.connect()
    try:
        # 1. Broker New Consensus Top N
        br_files = _parquet_files(root, "cn_governance/broker_recommend")
        if br_files:
            eff_row = con.execute(
                """
                SELECT MAX(CAST(month AS VARCHAR))
                FROM read_parquet($files, union_by_name=true)
                WHERE CAST(month AS VARCHAR) <= $target_ym
                """,
                {"files": br_files, "target_ym": target_ym},
            ).fetchone()
            eff_ym = str(eff_row[0])[:6] if eff_row and eff_row[0] else None
            broker_effective_month = eff_ym
            if eff_ym:
                prev_ym = _prev_ym(eff_ym)
                rows = con.execute(
                    """
                    WITH cur AS (
                        SELECT
                            substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                            MAX(CAST(ts_code AS VARCHAR)) AS ts_code,
                            MAX(CAST(name AS VARCHAR)) AS name,
                            COUNT(DISTINCT CAST(broker AS VARCHAR)) AS cur_cnt,
                            LIST(DISTINCT CAST(broker AS VARCHAR)) AS brokers
                        FROM read_parquet($files, union_by_name=true)
                        WHERE CAST(month AS VARCHAR) = $eff_ym
                        GROUP BY 1
                    ),
                    prv AS (
                        SELECT
                            substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                            COUNT(DISTINCT CAST(broker AS VARCHAR)) AS prev_cnt
                        FROM read_parquet($files, union_by_name=true)
                        WHERE CAST(month AS VARCHAR) = $prev_ym
                        GROUP BY 1
                    )
                    SELECT
                        c.code6, c.ts_code, c.name, c.cur_cnt,
                        COALESCE(p.prev_cnt, 0) AS prev_cnt,
                        c.brokers
                    FROM cur c
                    LEFT JOIN prv p ON c.code6 = p.code6
                    WHERE c.cur_cnt >= 2
                    ORDER BY (CASE WHEN COALESCE(p.prev_cnt, 0) = 0 THEN 1 ELSE 0 END) DESC,
                             c.cur_cnt DESC, c.code6 ASC
                    LIMIT $lim
                    """,
                    {"files": br_files, "eff_ym": eff_ym, "prev_ym": prev_ym, "lim": int(limit)},
                ).fetchall()
                for code6, ts_code, name, cur_cnt, prev_cnt, brokers in rows:
                    broker_consensus.append(
                        {
                            "code6": str(code6),
                            "symbol": str(ts_code),
                            "name": str(name or code6),
                            "month": eff_ym,
                            "broker_count": int(cur_cnt),
                            "prev_month_broker_count": int(prev_cnt),
                            "is_new_consensus": int(prev_cnt) == 0,
                            "brokers": sorted(str(b) for b in (brokers or []) if b),
                        }
                    )

        # 2. Institutional Survey Surge Top N (recent 30d vs 12m monthly avg)
        surv_files = _parquet_files_since_year(root, "cn_governance/stk_surv", as_of_dt.year - 2)
        if surv_files:
            rows = con.execute(
                """
                WITH base AS (
                    SELECT
                        substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                        CAST(ts_code AS VARCHAR) AS ts_code,
                        CAST(name AS VARCHAR) AS name,
                        substr(CAST(surv_date AS VARCHAR), 1, 10) AS sd,
                        CAST(rece_org AS VARCHAR) AS org
                    FROM read_parquet($files, union_by_name=true)
                    WHERE surv_date IS NOT NULL
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) <= $as_of
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) > $past_365d
                )
                SELECT
                    code6,
                    MAX(ts_code) AS ts_code,
                    MAX(name) AS name,
                    SUM(CASE WHEN sd > $past_30d THEN 1 ELSE 0 END) AS recent_30d,
                    COUNT(*) AS total_12m,
                    MAX(sd) AS latest_surv_date
                FROM base
                GROUP BY 1
                HAVING SUM(CASE WHEN sd > $past_30d THEN 1 ELSE 0 END) >= 3
                ORDER BY (CAST(SUM(CASE WHEN sd > $past_30d THEN 1 ELSE 0 END) AS DOUBLE) / (CAST(COUNT(*) AS DOUBLE) / 12.0)) DESC,
                         recent_30d DESC
                LIMIT $lim
                """,
                {
                    "files": surv_files,
                    "as_of": as_of,
                    "past_30d": past_30d,
                    "past_365d": past_365d,
                    "lim": int(limit),
                },
            ).fetchall()
            for code6, ts_code, name, r30, t12, ldate in rows:
                m_avg = round(float(t12) / 12.0, 2)
                surge = round(float(r30) / m_avg, 2) if m_avg > 0 else None
                survey_surge.append(
                    {
                        "code6": str(code6),
                        "symbol": str(ts_code),
                        "name": str(name or code6),
                        "recent_30d_count": int(r30),
                        "past_12m_monthly_avg": m_avg,
                        "surv_surge_ratio": surge,
                        "latest_surv_date": str(ldate),
                    }
                )

        # 3. Future 30D High-Ratio Unlock Warning (float_ratio >= 3%, strict PIT ann_date <= as_of)
        sf_files = _parquet_files(root, "cn_restricted_release/share_float")
        if sf_files:
            rows = con.execute(
                """
                WITH dedup AS (
                    SELECT
                        substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                        MAX(CAST(ts_code AS VARCHAR)) AS ts_code,
                        substr(CAST(float_date AS VARCHAR), 1, 10) AS flt_d,
                        COALESCE(CAST(holder_name AS VARCHAR), '--') AS holder_name,
                        COALESCE(CAST(share_type AS VARCHAR), '其他限售') AS share_type,
                        MAX(CAST(float_ratio AS DOUBLE)) AS flt_ratio,
                        MAX(CAST(float_share AS DOUBLE)) AS flt_share
                    FROM read_parquet($files, union_by_name=true)
                    WHERE ann_date IS NOT NULL
                      AND float_date IS NOT NULL
                      AND CAST(float_ratio AS DOUBLE) > 0
                      AND CAST(float_ratio AS DOUBLE) <= 100.0
                      AND substr(CAST(ann_date AS VARCHAR), 1, 10) <= $as_of
                      AND substr(CAST(float_date AS VARCHAR), 1, 10) > $as_of
                      AND substr(CAST(float_date AS VARCHAR), 1, 10) <= $d30
                    GROUP BY 1, 3, 4, 5
                )
                SELECT
                    code6,
                    MAX(ts_code) AS ts_code,
                    MIN(flt_d) AS next_float_date,
                    LEAST(SUM(flt_ratio), 100.0) AS total_ratio,
                    SUM(flt_share) AS total_share,
                    COUNT(*) AS event_cnt,
                    LIST(DISTINCT share_type) AS stypes
                FROM dedup
                GROUP BY 1
                HAVING SUM(flt_ratio) >= 3.0
                ORDER BY total_ratio DESC
                LIMIT $lim
                """,
                {"files": sf_files, "as_of": as_of, "d30": d30, "lim": int(limit)},
            ).fetchall()
            for code6, ts_code, nfd, tratio, tshare, ecnt, stypes in rows:
                unlock_warnings.append(
                    {
                        "code6": str(code6),
                        "symbol": str(ts_code),
                        "next_float_date": str(nfd),
                        "days_to_float": (date.fromisoformat(str(nfd)) - as_of_dt).days,
                        "total_float_ratio_30d_pct": _clean_float(tratio, 2),
                        "total_float_share_30d": _clean_float(tshare, 2),
                        "event_count": int(ecnt),
                        "share_types": sorted(str(s) for s in (stypes or []) if s),
                    }
                )
    finally:
        con.close()

    return {
        "as_of_date": as_of,
        "broker_effective_month": broker_effective_month,
        "broker_new_consensus": broker_consensus,
        "survey_surge": survey_surge,
        "unlock_warning_30d": unlock_warnings,
        "pit_enforced": True,
        "writes_performed": False,
        "llm_calls": 0,
    }


def filter_intents_by_pit_unlock(
    intents: Sequence[Any],
    *,
    exclude_unlock_30d_ratio_gt: float,
    qdc_root: str | Path | None = None,
) -> tuple[list[Any], dict[str, Any]]:
    """PIT-safe backtest intent filter excluding stocks with > threshold% unlock within next 30 days.

    Strictly checks `ann_date <= intent.trade_day` so future unlock announcements never leak.
    Re-normalizes remaining positive target weights per signal day so total exposure is preserved.
    """
    if not intents:
        return [], {
            "enabled": True,
            "threshold_pct": float(exclude_unlock_30d_ratio_gt),
            "excluded_count": 0,
            "pit_enforced": True,
        }

    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    sf_files = _parquet_files(root, "cn_restricted_release/share_float")
    if not sf_files:
        return list(intents), {
            "enabled": True,
            "threshold_pct": float(exclude_unlock_30d_ratio_gt),
            "excluded_count": 0,
            "pit_enforced": True,
            "note": "share_float_dataset_missing",
        }

    # Gather unique (code6, trade_day) pairs from intents
    code_by_inst: dict[str, str] = {}
    days_needed: set[str] = set()
    for it in intents:
        m = _CODE6_RE.search(str(it.instrument_id))
        if m:
            code_by_inst[str(it.instrument_id)] = m.group(1)
        days_needed.add(str(it.trade_day)[:10])

    codes = sorted(set(code_by_inst.values()))
    if not codes or not days_needed:
        return list(intents), {
            "enabled": True,
            "threshold_pct": float(exclude_unlock_30d_ratio_gt),
            "excluded_count": 0,
            "pit_enforced": True,
        }

    min_day = min(days_needed)
    max_day_plus_30 = (date.fromisoformat(max(days_needed)) + timedelta(days=30)).isoformat()

    con = duckdb.connect()
    try:
        rows = con.execute(
            """
            SELECT
                substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                substr(CAST(ann_date AS VARCHAR), 1, 10) AS ann_d,
                substr(CAST(float_date AS VARCHAR), 1, 10) AS flt_d,
                CAST(float_ratio AS DOUBLE) AS flt_ratio
            FROM read_parquet($files, union_by_name=true)
            WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = ANY($codes)
              AND ann_date IS NOT NULL
              AND float_date IS NOT NULL
              AND CAST(float_ratio AS DOUBLE) > 0
              AND CAST(float_ratio AS DOUBLE) <= 100.0
              AND substr(CAST(float_date AS VARCHAR), 1, 10) > $min_day
              AND substr(CAST(float_date AS VARCHAR), 1, 10) <= $max_d30
            """,
            {"files": sf_files, "codes": codes, "min_day": min_day, "max_d30": max_day_plus_30},
        ).fetchall()
    finally:
        con.close()

    events_by_code: dict[str, list[tuple[str, str, float]]] = {}
    for c6, ad, fd, ratio in rows:
        if ratio is None or not math.isfinite(float(ratio)):
            continue
        events_by_code.setdefault(str(c6), []).append((str(ad), str(fd), float(ratio)))

    # Filter per day and renormalize target weights
    by_day: dict[str, list[Any]] = {}
    for it in intents:
        by_day.setdefault(str(it.trade_day)[:10], []).append(it)

    kept_all: list[Any] = []
    excluded_count = 0
    threshold = float(exclude_unlock_30d_ratio_gt)

    for td, day_intents in by_day.items():
        d30 = (date.fromisoformat(td) + timedelta(days=30)).isoformat()
        orig_weight_sum = sum(float(it.target_weight or 0.0) for it in day_intents)
        kept_day: list[Any] = []
        for it in day_intents:
            c6 = code_by_inst.get(str(it.instrument_id))
            evs = events_by_code.get(c6 or "", [])
            ratio_30d = sum(
                r for ad, fd, r in evs if ad <= td and td < fd <= d30
            )
            if ratio_30d > threshold:
                excluded_count += 1
            else:
                kept_day.append(it)
        if kept_day and orig_weight_sum > 0:
            kept_sum = sum(float(it.target_weight or 0.0) for it in kept_day)
            if kept_sum > 0 and abs(kept_sum - orig_weight_sum) > 1e-9:
                scale = orig_weight_sum / kept_sum
                kept_day = [
                    it.model_copy(update={"target_weight": float(it.target_weight or 0.0) * scale})
                    if hasattr(it, "model_copy")
                    else it
                    for it in kept_day
                ]
        kept_all.extend(kept_day)

    return kept_all, {
        "enabled": True,
        "threshold_pct": threshold,
        "excluded_count": excluded_count,
        "pit_enforced": True,
    }
