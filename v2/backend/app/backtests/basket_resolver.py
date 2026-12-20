"""Read-only QDC basket resolver (Eastmoney board / Domain theme + rule filters) and domain coverage checker.

Strictly read-only against qdc_market.sqlite (?mode=ro). Zero writes, zero external fetches,
zero future data leakage (all queries bounded by <= entry_date).
"""
from __future__ import annotations

import re
from typing import Any, Literal

from app.db.connection import get_market_db_path
from app.domains.catalog import load_domain_config
from app.platform_data.market_store import connect_ro

_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: str) -> str | None:
    m = _CODE6_RE.search(str(raw or "").strip())
    return m.group(1) if m else None


def _normalize_board_code(raw: str) -> str:
    cleaned = str(raw or "").strip().upper()
    if not cleaned:
        return ""
    if "." not in cleaned and cleaned.startswith("BK"):
        return f"{cleaned}.DC"
    return cleaned


def _collect_domain_stock_codes(
    domain_id: str,
    theme_id: str | None = None,
    min_exposure_weight: float | None = None,
) -> list[str]:
    """Extract 6-digit A-share stock codes mapped in a domain config (optionally narrowed by theme_id and min_exposure_weight)."""
    from app.domains.catalog import flatten_chain_nodes, get_stock_exposure, load_domain_chain, normalize_stock_weights

    cfg = load_domain_config(domain_id)
    codes: list[str] = []
    seen: set[str] = set()
    threshold = float(min_exposure_weight) if min_exposure_weight is not None else None

    def _add_code(val: Any) -> None:
        c6 = _extract_code6(str(val or ""))
        if c6 and c6 not in seen:
            seen.add(c6)
            codes.append(c6)

    def _walk_stocks(obj: Any) -> None:
        if isinstance(obj, str):
            _add_code(obj)
        elif isinstance(obj, dict):
            for key in ("stock_code", "code", "symbol", "ts_code"):
                if key in obj and isinstance(obj[key], str):
                    _add_code(obj[key])
            for key in ("stocks", "core_stocks", "representative_stocks", "members", "tickers"):
                if key in obj:
                    _walk_stocks(obj[key])
        elif isinstance(obj, list):
            for item in obj:
                _walk_stocks(item)

    # First read canonical chain JSON (with stock_weights purity filtering)
    try:
        chain = load_domain_chain(domain_id)
        for node in flatten_chain_nodes(chain):
            nid = str(node.get("node_id") or "")
            if theme_id and nid != theme_id:
                continue
            node_weights = normalize_stock_weights(
                node.get("stock_weights") or (node.get("raw_node") or {}).get("stock_weights")
            )
            for ticker in node.get("a_share_tickers") or []:
                c6 = _extract_code6(str(ticker or ""))
                if not c6:
                    continue
                if threshold is not None and get_stock_exposure(node_weights, c6)["weight"] < threshold:
                    continue
                _add_code(c6)
    except (FileNotFoundError, ValueError):
        pass

    if codes or threshold is not None:
        return codes

    if theme_id:
        themes = cfg.get("themes") or []
        if isinstance(themes, list):
            for t in themes:
                if isinstance(t, dict) and str(t.get("theme_id") or t.get("id") or "") == theme_id:
                    _walk_stocks(t)
        elif isinstance(themes, dict) and theme_id in themes:
            _walk_stocks(themes[theme_id])
        chain_inline = cfg.get("chain") or {}
        nodes = chain_inline.get("nodes") if isinstance(chain_inline, dict) else []
        for node in nodes or []:
            if isinstance(node, dict) and (
                str(node.get("node_id") or node.get("id") or "") == theme_id
                or str(node.get("theme_id") or "") == theme_id
            ):
                _walk_stocks(node)
    else:
        _walk_stocks(cfg.get("themes"))
        _walk_stocks(cfg.get("stocks"))
        chain_inline = cfg.get("chain") or {}
        if isinstance(chain_inline, dict):
            _walk_stocks(chain_inline.get("nodes"))
    return codes


