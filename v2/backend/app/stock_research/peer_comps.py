"""Read-only Peer Comps Matrix Engine (Wave 1 · Package R2).

Supports 3 mutually exclusive entry modes (strictly read-only, 0 LLM, 0 DB writes):
1. `symbols: list[str]` (up to 60 A-share stocks)
2. `domain_id + node_id` (M2 industry chain node, preserving `exposure_weight` & `exposure_tier`)
3. `board_code` (Eastmoney board observed members, preserving ADR-02 `expected_member_count=None`)

Batch-aggregates valuation, 3Y PE percentile, FY1 consensus PE, growth/profitability,
1D/5D/20D HFQ returns, 5D mainflow, 5D ETF passive flow (if materialized in quant_lake),
and 90D institutional survey counts, plus a Peer Median summary row.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
import statistics
from typing import Any

import duckdb

from app.db.connection import get_market_db_path
from app.domains.catalog import (
    flatten_chain_nodes,
    get_stock_exposure,
    load_domain_chain,
    normalize_stock_weights,
)
from app.platform_data.market_store import connect_ro
from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config
from app.stock_research.anomaly_signals import evaluate_stock_anomaly_signals

_CODE6_RE = re.compile(r"(\d{6})")
MAX_PEER_SYMBOLS = 60

_MEDIAN_FIELDS: tuple[str, ...] = (
    "market_cap_yuan",
    "pe_ttm",
    "pe_3y_percentile",
    "pb",
    "consensus_pe_fy1",
    "revenue_yoy_pct",
    "netprofit_yoy_pct",
    "gross_margin_pct",
    "roe_pct",
    "pct_1d",
    "pct_5d",
    "pct_20d",
    "main_net_5d_yuan",
    "etf_passive_5d_yuan",
    "inst_survey_90d_count",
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


def _norm_symbol(raw: str) -> tuple[str, str, str] | None:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    if not m:
        return None
    code6 = m.group(1)
    if ".SH" in text or ".XSHG" in text:
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if ".SZ" in text or ".XSHE" in text:
        return code6, f"{code6}.XSHE", f"{code6}.SZ"
    if ".BJ" in text or ".XBSE" in text:
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    if code6.startswith(("6", "9")):
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if code6.startswith(("4", "8")):
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    return code6, f"{code6}.XSHE", f"{code6}.SZ"


def _parquet_files(root: Path, dataset: str, min_year: int | None = None) -> list[str]:
    ds_dir = root / dataset
    if not ds_dir.exists():
        return []
    out: list[str] = []
    for p in sorted(ds_dir.rglob("*.parquet")):
        if min_year is not None:
            stem = p.stem
            if stem[:4].isdigit() and int(stem[:4]) < min_year:
                continue
        out.append(p.as_posix())
    return out


def _resolve_symbols_from_domain_node(
    domain_id: str,
    node_id: str,
) -> tuple[list[dict[str, Any]], str]:
    chain = load_domain_chain(domain_id)
    if not chain:
        raise ValueError(f"Domain chain not found: {domain_id!r}")
    target_node = None
    for node in flatten_chain_nodes(chain):
        if str(node.get("node_id") or "") == node_id:
            target_node = node
            break
    if target_node is None:
        raise ValueError(f"Node {node_id!r} not found in domain {domain_id!r}")

    raw_node = target_node.get("raw_node") if isinstance(target_node.get("raw_node"), dict) else {}
    tickers = list(raw_node.get("a_share_tickers") or target_node.get("a_share_tickers") or [])
    weights = normalize_stock_weights(
        target_node.get("stock_weights") or raw_node.get("stock_weights")
    )

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_t in tickers:
        parsed = _norm_symbol(str(raw_t))
        if not parsed:
            continue
        code6, inst_id, ts_code = parsed
        if code6 in seen:
            continue
        seen.add(code6)
        exp = get_stock_exposure(weights, code6)
        items.append(
            {
                "code6": code6,
                "symbol": inst_id,
                "ts_code": ts_code,
                "exposure_weight": _clean_float(exp.get("weight"), 2) if exp else None,
                "exposure_tier": str(exp.get("tier")) if exp and exp.get("tier") else None,
            }
        )
        if len(items) >= MAX_PEER_SYMBOLS:
            break

    # Sort by exposure_weight desc by default
    items.sort(key=lambda x: (x["exposure_weight"] if x["exposure_weight"] is not None else -1.0), reverse=True)
    node_name = str(target_node.get("name") or node_id)
    return items, f"{domain_id} · {node_name}"


def _resolve_symbols_from_board(
    board_code: str,
    *,
    as_of_date: str | None,
    market_db_path: Path | None,
) -> tuple[list[dict[str, Any]], str, str | None]:
    db_path = market_db_path or get_market_db_path(configured_only=False)
    if db_path is None or not Path(db_path).exists():
        raise ValueError("Market database is unavailable for board_code lookup")
    bcode = board_code.strip().upper()
    con = connect_ro(db_path)
    try:
        if as_of_date:
            mset = con.execute(
                """
                SELECT trade_day, member_set_hash
                FROM board_member_set
                WHERE system='eastmoney' AND board_code=? AND trade_day<=?
                ORDER BY trade_day DESC, publication_id DESC
                LIMIT 1
                """,
                (bcode, as_of_date[:10]),
            ).fetchone()
        else:
            mset = con.execute(
                """
                SELECT trade_day, member_set_hash
                FROM board_member_set
                WHERE system='eastmoney' AND board_code=?
                ORDER BY trade_day DESC, publication_id DESC
                LIMIT 1
                """,
                (bcode,),
            ).fetchone()
        if not mset:
            raise ValueError(f"Eastmoney board not found or has no observed members: {bcode!r}")
        obs_day = str(mset[0])
        mhash = str(mset[1])
        bname_row = con.execute(
            """
            SELECT name FROM board_directory
            WHERE system='eastmoney' AND board_code=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (bcode, obs_day),
        ).fetchone()
        board_name = str(bname_row[0]) if bname_row and bname_row[0] else bcode

        mrows = con.execute(
            "SELECT member_code FROM board_member WHERE member_set_hash=? ORDER BY member_code ASC",
            (mhash,),
        ).fetchall()
    finally:
        con.close()

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in mrows:
        parsed = _norm_symbol(str(r[0]))
        if not parsed:
            continue
        code6, inst_id, ts_code = parsed
        if code6 in seen:
            continue
        seen.add(code6)
        items.append(
            {
                "code6": code6,
                "symbol": inst_id,
                "ts_code": ts_code,
                "exposure_weight": None,
                "exposure_tier": None,
            }
        )
        if len(items) >= MAX_PEER_SYMBOLS:
            break
    return items, f"{board_name}（{bcode}）", obs_day


