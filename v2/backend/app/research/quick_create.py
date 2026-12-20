"""Zero-LLM quick creation of research hypothesis events backed by QDC market store (SOP 21 R0).

Reuses existing ``research_event_v2`` and ``research_basket_v2`` tables (0 new tables),
stamps ``universe_snapshot_id='qdc_native_all_a'`` / ``scope_status='qdc_native'``,
and produces records immediately ready for T+5/10/20 ``hfq`` settlement via
``POST /api/v2/research/events/{id}/settle``.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timezone
from typing import Any, Literal

from app.db.connection import get_market_db_path
from app.platform_data.market_store import connect_ro
from app.research.service import (
    DEFAULT_BENCHMARK_NAME,
    DEFAULT_BENCHMARK_SYMBOL,
    _persist_event,
    get_research_event,
)
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
)

SourceSurface = Literal["stock", "backtest", "domain", "manual"]
_ALLOWED_SURFACES = frozenset({"stock", "backtest", "domain", "manual"})
_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: str) -> str | None:
    match = _CODE6_RE.search(str(raw or "").strip())
    return match.group(1) if match else None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def quick_create_research_event(
    *,
    title: str,
    symbols: list[str],
    hypothesis_note: str = "",
    source_surface: SourceSurface = "manual",
    domain_id: str | None = None,
    theme_id: str | None = None,
    entry_date: str | None = None,
    benchmark_symbol: str | None = DEFAULT_BENCHMARK_SYMBOL,
    benchmark_name: str | None = DEFAULT_BENCHMARK_NAME,
) -> dict[str, Any]:
    """Validate symbols read-only against qdc_market.sqlite and idempotently persist a research hypothesis."""
    clean_title = str(title or "").strip()
    if not clean_title:
        raise ValueError("title is required")
    if len(clean_title) > 200:
        raise ValueError("title must be <= 200 characters")

    clean_surface = str(source_surface or "manual").strip().lower()
    if clean_surface not in _ALLOWED_SURFACES:
        raise ValueError(f"Unsupported source_surface: {source_surface}")

    normalized_codes: list[str] = []
    seen_codes: set[str] = set()
    invalid_inputs: list[str] = []
    for raw_sym in symbols or []:
        code6 = _extract_code6(str(raw_sym))
        if not code6:
            invalid_inputs.append(str(raw_sym))
            continue
        if code6 not in seen_codes:
            seen_codes.add(code6)
            normalized_codes.append(code6)

    if invalid_inputs:
        raise ValueError(f"Invalid A-share symbol format: {', '.join(invalid_inputs[:5])}")
    if not normalized_codes:
        raise ValueError("At least 1 valid A-share symbol is required")
    if len(normalized_codes) > 50:
        raise ValueError("At most 50 symbols are supported per research hypothesis")

    market_db = get_market_db_path(configured_only=True)
    if market_db is None or not market_db.is_file():
        raise ValueError("qdc_market.sqlite is not configured or unavailable")

    clean_domain = str(domain_id or "").strip() or None
    clean_theme = str(theme_id or "").strip() or None
    clean_note = str(hypothesis_note or "").strip()[:2000]

    conn = connect_ro(market_db)
    try:
        if entry_date:
            raw_date = str(entry_date).strip()[:10]
            try:
                effective_date = date.fromisoformat(raw_date).isoformat()
            except ValueError as exc:
                raise ValueError(f"Invalid entry_date: {entry_date}") from exc
        else:
            row = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
            effective_date = str(row[0])[:10] if row and row[0] else ""
            if not effective_date:
                raise ValueError("Unable to determine latest trade_day from qdc_market.sqlite")

        placeholders = ",".join("?" for _ in normalized_codes)
        id_rows = conn.execute(
            f"""
            SELECT instrument_id, code6, name
            FROM instrument_identity
            WHERE code6 IN ({placeholders}) AND is_a_share = 1
            ORDER BY publication_id DESC
            """,
            normalized_codes,
        ).fetchall()
        identity_map: dict[str, dict[str, str]] = {}
        for row in id_rows:
            c6 = str(row["code6"])
            if c6 not in identity_map:
                identity_map[c6] = {
                    "instrument_id": str(row["instrument_id"]),
                    "name": str(row["name"] or c6),
                }

        unknown_codes = [c6 for c6 in normalized_codes if c6 not in identity_map]
        if unknown_codes:
            raise ValueError(
                f"Unknown A-share symbols in qdc_market.sqlite: {', '.join(unknown_codes[:10])}"
            )

        inst_ids = [identity_map[c6]["instrument_id"] for c6 in normalized_codes]
        inst_ph = ",".join("?" for _ in inst_ids)
        bar_rows = conn.execute(
            f"""
            SELECT d.instrument_id, d.trade_day, d.close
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
        adj_rows = conn.execute(
            f"""
            SELECT a.instrument_id, a.effective_day, a.hfq_factor
            FROM stock_adj_factor a
            WHERE a.instrument_id IN ({inst_ph}) AND a.effective_day <= ?
            ORDER BY a.effective_day DESC, a.publication_id DESC
            """,
            [*inst_ids, effective_date],
        ).fetchall()
        adj_map: dict[str, float] = {}
        for row in adj_rows:
            iid = str(row["instrument_id"])
            if iid not in adj_map and row["hfq_factor"] is not None:
                adj_map[iid] = float(row["hfq_factor"])

        price_map: dict[str, dict[str, Any]] = {}
        for row in bar_rows:
            iid = str(row["instrument_id"])
            if iid not in price_map:
                raw_close = float(row["close"]) if row["close"] is not None else None
                hfq_factor = adj_map.get(iid)
                close_hfq = (
                    round(raw_close * hfq_factor, 6)
                    if raw_close is not None and hfq_factor is not None
                    else raw_close
                )
                price_map[iid] = {
                    "trade_day": str(row["trade_day"]),
                    "close_raw": raw_close,
                    "hfq_factor": hfq_factor,
                    "close_hfq": close_hfq,
                }
    finally:
        conn.close()

    idempotency_key = (
        f"quick_create:{clean_surface}:{effective_date}:"
        f"{clean_domain or ''}:{clean_theme or ''}:{clean_title}:"
        f"{','.join(sorted(normalized_codes))}"
    )
    research_event_id = f"re_qc_{hashlib.sha256(idempotency_key.encode('utf-8')).hexdigest()[:20]}"

    existing = get_research_event(research_event_id)
    if existing.get("ok"):
        data = dict(existing.get("data") or {})
        data.update(
            {
                "created": False,
                "already_exists": True,
                "idempotency_key": idempotency_key,
                "llm_calls": 0,
            }
        )
        return {"ok": True, "data": data, "error": None}

    n = len(normalized_codes)
    base_weight = round(1.0 / n, 6)
    basket: list[dict[str, Any]] = []
    weight_acc = 0.0
    for idx, c6 in enumerate(normalized_codes):
        ident = identity_map[c6]
        price_info = price_map.get(ident["instrument_id"]) or {}
        weight = round(1.0 - weight_acc, 6) if idx == n - 1 else base_weight
        weight_acc += weight
        entry_price = price_info.get("close_hfq")
        if entry_price is None:
            entry_price = price_info.get("close_raw")
        basket.append(
            {
                "stock_code": c6,
                "stock_name": ident["name"],
                "weight": weight,
                "entry_trade_date": effective_date,
                "entry_price": entry_price,
                "selection_reason": {
                    "method": "quick_create",
                    "source_surface": clean_surface,
                    "instrument_id": ident["instrument_id"],
                    "baseline_trade_day": price_info.get("trade_day"),
                    "baseline_close_raw": price_info.get("close_raw"),
                    "baseline_close_hfq": price_info.get("close_hfq"),
                },
            }
        )

    now_iso = _utc_now_iso()
    universe_scope = {
        "status": QDC_NATIVE_SCOPE_STATUS,
        "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        "snapshot": None,
        "is_strict": True,
        "resolution_mode": "qdc_native",
    }
    event = {
        "research_event_id": research_event_id,
        "event_time": f"{effective_date}T15:00:00+08:00",
        "event_type": "quick_hypothesis",
        "domain_id": clean_domain,
        "theme_id": clean_theme,
        "chain_node_id": clean_theme,
        "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
        "scope_status": QDC_NATIVE_SCOPE_STATUS,
        "universe_scope": universe_scope,
        "source_score_record_key": None,
        "user_note": clean_note or clean_title,
        "status": "active",
        "metadata": {
            "title": clean_title,
            "theme_name": clean_title,
            "hypothesis_note": clean_note,
            "source_surface": clean_surface,
            "weight_mode": "equal",
            "stock_limit": n,
            "benchmark_symbol": benchmark_symbol or DEFAULT_BENCHMARK_SYMBOL,
            "benchmark_name": benchmark_name or DEFAULT_BENCHMARK_NAME,
            "idempotency_key": idempotency_key,
            "returns_deferred": True,
            "pricing_mode": "hfq",
            "settlement_status": "pending",
            "llm_calls": 0,
        },
        "created_at": now_iso,
    }
    _persist_event(event, basket)

    return {
        "ok": True,
        "data": {
            "event": event,
            "basket": basket,
            "returns": [],
            "created": True,
            "already_exists": False,
            "idempotency_key": idempotency_key,
            "llm_calls": 0,
        },
        "error": None,
    }


__all__ = ["quick_create_research_event"]
