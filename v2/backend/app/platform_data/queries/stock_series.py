from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.platform_data.market_store import DOMAINS, connect_ro
from app.platform_data.queries.common import (
    DOMAIN_LABELS,
    _dedup_latest_by_first_col,
    _effective_factors_for_instrument,
    _latest_pub_id,
    _lookup_factor,
    _resolve_instrument_conn,
    _resolve_store,
    normalize_qdc_index_code,
    resolve_instrument,
    search_instruments,
)
from app.platform_data.queries.financial_and_overseas import get_financial_current
from app.platform_data.queries.watermarks import get_latest_open_trade_day, get_open_trade_days, get_trading_calendar


def get_stock_daily(
    symbol: str,
    start: str,
    end: str,
    *,
    adj_mode: str = "raw",
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")
    if adj_mode not in {"raw", "hfq", "qfq"}:
        raise ValueError("adj_mode must be one of 'raw', 'hfq', 'qfq'")
    conn = connect_ro(_resolve_store(store_path))
    try:
        try:
            inst = _resolve_instrument_conn(conn, symbol)
            instrument_id = inst["instrument_id"]
        except ValueError:
            instrument_id = symbol.strip().upper()

        pub_cap = _latest_pub_id(conn, "stock_daily", publication_id)
        if pub_cap is None:
            return []

        rows = conn.execute(
            """
            SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                   volume_shares, amount_yuan
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM stock_daily
                WHERE instrument_id=? AND trade_day BETWEEN ? AND ? AND publication_id<=?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (instrument_id, start, end, pub_cap),
        ).fetchall()

        factors: list[tuple[str, float]] = []
        qfq_anchor: float | None = None
        if adj_mode in {"hfq", "qfq"}:
            ref_pub = _latest_pub_id(conn, "reference_events", None)
            factors = _effective_factors_for_instrument(conn, instrument_id, end, ref_pub)
            if adj_mode == "qfq" and factors:
                qfq_anchor = _lookup_factor(factors, end)

        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["adj_mode"] = adj_mode
            if adj_mode == "raw":
                item["adj_factor"] = None
                result.append(item)
                continue
            factor = _lookup_factor(factors, item["trade_day"])
            if adj_mode == "hfq":
                mult = factor
            else:
                mult = (factor / qfq_anchor) if (factor is not None and qfq_anchor) else None
            item["adj_factor"] = mult
            for col in ("open", "high", "low", "close"):
                val = item[col]
                item[col] = (val * mult) if (val is not None and mult is not None) else None
            result.append(item)
        return result
    finally:
        conn.close()



def get_stock_qdc_five_domains(
    symbol: str,
    trade_day: str,
    *,
    lookback_days: int = 180,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read all 5 QDC native domains for one stock on ``trade_day`` strictly read-only.

    Returns identity, 180-day raw+hfq daily bars & coverage, valuation, mainflow
    (latest + 5-day window), current financial indicators, and trading risk
    (ST / suspend / limit status) plus per-domain watermarks.
    """
    from datetime import timedelta

    parsed_day = date.fromisoformat(trade_day)
    win_days = max(30, min(int(lookback_days), 1000))
    start_day = (parsed_day - timedelta(days=win_days)).isoformat()
    resolved_path = _resolve_store(store_path)

    conn = connect_ro(resolved_path)
    try:
        inst = _resolve_instrument_conn(conn, symbol)
        iid = inst["instrument_id"]
        exchange = {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}.get(inst["market"], "SSE")

        # Industry
        ind_row = conn.execute(
            """
            SELECT l1_name, l2_name, l3_name, sw_code, snapshot_date
            FROM stock_industry
            WHERE instrument_id=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid,),
        ).fetchone()
        industry = dict(ind_row) if ind_row else None

        # Raw daily bars in [start_day, trade_day]
        daily_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                       volume_shares, amount_yuan
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_daily
                    WHERE instrument_id=? AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (iid, start_day, trade_day),
            ).fetchall()
        ]

        # Adjustment factors up to trade_day
        ref_pub = _latest_pub_id(conn, "reference_events", None)
        factors = _effective_factors_for_instrument(conn, iid, trade_day, ref_pub)
        for bar in daily_rows:
            fac = _lookup_factor(factors, bar["trade_day"])
            bar["hfq_factor"] = fac
            bar["close_hfq"] = (bar["close"] * fac) if (bar["close"] is not None and fac is not None) else None

        # Calendar coverage within [max(start_day, listing_date, stock_daily_min), trade_day]
        daily_min_row = conn.execute("SELECT MIN(trade_day) FROM stock_daily").fetchone()
        global_min_day = str(daily_min_row[0]) if daily_min_row and daily_min_row[0] else start_day
        eff_start = max(start_day, global_min_day)
        if inst.get("listing_date") and str(inst["listing_date"]) > eff_start:
            eff_start = str(inst["listing_date"])

        cal_rows = conn.execute(
            """
            SELECT trade_day, is_open, confirmed
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                FROM trade_calendar
                WHERE exchange=? AND trade_day BETWEEN ? AND ?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (exchange, eff_start, trade_day),
        ).fetchall()
        # Fallback to SSE calendar if BSE calendar absent
        if not cal_rows and exchange != "SSE":
            cal_rows = conn.execute(
                """
                SELECT trade_day, is_open, confirmed
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                    FROM trade_calendar
                    WHERE exchange='SSE' AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (eff_start, trade_day),
            ).fetchall()

        open_days = [str(r["trade_day"]) for r in cal_rows if r["is_open"] == 1]
        unknown_cal_days = [str(r["trade_day"]) for r in cal_rows if r["is_open"] is None or not r["confirmed"]]
        observed_days = {bar["trade_day"] for bar in daily_rows if bar["trade_day"] >= eff_start}
        missing_obs_days = [d for d in open_days if d not in observed_days]
        continuous_through = None
        for d in open_days:
            if d in observed_days:
                continuous_through = d
            else:
                break
        coverage_status = (
            "no_confirmed_open_days"
            if not open_days
            else "calendar_unknown"
            if unknown_cal_days
            else "observed_complete"
            if not missing_obs_days
            else "partial"
        )
        observation_coverage = {
            "status": coverage_status,
            "window_start": eff_start,
            "window_end": trade_day,
            "confirmed_open_day_count": len(open_days),
            "observed_day_count": len(observed_days),
            "continuous_observed_through": continuous_through,
            "missing_observation_days": missing_obs_days[:20],
            "missing_observation_count": len(missing_obs_days),
            "unknown_calendar_days": unknown_cal_days[:20],
        }

        # Domain 2: Valuation on trade_day
        val_row = conn.execute(
            """
            SELECT trade_day, publication_id, close, pe_ttm, pb, ps_ttm,
                   market_cap, circulating_market_cap, total_shares, circulating_shares
            FROM stock_valuation_daily
            WHERE instrument_id=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid, trade_day),
        ).fetchone()
        valuation = dict(val_row) if val_row else None

        # Domain 3: Mainflow (last 5 observed days <= trade_day)
        mf_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT trade_day, publication_id, main_net_amount, main_net_ratio,
                       mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC) AS rn
                    FROM stock_mainflow_daily
                    WHERE instrument_id=? AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day DESC
                LIMIT 5
                """,
                (iid, (parsed_day - timedelta(days=20)).isoformat(), trade_day),
            ).fetchall()
        ]
        mf_today = next((r for r in mf_rows if r["trade_day"] == trade_day), None)

        # Domain 4: Current financial indicators (latest report_period <= trade_day; prefer notice_date <= trade_day)
        fin_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT report_period, publication_id, report_type, notice_date, update_date,
                       currency, listed_at_report_date, sales_gross_margin_pct,
                       sales_net_margin_pct, debt_to_assets_pct,
                       total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, report_period ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_financial_current
                    WHERE instrument_id=? AND report_period<=?
                ) WHERE rn = 1
                ORDER BY report_period DESC
                """,
                (iid, trade_day),
            ).fetchall()
        ]
        eligible_fin = [
            r for r in fin_rows if not r.get("notice_date") or str(r["notice_date"]) <= trade_day
        ]
        latest_fin = eligible_fin[0] if eligible_fin else None

        # Domain 5: Trading risk (ST, suspend, limit status on trade_day)
        susp_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT start_day, resume_day, origin
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_suspend
                    WHERE instrument_id=? AND start_day<=?
                ) WHERE rn = 1 AND (resume_day IS NULL OR resume_day>?)
                """,
                (iid, trade_day, trade_day),
            ).fetchall()
        ]
        st_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT start_day, end_day, origin
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_st
                    WHERE instrument_id=? AND start_day<=?
                ) WHERE rn = 1 AND (end_day IS NULL OR end_day>?)
                """,
                (iid, trade_day, trade_day),
            ).fetchall()
        ]
        lim_row = conn.execute(
            """
            SELECT trade_day, publication_id, trading_state, close_limit_up, close_limit_down,
                   touched_up, touched_down, pct_chg, limit_up_time, board_start_time,
                   limit_up_streak, tag, sector
            FROM stock_limit_status
            WHERE instrument_id=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid, trade_day),
        ).fetchone()
        limit_status = dict(lim_row) if lim_row else None

        # Domain watermarks
        wm_rows = conn.execute(
            """
            SELECT domain, id, source_min_day, source_max_day, published_at
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY domain ORDER BY id DESC) AS rn
                FROM dataset_publication
            ) WHERE rn = 1
            """
        ).fetchall()
        watermarks = {
            str(r["domain"]): {
                "publication_id": int(r["id"]),
                "source_min_day": r["source_min_day"],
                "source_max_day": r["source_max_day"],
                "platform_updated_at": r["published_at"],
            }
            for r in wm_rows
        }

        return {
            "instrument": inst,
            "industry": industry,
            "trade_day": trade_day,
            "daily_bars": daily_rows,
            "observation_coverage": observation_coverage,
            "valuation": valuation,
            "mainflow_today": mf_today,
            "mainflow_recent": mf_rows,
            "financial_latest": latest_fin,
            "financial_history": eligible_fin[:4],
            "suspensions": susp_rows,
            "st_intervals": st_rows,
            "limit_status": limit_status,
            "watermarks": watermarks,
        }
    finally:
        conn.close()



def get_backtest_price_grid(
    symbols: list[str] | None,
    start: str,
    end: str,
    *,
    pricing_mode: str = "hfq",
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load point-in-time QDC price grid, limit status, suspensions, ST flags and industries.

    Strictly uses stock_adj_factor with effective_day <= trade_day (zero future leakage)
    and never forward-fills missing non-suspended bars inside the price grid itself.
    """
    if pricing_mode not in {"hfq", "raw"}:
        raise ValueError(f"Unsupported pricing_mode: {pricing_mode!r}")
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")

    conn = connect_ro(_resolve_store(store_path))
    try:
        open_dates = [
            str(r["trade_day"])
            for r in conn.execute(
                """
                SELECT trade_day FROM (
                    SELECT trade_day, is_open,
                           ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                    FROM trade_calendar
                    WHERE exchange='SSE' AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1 AND is_open = 1
                ORDER BY trade_day ASC
                """,
                (start, end),
            ).fetchall()
        ]

        # Resolve member instruments
        members: list[dict[str, Any]] = []
        id_to_code6: dict[str, str] = {}
        if symbols:
            seen_ids: set[str] = set()
            for sym in symbols:
                try:
                    inst = _resolve_instrument_conn(conn, sym)
                except ValueError:
                    continue
                iid = inst["instrument_id"]
                if iid in seen_ids:
                    continue
                if inst.get("listing_date") and str(inst["listing_date"]) > start:
                    continue
                seen_ids.add(iid)
                id_to_code6[iid] = inst["code6"]
                members.append(
                    {
                        "stock_code": inst["code6"],
                        "instrument_id": iid,
                        "canonical_name": inst.get("name"),
                        "market": inst["market"],
                        "listing_date": inst.get("listing_date"),
                    }
                )
        else:
            pub_cap = _latest_pub_id(conn, "identity_calendar", None)
            if pub_cap is not None:
                rows = conn.execute(
                    """
                    SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
                    FROM (
                        SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                        FROM instrument_identity
                        WHERE publication_id<=?
                    ) WHERE rn = 1 AND is_a_share = 1
                      AND (listing_date IS NULL OR listing_date <= ?)
                    ORDER BY code6 ASC
                    """,
                    (pub_cap, start),
                ).fetchall()
                for r in rows:
                    iid = str(r["instrument_id"])
                    code6 = str(r["code6"])
                    id_to_code6[iid] = code6
                    members.append(
                        {
                            "stock_code": code6,
                            "instrument_id": iid,
                            "canonical_name": r["name"],
                            "market": r["market"],
                            "listing_date": r["listing_date"],
                        }
                    )

        if not members or not open_dates:
            return {
                "open_dates": open_dates,
                "members": members,
                "prices": {},
                "limit_status": {},
                "suspensions": {},
                "st_flags": {},
                "industries": {},
                "pricing_mode": pricing_mode,
                "publication_ids": {},
            }

        iids = list(id_to_code6.keys())
        prices: dict[tuple[str, str], dict[str, Any]] = {}
        limit_status: dict[tuple[str, str], dict[str, Any]] = {}
        suspensions: dict[tuple[str, str], bool] = {}
        st_flags: dict[tuple[str, str], bool] = {}
        industries: dict[str, dict[str, Any]] = {}

        # Load adjustment factors strictly <= end (and match effective_day <= trade_day per bar)
        adj_by_iid: dict[str, list[tuple[str, float]]] = {}
        CHUNK = 400
        for i in range(0, len(iids), CHUNK):
            chunk = iids[i : i + CHUNK]
            ph = ",".join("?" for _ in chunk)

            for r in conn.execute(
                f"""
                SELECT instrument_id, effective_day, hfq_factor FROM (
                    SELECT instrument_id, effective_day, hfq_factor,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, effective_day ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_adj_factor
                    WHERE instrument_id IN ({ph}) AND effective_day <= ?
                ) WHERE rn = 1
                ORDER BY instrument_id, effective_day ASC
                """,
                (*chunk, end),
            ).fetchall():
                adj_by_iid.setdefault(str(r["instrument_id"]), []).append(
                    (str(r["effective_day"]), float(r["hfq_factor"]))
                )

            # Daily bars
            for r in conn.execute(
                f"""
                SELECT instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_daily
                    WHERE instrument_id IN ({ph}) AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (*chunk, start, end),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                td = str(r["trade_day"])
                raw_o = float(r["open"]) if r["open"] is not None else None
                raw_h = float(r["high"]) if r["high"] is not None else None
                raw_l = float(r["low"]) if r["low"] is not None else None
                raw_c = float(r["close"]) if r["close"] is not None else None
                fac = _lookup_factor(adj_by_iid.get(iid, []), td) if pricing_mode == "hfq" else 1.0
                if pricing_mode == "hfq" and fac is None:
                    fac = 1.0
                mult = float(fac) if (pricing_mode == "hfq" and fac is not None) else 1.0
                prices[(code6, td)] = {
                    "stock_code": code6,
                    "instrument_id": iid,
                    "trade_date": td,
                    "open": round(raw_o * mult, 6) if raw_o is not None else None,
                    "high": round(raw_h * mult, 6) if raw_h is not None else None,
                    "low": round(raw_l * mult, 6) if raw_l is not None else None,
                    "close": round(raw_c * mult, 6) if raw_c is not None else None,
                    "raw_open": raw_o,
                    "raw_close": raw_c,
                    "hfq_factor": float(fac) if fac is not None else 1.0,
                    "volume_shares": r["volume_shares"],
                    "amount_yuan": r["amount_yuan"],
                    "source_id": "qdc/qdc_market.sqlite",
                    "quality_status": "passed",
                    "publication_id": int(r["publication_id"]),
                }

            # Real limit status
            for r in conn.execute(
                f"""
                SELECT instrument_id, trade_day, trading_state, close_limit_up, close_limit_down,
                       touched_up, touched_down, pct_chg, limit_up_time, limit_up_streak, tag, sector
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_limit_status
                    WHERE instrument_id IN ({ph}) AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                """,
                (*chunk, start, end),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                td = str(r["trade_day"])
                rec = dict(r)
                limit_status[(code6, td)] = rec
                if (code6, td) in prices and rec.get("pct_chg") is not None:
                    prices[(code6, td)]["pct_change"] = float(rec["pct_chg"])

            # Real suspension intervals overlapping [start, end]
            for r in conn.execute(
                f"""
                SELECT instrument_id, start_day, resume_day FROM (
                    SELECT instrument_id, start_day, resume_day,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_suspend
                    WHERE instrument_id IN ({ph}) AND start_day <= ? AND (resume_day IS NULL OR resume_day >= ?)
                ) WHERE rn = 1
                """,
                (*chunk, end, start),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                s0 = str(r["start_day"])
                s1 = str(r["resume_day"]) if r["resume_day"] else "9999-12-31"
                for td in open_dates:
                    if s0 <= td <= s1:
                        suspensions[(code6, td)] = True

            # Real ST intervals overlapping [start, end]
            for r in conn.execute(
                f"""
                SELECT instrument_id, start_day, end_day FROM (
                    SELECT instrument_id, start_day, end_day,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_st
                    WHERE instrument_id IN ({ph}) AND start_day <= ? AND (end_day IS NULL OR end_day >= ?)
                ) WHERE rn = 1
                """,
                (*chunk, end, start),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                s0 = str(r["start_day"])
                s1 = str(r["end_day"]) if r["end_day"] else "9999-12-31"
                for td in open_dates:
                    if s0 <= td <= s1:
                        st_flags[(code6, td)] = True

            # Shenwan industry (current_revision)
            for r in conn.execute(
                f"""
                SELECT instrument_id, l1_name, l2_name, l3_name, sw_code, snapshot_date
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                    FROM stock_industry
                    WHERE instrument_id IN ({ph})
                ) WHERE rn = 1
                """,
                chunk,
            ).fetchall():
                iid = str(r["instrument_id"])
                industries[id_to_code6[iid]] = dict(r)

        wm_rows = conn.execute(
            """
            SELECT domain, MAX(id) AS pub_id FROM dataset_publication GROUP BY domain
            """
        ).fetchall()
        pub_ids = {str(r["domain"]): int(r["pub_id"]) for r in wm_rows}

        return {
            "open_dates": open_dates,
            "members": members,
            "prices": prices,
            "limit_status": limit_status,
            "suspensions": suspensions,
            "st_flags": st_flags,
            "industries": industries,
            "pricing_mode": pricing_mode,
            "publication_ids": pub_ids,
        }
    finally:
        conn.close()


def get_domain_qdc_market_coverage(
    stock_codes: list[str],
    *,
    store_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Strictly read-only QDC market & financial coverage check for a domain's A-share codes.

    Returns ``None`` if ``qdc_market.sqlite`` is unavailable or has no published ``stock_daily``
    rows (e.g., isolated offline unit tests without a QDC market store).
    """
    try:
        resolved = _resolve_store(store_path)
    except Exception:
        return None
    if not resolved.exists():
        return None

    clean_codes = sorted({str(c).strip() for c in (stock_codes or []) if str(c).strip()})
    try:
        conn = connect_ro(resolved)
    except Exception:
        return None
    try:
        has_daily = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_daily'"
        ).fetchone()
        if not has_daily:
            return None
        any_row = conn.execute("SELECT 1 FROM stock_daily LIMIT 1").fetchone()
        if not any_row:
            return None

        if not clean_codes:
            return {
                "source": "qdc_market",
                "expected_codes": 0,
                "daily_covered": 0,
                "daily_rows": 0,
                "daily_coverage_pct": 100.0,
                "daily_missing_codes": [],
                "financial_covered": 0,
                "financial_rows": 0,
                "financial_coverage_pct": 100.0,
                "financial_missing_codes": [],
                "valuation_covered": 0,
            }

        ph = ",".join("?" for _ in clean_codes)
        id_rows = conn.execute(
            f"""
            SELECT code6, instrument_id
            FROM (
                SELECT code6, instrument_id,
                       ROW_NUMBER() OVER (PARTITION BY code6 ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
                WHERE code6 IN ({ph})
            ) WHERE rn = 1
            """,
            clean_codes,
        ).fetchall()
        code_to_iid = {str(r["code6"]): str(r["instrument_id"]) for r in id_rows}
        iid_to_code = {v: k for k, v in code_to_iid.items()}
        iids = sorted(code_to_iid.values())

        daily_covered_codes: set[str] = set()
        daily_rows = 0
        fin_covered_codes: set[str] = set()
        fin_rows = 0
        val_covered_codes: set[str] = set()

        if iids:
            iph = ",".join("?" for _ in iids)
            for r in conn.execute(
                f"SELECT instrument_id, COUNT(*) AS cnt FROM stock_daily "
                f"WHERE instrument_id IN ({iph}) AND close IS NOT NULL GROUP BY instrument_id",
                iids,
            ).fetchall():
                code6 = iid_to_code.get(str(r["instrument_id"]))
                if code6:
                    daily_covered_codes.add(code6)
                    daily_rows += int(r["cnt"] or 0)

            has_fin = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_financial_current'"
            ).fetchone()
            if has_fin:
                for r in conn.execute(
                    f"SELECT instrument_id, COUNT(*) AS cnt FROM stock_financial_current "
                    f"WHERE instrument_id IN ({iph}) GROUP BY instrument_id",
                    iids,
                ).fetchall():
                    code6 = iid_to_code.get(str(r["instrument_id"]))
                    if code6:
                        fin_covered_codes.add(code6)
                        fin_rows += int(r["cnt"] or 0)

            has_val = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_valuation_daily'"
            ).fetchone()
            if has_val:
                for r in conn.execute(
                    f"SELECT DISTINCT instrument_id FROM stock_valuation_daily "
                    f"WHERE instrument_id IN ({iph})",
                    iids,
                ).fetchall():
                    code6 = iid_to_code.get(str(r["instrument_id"]))
                    if code6:
                        val_covered_codes.add(code6)

        total = len(clean_codes)
        return {
            "source": "qdc_market",
            "expected_codes": total,
            "daily_covered": len(daily_covered_codes),
            "daily_rows": daily_rows,
            "daily_coverage_pct": round(len(daily_covered_codes) / total * 100, 2),
            "daily_missing_codes": [c for c in clean_codes if c not in daily_covered_codes],
            "financial_covered": len(fin_covered_codes),
            "financial_rows": fin_rows,
            "financial_coverage_pct": round(len(fin_covered_codes) / total * 100, 2),
            "financial_missing_codes": [c for c in clean_codes if c not in fin_covered_codes],
            "valuation_covered": len(val_covered_codes),
        }
    finally:
        conn.close()