_POSITIVE_ONLY_MEDIAN_FIELDS: frozenset[str] = frozenset({"pe_ttm", "pb", "consensus_pe_fy1"})


def _compute_median_row(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    median_row: dict[str, float | None] = {}
    for field in _MEDIAN_FIELDS:
        positive_only = field in _POSITIVE_ONLY_MEDIAN_FIELDS
        vals = [
            float(r[field])
            for r in rows
            if r.get(field) is not None
            and math.isfinite(float(r[field]))
            and (not positive_only or float(r[field]) > 0)
        ]
        if vals:
            median_row[field] = round(float(statistics.median(vals)), 2)
        else:
            median_row[field] = None
    return median_row


def get_stock_peer_comps(
    *,
    symbols: list[str] | None = None,
    domain_id: str | None = None,
    node_id: str | None = None,
    board_code: str | None = None,
    as_of_date: str | None = None,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Batch read-only peer comps matrix over up to 60 A-share stocks (0 LLM)."""
    db_path = Path(market_db_path) if market_db_path else get_market_db_path(configured_only=False)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    source_mode: str
    scope_label: str
    resolved_as_of = as_of_date[:10] if as_of_date else None
    has_exposure = False
    is_board = False

    if domain_id and node_id:
        source_mode = "domain_node"
        seed_items, scope_label = _resolve_symbols_from_domain_node(domain_id.strip(), node_id.strip())
        has_exposure = True
    elif board_code:
        source_mode = "board_code"
        seed_items, scope_label, obs_day = _resolve_symbols_from_board(
            board_code.strip(), as_of_date=resolved_as_of, market_db_path=db_path
        )
        if not resolved_as_of and obs_day:
            resolved_as_of = obs_day
        is_board = True
    elif symbols:
        source_mode = "symbols"
        seed_items = []
        seen: set[str] = set()
        for raw_s in symbols[:MAX_PEER_SYMBOLS]:
            parsed = _norm_symbol(raw_s)
            if not parsed or parsed[0] in seen:
                continue
            seen.add(parsed[0])
            seed_items.append(
                {
                    "code6": parsed[0],
                    "symbol": parsed[1],
                    "ts_code": parsed[2],
                    "exposure_weight": None,
                    "exposure_tier": None,
                }
            )
        scope_label = f"自定义对比池（{len(seed_items)} 只）"
    else:
        raise ValueError("Must provide one of: symbols, (domain_id + node_id), or board_code")

    if not seed_items:
        return {
            "source_mode": source_mode,
            "scope_label": scope_label,
            "as_of_date": resolved_as_of,
            "count": 0,
            "has_exposure_weight": has_exposure,
            "rows": [],
            "median": _compute_median_row([]),
            "contract": {
                "writes_performed": False,
                "llm_calls": 0,
                "missing_policy": "adr02_null_no_zero_fill",
                **({"expected_member_count": None, "member_ranking_ready": False} if is_board else {}),
                "sources": [],
            },
        }

    inst_ids = [item["symbol"] for item in seed_items]
    code6_list = [item["code6"] for item in seed_items]
    ts_codes = [item["ts_code"] for item in seed_items]
    sources: list[str] = []

    names_map: dict[str, str] = {}
    ind_map: dict[str, str] = {}
    val_map: dict[str, dict[str, Any]] = {}
    fin_map: dict[str, dict[str, Any]] = {}
    ret_map: dict[str, dict[str, float | None]] = {}
    mf_map: dict[str, float | None] = {}
    latest_day_observed: str | None = resolved_as_of

    # 1. Batch SQLite read (?mode=ro) from qdc_market.sqlite
    if db_path is not None and Path(db_path).exists():
        con = connect_ro(db_path)
        try:
            sources.append("qdc_market.sqlite (?mode=ro)")
            ph = ",".join("?" for _ in inst_ids)

            # Identity names
            for r in con.execute(
                f"SELECT instrument_id, name FROM instrument_identity WHERE instrument_id IN ({ph}) ORDER BY publication_id ASC",
                inst_ids,
            ).fetchall():
                if r[1]:
                    names_map[str(r[0])] = str(r[1])

            # Industry (latest L2 or L1)
            for r in con.execute(
                f"SELECT instrument_id, l1_name, l2_name FROM stock_industry WHERE instrument_id IN ({ph}) ORDER BY snapshot_date ASC, publication_id ASC",
                inst_ids,
            ).fetchall():
                label = str(r[2] or r[1] or "").strip()
                if label:
                    ind_map[str(r[0])] = label

            # Latest valuation per stock
            day_clause = "AND trade_day <= ?" if resolved_as_of else ""
            val_params: list[Any] = [*inst_ids, *([resolved_as_of] if resolved_as_of else [])]
            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, close, pe_ttm, pb, market_cap
                FROM stock_valuation_daily
                WHERE instrument_id IN ({ph}) {day_clause}
                ORDER BY trade_day ASC, publication_id ASC
                """,
                val_params,
            ).fetchall():
                iid = str(r[0])
                tday = str(r[1])
                if not latest_day_observed or tday > latest_day_observed:
                    latest_day_observed = tday
                val_map[iid] = {
                    "trade_day": tday,
                    "close": _clean_float(r[2], 4),
                    "pe_ttm": _clean_float(r[3], 2),
                    "pb": _clean_float(r[4], 2),
                    "market_cap_yuan": _clean_float(r[5], 2),
                }

            # Latest financial current per stock
            for r in con.execute(
                f"""
                SELECT instrument_id, report_period, total_operating_revenue_yoy_pct,
                       parent_netprofit_yoy_pct, sales_gross_margin_pct, weighted_roe_pct
                FROM stock_financial_current
                WHERE instrument_id IN ({ph})
                ORDER BY report_period ASC, publication_id ASC
                """,
                inst_ids,
            ).fetchall():
                fin_map[str(r[0])] = {
                    "revenue_yoy_pct": _clean_float(r[2], 2),
                    "netprofit_yoy_pct": _clean_float(r[3], 2),
                    "gross_margin_pct": _clean_float(r[4], 2),
                    "roe_pct": _clean_float(r[5], 2),
                }

            # Recent 25 trading days of stock_daily + adj factors for 1D/5D/20D HFQ returns
            anchor_day = latest_day_observed or datetime.now(timezone.utc).date().isoformat()
            ret_cutoff = (date.fromisoformat(anchor_day) - timedelta(days=50)).isoformat()
            adj_rows = con.execute(
                f"""
                SELECT instrument_id, effective_day, hfq_factor
                FROM stock_adj_factor
                WHERE instrument_id IN ({ph}) AND effective_day <= ?
                ORDER BY effective_day ASC, publication_id ASC
                """,
                [*inst_ids, anchor_day],
            ).fetchall()
            adj_by_inst: dict[str, list[tuple[str, float]]] = {}
            for r in adj_rows:
                if r[2] is not None and float(r[2]) > 0:
                    adj_by_inst.setdefault(str(r[0]), []).append((str(r[1]), float(r[2])))

            def _hfq_factor(iid: str, tday: str) -> float:
                pairs = adj_by_inst.get(iid)
                if not pairs:
                    return 1.0
                fac = 1.0
                for eff, val in pairs:
                    if eff <= tday:
                        fac = val
                    else:
                        break
                return fac

            daily_by_inst: dict[str, dict[str, float]] = {}
            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, close
                FROM stock_daily
                WHERE instrument_id IN ({ph}) AND trade_day >= ? AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                [*inst_ids, ret_cutoff, anchor_day],
            ).fetchall():
                if r[2] is not None and float(r[2]) > 0:
                    iid = str(r[0])
                    tday = str(r[1])
                    daily_by_inst.setdefault(iid, {})[tday] = float(r[2]) * _hfq_factor(iid, tday)

            for iid, series_dict in daily_by_inst.items():
                days_sorted = sorted(series_dict.keys())
                n = len(days_sorted)
                if n == 0:
                    continue
                c_last = series_dict[days_sorted[-1]]
                p1 = ((c_last / series_dict[days_sorted[-2]]) - 1.0) * 100.0 if n >= 2 else None
                p5 = ((c_last / series_dict[days_sorted[-6]]) - 1.0) * 100.0 if n >= 6 else None
                p20 = ((c_last / series_dict[days_sorted[-21]]) - 1.0) * 100.0 if n >= 21 else None
                ret_map[iid] = {
                    "pct_1d": _clean_float(p1, 2),
                    "pct_5d": _clean_float(p5, 2),
                    "pct_20d": _clean_float(p20, 2),
                }

            # 5D mainflow sum
            mf_by_inst: dict[str, dict[str, float]] = {}
            for r in con.execute(
                f"""
                SELECT instrument_id, trade_day, main_net_amount
                FROM stock_mainflow_daily
                WHERE instrument_id IN ({ph}) AND trade_day >= ? AND trade_day <= ?
                ORDER BY trade_day ASC, publication_id ASC
                """,
                [*inst_ids, (date.fromisoformat(anchor_day) - timedelta(days=15)).isoformat(), anchor_day],
            ).fetchall():
                if r[2] is not None and math.isfinite(float(r[2])):
                    mf_by_inst.setdefault(str(r[0]), {})[str(r[1])] = float(r[2])
            for iid, dmap in mf_by_inst.items():
                last5 = sorted(dmap.keys())[-5:]
                if last5:
                    mf_map[iid] = round(sum(dmap[d] for d in last5), 2)
        finally:
            con.close()

    # 2. Batch DuckDB zero-copy reads (3Y PE percentile, FY1 consensus PE, 90D inst surveys, 5D ETF passive flow)
    anchor_str = latest_day_observed or datetime.now(timezone.utc).date().isoformat()
    anchor_dt = date.fromisoformat(anchor_str)
    pe_3y_pct_map: dict[str, float | None] = {}
    consensus_pe_map: dict[str, float | None] = {}
    surv_90d_map: dict[str, int] = {}
    surv_dataset_ready = False
    etf_5d_map: dict[str, float | None] = {}

    dcon = duckdb.connect(":memory:")
    try:
        # 2a. 3Y PE-TTM historical percentile from cn_valuation_1d
        cutoff_3y = (anchor_dt - timedelta(days=3 * 366)).isoformat()
        val_files = _parquet_files(root, "cn_valuation_1d/full", min_year=anchor_dt.year - 3)
        if val_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT symbol, pe_ttm
                    FROM read_parquet($1, union_by_name=true)
                    WHERE symbol = ANY($2)
                      AND trade_date >= $3
                      AND trade_date <= $4
                      AND pe_ttm > 0 AND pe_ttm <= 500
                    """,
                    [val_files, inst_ids, cutoff_3y, anchor_str],
                ).fetchall()
                hist_pe: dict[str, list[float]] = {}
                for r in rows:
                    hist_pe.setdefault(str(r[0]), []).append(float(r[1]))
                if hist_pe:
                    sources.append("QDC cn_valuation_1d (3Y PE percentile)")
                for iid, vals in hist_pe.items():
                    cur_pe = (val_map.get(iid) or {}).get("pe_ttm")
                    if cur_pe is not None and cur_pe > 0 and vals:
                        le = sum(1 for v in vals if v <= cur_pe)
                        pe_3y_pct_map[iid] = round((le / len(vals)) * 100.0, 1)
            except Exception:
                pass

        # 2b. FY1 Consensus PE from cn_estimates/consensus
        cons_files = _parquet_files(root, "cn_estimates/consensus")
        if cons_files:
            try:
                all_keys = list(set(code6_list + ts_codes + inst_ids))
                crows = dcon.execute(
                    """
                    SELECT stock_code, fiscal_year, eps_median, eps_mean
                    FROM read_parquet($1, union_by_name=true)
                    WHERE stock_code = ANY($2)
                      AND fiscal_year >= $3
                    ORDER BY fiscal_year ASC
                    """,
                    [cons_files, all_keys, anchor_dt.year],
                ).fetchall()
                if crows:
                    sources.append("QDC cn_estimates/consensus (FY1 EPS)")
                eps_by_code6: dict[str, float] = {}
                for r in crows:
                    m = _CODE6_RE.search(str(r[0] or ""))
                    if not m:
                        continue
                    c6 = m.group(1)
                    if c6 in eps_by_code6:
                        continue  # keep earliest FY >= current year (FY1)
                    eps = r[2] if r[2] is not None else r[3]
                    if eps is not None and math.isfinite(float(eps)) and float(eps) > 0:
                        eps_by_code6[c6] = float(eps)
                for item in seed_items:
                    eps = eps_by_code6.get(item["code6"])
                    close_px = (val_map.get(item["symbol"]) or {}).get("close")
                    if eps and close_px and close_px > 0:
                        consensus_pe_map[item["symbol"]] = round(close_px / eps, 2)
            except Exception:
                pass

        # 2c. 90D Institutional Survey Count from cn_governance/stk_surv
        cutoff_90d = (anchor_dt - timedelta(days=90)).isoformat()
        surv_files = _parquet_files(root, "cn_governance/stk_surv", min_year=anchor_dt.year - 1)
        if surv_files:
            surv_dataset_ready = True
            try:
                srows = dcon.execute(
                    """
                    SELECT ts_code, COUNT(*) AS cnt
                    FROM read_parquet($1, union_by_name=true)
                    WHERE ts_code = ANY($2)
                      AND CAST(surv_date AS VARCHAR) >= $3
                      AND CAST(surv_date AS VARCHAR) <= $4
                    GROUP BY ts_code
                    """,
                    [surv_files, ts_codes, cutoff_90d, anchor_str],
                ).fetchall()
                sources.append("QDC cn_governance/stk_surv (90D surveys)")
                for r in srows:
                    surv_90d_map[str(r[0])] = int(r[1])
            except Exception:
                surv_dataset_ready = False

        # 2d. 5D ETF Passive Flow from materialized quant_lake/etf_passive_flow (strictly read-only)
        lake_dir = (
            Path(quant_lake_root) / "etf_passive_flow"
            if quant_lake_root
            else get_quant_config().quant_lake_root / "etf_passive_flow"
        )
        etf_files = [p.as_posix() for p in sorted(lake_dir.glob("*.parquet"))] if lake_dir.exists() else []
        if etf_files:
            try:
                erows = dcon.execute(
                    """
                    SELECT symbol, passive_flow_5d_yuan
                    FROM (
                        SELECT symbol, passive_flow_5d_yuan, trade_date,
                               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
                        FROM read_parquet($1, union_by_name=true)
                        WHERE symbol = ANY($2)
                          AND CAST(trade_date AS VARCHAR) <= $3
                    )
                    WHERE rn = 1
                    """,
                    [etf_files, inst_ids, anchor_str],
                ).fetchall()
                if erows:
                    sources.append("quant_lake/etf_passive_flow (5D passive flow)")
                for r in erows:
                    etf_5d_map[str(r[0])] = _clean_float(r[1], 2)
            except Exception:
                pass
    finally:
        dcon.close()

    rows_out: list[dict[str, Any]] = []
    for item in seed_items:
        iid = item["symbol"]
        c6 = item["code6"]
        ts = item["ts_code"]
        v = val_map.get(iid) or {}
        f = fin_map.get(iid) or {}
        rt = ret_map.get(iid) or {}
        row_dict = {
            "code6": c6,
            "symbol": iid,
            "name": names_map.get(iid, c6),
            "industry": ind_map.get(iid),
            "exposure_weight": item["exposure_weight"],
            "exposure_tier": item["exposure_tier"],
            "market_cap_yuan": v.get("market_cap_yuan"),
            "pe_ttm": v.get("pe_ttm"),
            "pe_3y_percentile": pe_3y_pct_map.get(iid),
            "pb": v.get("pb"),
            "consensus_pe_fy1": consensus_pe_map.get(iid),
            "revenue_yoy_pct": f.get("revenue_yoy_pct"),
            "netprofit_yoy_pct": f.get("netprofit_yoy_pct"),
            "gross_margin_pct": f.get("gross_margin_pct"),
            "roe_pct": f.get("roe_pct"),
            "pct_1d": rt.get("pct_1d"),
            "pct_5d": rt.get("pct_5d"),
            "pct_20d": rt.get("pct_20d"),
            "main_net_5d_yuan": mf_map.get(iid),
            "etf_passive_5d_yuan": etf_5d_map.get(iid),
            "inst_survey_90d_count": surv_90d_map.get(ts, 0) if surv_dataset_ready else None,
        }
        row_dict["anomaly_signals"] = evaluate_stock_anomaly_signals(row_dict)
        rows_out.append(row_dict)

    median_row = _compute_median_row(rows_out)

    contract: dict[str, Any] = {
        "writes_performed": False,
        "llm_calls": 0,
        "missing_policy": "adr02_null_no_zero_fill",
        "sources": list(dict.fromkeys(sources)),
    }
    if is_board:
        contract["expected_member_count"] = None
        contract["member_ranking_ready"] = False

    return {
        "source_mode": source_mode,
        "scope_label": scope_label,
        "as_of_date": latest_day_observed,
        "count": len(rows_out),
        "has_exposure_weight": has_exposure,
        "rows": rows_out,
        "median": median_row,
        "contract": contract,
    }