def _collect_domain_stock_exposures(
    domain_id: str,
    theme_id: str | None = None,
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Return ordered 6-digit codes and best (highest-weight) M2 purity exposure per stock."""
    from app.domains.catalog import flatten_chain_nodes, get_stock_exposure, load_domain_chain, normalize_stock_weights

    codes: list[str] = []
    seen: set[str] = set()
    exposures: dict[str, dict[str, Any]] = {}

    def _record(c6: str, exp: dict[str, Any]) -> None:
        if c6 not in seen:
            seen.add(c6)
            codes.append(c6)
        weight = float(exp.get("weight", 1.0))
        tier = str(exp.get("tier") or "core")
        prev = exposures.get(c6)
        if prev is None or weight > float(prev.get("exposure_weight", 0.0)):
            entry: dict[str, Any] = {
                "exposure_weight": round(weight, 4),
                "exposure_tier": tier,
            }
            if exp.get("basis"):
                entry["exposure_basis"] = str(exp["basis"])
            exposures[c6] = entry

    try:
        chain = load_domain_chain(domain_id)
        for node in flatten_chain_nodes(chain):
            nid = str(node.get("node_id") or "")
            if theme_id and nid != theme_id:
                continue
            node_weights = normalize_stock_weights(
                node.get("stock_weights") or (node.get("raw_node") or {}).get("stock_weights")
            )
            for ticker in node.get("a_share_tickers") or []:
                c6 = _extract_code6(str(ticker or ""))
                if not c6:
                    continue
                _record(c6, get_stock_exposure(node_weights, c6))
    except (FileNotFoundError, ValueError):
        pass

    if codes:
        return codes, exposures

    fallback_codes = _collect_domain_stock_codes(domain_id, theme_id=theme_id)
    for c6 in fallback_codes:
        _record(c6, {"weight": 1.0, "tier": "core"})
    return codes, exposures


def resolve_backtest_basket(
    *,
    source_type: Literal["eastmoney_board", "domain_theme"],
    entry_date: str | None = None,
    board_code: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    exclude_st: bool = True,
    pe_ttm_max: float | None = None,
    roe_min: float | None = None,
    main_net_ratio_min: float | None = None,
    min_exposure_weight: float | None = None,
    max_symbols: int = 30,
) -> dict[str, Any]:
    """Resolve an auditable A-share backtest basket strictly from qdc_market.sqlite as of <= entry_date."""
    if min_exposure_weight is not None:
        threshold_val = float(min_exposure_weight)
        if threshold_val < 0.0 or threshold_val > 1.0:
            raise ValueError("min_exposure_weight must be between 0.0 and 1.0")
    else:
        threshold_val = None

    market_db = get_market_db_path(configured_only=True)
    if market_db is None or not market_db.is_file():
        raise ValueError("qdc_market.sqlite is not configured or unavailable")

    conn = connect_ro(market_db)
    try:
        # Resolve effective entry_date if omitted
        if not entry_date:
            row = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
            effective_date = str(row[0]) if row and row[0] else ""
        else:
            effective_date = str(entry_date).strip()[:10]
        if not effective_date:
            raise ValueError("Unable to determine effective entry_date from qdc_market.sqlite")

        candidate_codes6: list[str] = []
        exposure_map: dict[str, dict[str, Any]] = {}
        source_meta: dict[str, Any] = {}

        if source_type == "eastmoney_board":
            norm_board = _normalize_board_code(board_code or "")
            if not norm_board:
                raise ValueError("board_code is required when source_type='eastmoney_board'")
            bset = conn.execute(
                """
                SELECT system, board_code, trade_day, member_set_hash, observed_member_count, expected_member_count
                FROM board_member_set
                WHERE board_code = ? AND trade_day <= ?
                ORDER BY trade_day DESC, publication_id DESC
                LIMIT 1
                """,
                (norm_board, effective_date),
            ).fetchone()
            if bset is None:
                raise ValueError(f"Eastmoney board not found on or before {effective_date}: {norm_board}")
            member_rows = conn.execute(
                "SELECT member_code FROM board_member WHERE member_set_hash = ? ORDER BY member_code",
                (bset["member_set_hash"],),
            ).fetchall()
            for r in member_rows:
                c6 = _extract_code6(str(r["member_code"]))
                if c6 and c6 not in candidate_codes6:
                    candidate_codes6.append(c6)
            dir_row = conn.execute(
                """
                SELECT name FROM board_directory
                WHERE board_code = ? AND trade_day <= ?
                ORDER BY trade_day DESC, publication_id DESC
                LIMIT 1
                """,
                (norm_board, effective_date),
            ).fetchone()
            source_meta = {
                "board_code": norm_board,
                "board_name": str(dir_row["name"]) if dir_row and dir_row["name"] else norm_board,
                "board_trade_day": str(bset["trade_day"]),
                "observed_member_count": int(bset["observed_member_count"]),
                "expected_member_count": bset["expected_member_count"],
                "member_ranking_ready": False,
            }
        elif source_type == "domain_theme":
            if not domain_id:
                raise ValueError("domain_id is required when source_type='domain_theme'")
            candidate_codes6, exposure_map = _collect_domain_stock_exposures(domain_id, theme_id=theme_id)
            source_meta = {
                "domain_id": domain_id,
                "theme_id": theme_id,
                "min_exposure_weight": threshold_val,
            }
        else:
            raise ValueError(f"Unsupported source_type: {source_type}")

        if not candidate_codes6:
            return {
                "source_type": source_type,
                "entry_date": effective_date,
                "source_meta": source_meta,
                "symbols": [],
                "selected_count": 0,
                "candidate_count": 0,
                "excluded_count": 0,
                "selected_items": [],
                "excluded_items": [],
                "revision_boundary": "current_revision (read-only qdc_market.sqlite, bounded by <= entry_date, 0 future data)",
            }

        # Map code6 -> latest A-share instrument_id & name
        placeholders = ",".join("?" for _ in candidate_codes6)
        id_rows = conn.execute(
            f"""
            SELECT instrument_id, code6, name
            FROM instrument_identity
            WHERE code6 IN ({placeholders}) AND is_a_share = 1
            ORDER BY publication_id DESC
            """,
            candidate_codes6,
        ).fetchall()
        code6_to_inst: dict[str, tuple[str, str]] = {}
        for r in id_rows:
            c6 = str(r["code6"])
            if c6 not in code6_to_inst:
                code6_to_inst[c6] = (str(r["instrument_id"]), str(r["name"] or c6))

        inst_ids = [v[0] for v in code6_to_inst.values()]
        if not inst_ids:
            return {
                "source_type": source_type,
                "entry_date": effective_date,
                "source_meta": source_meta,
                "symbols": [],
                "selected_count": 0,
                "candidate_count": len(candidate_codes6),
                "excluded_count": len(candidate_codes6),
                "selected_items": [],
                "excluded_items": [{"stock_code": c, "reasons": ["not_in_a_share_identity"]} for c in candidate_codes6],
                "revision_boundary": "current_revision (read-only qdc_market.sqlite, bounded by <= entry_date, 0 future data)",
            }

        inst_ph = ",".join("?" for _ in inst_ids)

        # 1. ST flags active on effective_date
        st_rows = conn.execute(
            f"""
            SELECT DISTINCT instrument_id
            FROM stock_st
            WHERE instrument_id IN ({inst_ph})
              AND start_day <= ?
              AND (end_day IS NULL OR end_day = '' OR end_day >= ?)
            """,
            [*inst_ids, effective_date, effective_date],
        ).fetchall()
        st_set = {str(r["instrument_id"]) for r in st_rows}

        # 2. Latest daily close <= effective_date
        daily_rows = conn.execute(
            f"""
            SELECT d.instrument_id, d.trade_day, d.close, d.amount_yuan
            FROM stock_daily d
            INNER JOIN (
                SELECT instrument_id, MAX(trade_day) AS max_day
                FROM stock_daily
                WHERE instrument_id IN ({inst_ph}) AND trade_day <= ?
                GROUP BY instrument_id
            ) latest ON d.instrument_id = latest.instrument_id AND d.trade_day = latest.max_day
            ORDER BY d.publication_id DESC
            """,
            [*inst_ids, effective_date],
        ).fetchall()
        daily_map: dict[str, dict[str, Any]] = {}
        for r in daily_rows:
            iid = str(r["instrument_id"])
            if iid not in daily_map:
                daily_map[iid] = {
                    "trade_day": str(r["trade_day"]),
                    "close": float(r["close"]) if r["close"] is not None else None,
                    "amount_yuan": float(r["amount_yuan"]) if r["amount_yuan"] is not None else None,
                }

        # 3. Latest valuation <= effective_date
        val_rows = conn.execute(
            f"""
            SELECT v.instrument_id, v.trade_day, v.pe_ttm, v.pb
            FROM stock_valuation_daily v
            INNER JOIN (
                SELECT instrument_id, MAX(trade_day) AS max_day
                FROM stock_valuation_daily
                WHERE instrument_id IN ({inst_ph}) AND trade_day <= ?
                GROUP BY instrument_id
            ) latest ON v.instrument_id = latest.instrument_id AND v.trade_day = latest.max_day
            ORDER BY v.publication_id DESC
            """,
            [*inst_ids, effective_date],
        ).fetchall()
        val_map: dict[str, dict[str, Any]] = {}
        for r in val_rows:
            iid = str(r["instrument_id"])
            if iid not in val_map:
                val_map[iid] = {
                    "pe_ttm": float(r["pe_ttm"]) if r["pe_ttm"] is not None else None,
                    "pb": float(r["pb"]) if r["pb"] is not None else None,
                }

        # 4. Latest financial report <= effective_date (respect notice_date if present, else report_period)
        fin_rows = conn.execute(
            f"""
            SELECT instrument_id, report_period, notice_date, weighted_roe_pct
            FROM stock_financial_current
            WHERE instrument_id IN ({inst_ph})
              AND COALESCE(NULLIF(notice_date, ''), report_period) <= ?
            ORDER BY report_period DESC, publication_id DESC
            """,
            [*inst_ids, effective_date],
        ).fetchall()
        fin_map: dict[str, dict[str, Any]] = {}
        for r in fin_rows:
            iid = str(r["instrument_id"])
            if iid not in fin_map:
                fin_map[iid] = {
                    "report_period": str(r["report_period"]),
                    "weighted_roe_pct": float(r["weighted_roe_pct"]) if r["weighted_roe_pct"] is not None else None,
                }

        # 5. Latest mainflow <= effective_date
        mf_rows = conn.execute(
            f"""
            SELECT m.instrument_id, m.trade_day, m.main_net_amount, m.main_net_ratio
            FROM stock_mainflow_daily m
            INNER JOIN (
                SELECT instrument_id, MAX(trade_day) AS max_day
                FROM stock_mainflow_daily
                WHERE instrument_id IN ({inst_ph}) AND trade_day <= ?
                GROUP BY instrument_id
            ) latest ON m.instrument_id = latest.instrument_id AND m.trade_day = latest.max_day
            ORDER BY m.publication_id DESC
            """,
            [*inst_ids, effective_date],
        ).fetchall()
        mf_map: dict[str, dict[str, Any]] = {}
        for r in mf_rows:
            iid = str(r["instrument_id"])
            if iid not in mf_map:
                mf_map[iid] = {
                    "main_net_amount": float(r["main_net_amount"]) if r["main_net_amount"] is not None else None,
                    "main_net_ratio": float(r["main_net_ratio"]) if r["main_net_ratio"] is not None else None,
                }
    finally:
        conn.close()

    selected_items: list[dict[str, Any]] = []
    excluded_items: list[dict[str, Any]] = []

    for c6 in candidate_codes6:
        exp_info = exposure_map.get(c6) if source_type == "domain_theme" else None
        exp_weight = exp_info.get("exposure_weight") if exp_info else None
        exp_tier = exp_info.get("exposure_tier") if exp_info else None
        mapped = code6_to_inst.get(c6)
        if not mapped:
            excluded_items.append(
                {
                    "stock_code": c6,
                    "name": c6,
                    "exposure_weight": exp_weight,
                    "exposure_tier": exp_tier,
                    "reasons": ["not_in_a_share_identity"],
                }
            )
            continue
        iid, name = mapped
        reasons: list[str] = []
        is_st = iid in st_set
        daily = daily_map.get(iid) or {}
        val = val_map.get(iid) or {}
        fin = fin_map.get(iid) or {}
        mf = mf_map.get(iid) or {}

        if source_type == "domain_theme" and threshold_val is not None:
            if exp_weight is None or float(exp_weight) < threshold_val:
                reasons.append("exposure_weight_filtered")
        if exclude_st and is_st:
            reasons.append("st_excluded")
        if daily.get("close") is None:
            reasons.append("no_daily_price")
        if pe_ttm_max is not None:
            pe = val.get("pe_ttm")
            if pe is None or pe <= 0 or pe > float(pe_ttm_max):
                reasons.append("pe_ttm_filtered")
        if roe_min is not None:
            roe = fin.get("weighted_roe_pct")
            if roe is None or roe < float(roe_min):
                reasons.append("roe_filtered")
        if main_net_ratio_min is not None:
            mnr = mf.get("main_net_ratio")
            if mnr is None or mnr < float(main_net_ratio_min):
                reasons.append("mainflow_filtered")

        record = {
            "stock_code": c6,
            "instrument_id": iid,
            "name": name,
            "is_st": is_st,
            "trade_day": daily.get("trade_day"),
            "close": daily.get("close"),
            "amount_yuan": daily.get("amount_yuan"),
            "pe_ttm": val.get("pe_ttm"),
            "weighted_roe_pct": fin.get("weighted_roe_pct"),
            "main_net_ratio": mf.get("main_net_ratio"),
            "exposure_weight": exp_weight,
            "exposure_tier": exp_tier,
        }
        if reasons:
            excluded_items.append({**record, "reasons": reasons})
        else:
            selected_items.append(record)

    # Sort selected items by latest amount_yuan descending for liquidity relevance, then cap at max_symbols
    selected_items.sort(key=lambda item: float(item.get("amount_yuan") or 0.0), reverse=True)
    if len(selected_items) > max_symbols:
        overflow = selected_items[max_symbols:]
        selected_items = selected_items[:max_symbols]
        for item in overflow:
            excluded_items.append({**item, "reasons": ["capped_by_max_symbols"]})

    return {
        "source_type": source_type,
        "entry_date": effective_date,
        "source_meta": source_meta,
        "symbols": [item["stock_code"] for item in selected_items],
        "selected_count": len(selected_items),
        "candidate_count": len(candidate_codes6),
        "excluded_count": len(excluded_items),
        "selected_items": selected_items,
        "excluded_items": excluded_items[:80],
        "revision_boundary": "current_revision (估值/财务/主力均只读 qdc_market.sqlite，严格 <= entry_date，0 未来数据)",
    }


def get_domain_qdc_coverage(domain_id: str, *, min_exposure_weight: float | None = None) -> dict[str, Any]:
    """Read-only verification of a domain's mapped A-share stocks against qdc_market.sqlite."""
    codes6 = _collect_domain_stock_codes(domain_id, min_exposure_weight=min_exposure_weight)
    market_db = get_market_db_path(configured_only=True)
    if market_db is None or not market_db.is_file():
        return {
            "domain_id": domain_id,
            "store_ready": False,
            "total_stocks": len(codes6),
            "daily_covered_count": 0,
            "daily_coverage_pct": 0.0,
            "financial_covered_count": 0,
            "financial_coverage_pct": 0.0,
            "latest_trade_day": None,
            "latest_report_period": None,
            "missing_daily": codes6,
            "missing_financial": codes6,
            "source_note": "本地 qdc_market.sqlite 未配置或不可用（只读核验，0 外部抓取）",
        }

    if not codes6:
        return {
            "domain_id": domain_id,
            "store_ready": True,
            "total_stocks": 0,
            "daily_covered_count": 0,
            "daily_coverage_pct": 0.0,
            "financial_covered_count": 0,
            "financial_coverage_pct": 0.0,
            "latest_trade_day": None,
            "latest_report_period": None,
            "missing_daily": [],
            "missing_financial": [],
            "source_note": "该领域尚未配置 A 股成分映射（只读核验 qdc_market.sqlite，0 写库）",
        }

    conn = connect_ro(market_db)
    try:
        ph = ",".join("?" for _ in codes6)
        id_rows = conn.execute(
            f"SELECT instrument_id, code6 FROM instrument_identity WHERE code6 IN ({ph}) AND is_a_share = 1 ORDER BY publication_id DESC",
            codes6,
        ).fetchall()
        c6_to_iid: dict[str, str] = {}
        for r in id_rows:
            c6 = str(r["code6"])
            if c6 not in c6_to_iid:
                c6_to_iid[c6] = str(r["instrument_id"])
        iids = list(c6_to_iid.values())
        daily_set: set[str] = set()
        fin_set: set[str] = set()
        latest_trade_day: str | None = None
        latest_report_period: str | None = None

        if iids:
            iph = ",".join("?" for _ in iids)
            d_rows = conn.execute(
                f"SELECT instrument_id, MAX(trade_day) AS max_day FROM stock_daily WHERE instrument_id IN ({iph}) GROUP BY instrument_id",
                iids,
            ).fetchall()
            for r in d_rows:
                daily_set.add(str(r["instrument_id"]))
                md = str(r["max_day"] or "")
                if md and (latest_trade_day is None or md > latest_trade_day):
                    latest_trade_day = md

            f_rows = conn.execute(
                f"SELECT instrument_id, MAX(report_period) AS max_rp FROM stock_financial_current WHERE instrument_id IN ({iph}) GROUP BY instrument_id",
                iids,
            ).fetchall()
            for r in f_rows:
                fin_set.add(str(r["instrument_id"]))
                mr = str(r["max_rp"] or "")
                if mr and (latest_report_period is None or mr > latest_report_period):
                    latest_report_period = mr
    finally:
        conn.close()

    missing_daily = [c for c in codes6 if c not in c6_to_iid or c6_to_iid[c] not in daily_set]
    missing_financial = [c for c in codes6 if c not in c6_to_iid or c6_to_iid[c] not in fin_set]
    total = len(codes6)
    daily_cov = total - len(missing_daily)
    fin_cov = total - len(missing_financial)

    return {
        "domain_id": domain_id,
        "store_ready": True,
        "total_stocks": total,
        "daily_covered_count": daily_cov,
        "daily_coverage_pct": round(daily_cov / total * 100.0, 2) if total else 0.0,
        "financial_covered_count": fin_cov,
        "financial_coverage_pct": round(fin_cov / total * 100.0, 2) if total else 0.0,
        "latest_trade_day": latest_trade_day,
        "latest_report_period": latest_report_period,
        "missing_daily": missing_daily[:30],
        "missing_financial": missing_financial[:30],
        "source_note": "只读核验本地 qdc_market.sqlite（0 写库、0 外部抓取）",
    }
