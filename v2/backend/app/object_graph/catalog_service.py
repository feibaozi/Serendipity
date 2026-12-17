"""Read-only Global Standard Object Catalog & Panorama service (SOP 18 Package G1).

Strictly read-only projection over ``standard_object_v2``, ``matching_network_snapshot_v2``,
``domain_node_binding_v2``, ``object_profile_snapshot_v2``, ``object_navigation_card_v2``,
``news_navigation_pair_v2``, ``news_policy_raw_v2``, and optional ``qdc_market.sqlite``.
Adheres to ADR-05 (read-only text projection, never mutates scores) and ``llm_calls == 0``.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, get_market_db_path
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.object_graph.network import read_network
from app.object_graph.repository import object_row
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_store

_CODE6_RE = re.compile(r"\b(\d{6})\b")


def _table_exists(conn: Any, table_name: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        is not None
    )


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _summarize_card(raw_answer: str | None) -> str:
    text = str(raw_answer or "").strip()
    if not text:
        return ""
    parsed = _json_load(text, None)
    if isinstance(parsed, dict):
        for key in ("summary", "overview", "card_summary", "core_logic", "definition", "description"):
            val = parsed.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()[:280]
        parts = [str(v).strip() for v in parsed.values() if isinstance(v, str) and v.strip()]
        if parts:
            return "；".join(parts)[:280]
    return text[:280]


def _load_latest_cards(conn: Any) -> dict[str, dict[str, Any]]:
    if not _table_exists(conn, "object_navigation_card_v2"):
        return {}
    rows = conn.execute(
        """
        SELECT card_key, object_id, profile_version, content_hash, contract_version,
               status, claimed_at, raw_answer
        FROM object_navigation_card_v2
        WHERE status = 'succeeded'
        ORDER BY profile_version DESC, claimed_at DESC
        """
    ).fetchall()
    cards: dict[str, dict[str, Any]] = {}
    for row in rows:
        oid = str(row["object_id"])
        if oid not in cards:
            raw_answer = str(row["raw_answer"] or "")
            cards[oid] = {
                "card_key": str(row["card_key"]),
                "profile_version": int(row["profile_version"]),
                "contract_version": str(row["contract_version"]),
                "claimed_at": str(row["claimed_at"] or ""),
                "summary": _summarize_card(raw_answer),
                "parsed": _json_load(raw_answer, None),
                "raw_answer": raw_answer,
            }
    return cards


def _load_recent_news_counts(conn: Any, *, window_days: int = 7) -> dict[str, int]:
    if not (_table_exists(conn, "news_navigation_pair_v2") and _table_exists(conn, "news_policy_raw_v2")):
        return {}
    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=window_days)).date().isoformat()
    rows = conn.execute(
        """
        SELECT p.object_id, COUNT(DISTINCT p.news_id) AS cnt
        FROM news_navigation_pair_v2 p
        JOIN news_policy_raw_v2 n ON n.news_id = p.news_id
        WHERE COALESCE(NULLIF(substr(n.published_at, 1, 10), ''), n.event_date, substr(n.fetched_at, 1, 10)) >= ?
        GROUP BY p.object_id
        """,
        (cutoff_date,),
    ).fetchall()
    return {str(r["object_id"]): int(r["cnt"] or 0) for r in rows}


def _safe_read_network(conn: Any) -> dict[str, Any] | None:
    if not _table_exists(conn, "matching_network_snapshot_v2"):
        return None
    try:
        return read_network(conn)
    except (LookupError, ValueError):
        row = conn.execute(
            "SELECT revision, network_id, payload_json, created_at FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        payload = _json_load(row["payload_json"], None)
        if not isinstance(payload, dict):
            return None
        return {
            "network_id": str(row["network_id"]),
            "revision": int(row["revision"]),
            "created_at": str(row["created_at"] or ""),
            **payload,
        }


def list_object_catalog(
    *,
    kind: str | None = None,
    domain_id: str | None = None,
    q: str | None = None,
    has_recent_news: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Read-only searchable catalog of all standard objects with bindings, degree, cards & 7d news."""
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    kind_filter = str(kind or "").strip() or None
    domain_filter = str(domain_id or "").strip() or None
    query_text = str(q or "").strip().lower()

    conn = get_conn()
    try:
        if not _table_exists(conn, "standard_object_v2"):
            return {
                "network_id": None,
                "network_revision": None,
                "total": 0,
                "limit": safe_limit,
                "offset": safe_offset,
                "kind_counts": {},
                "domain_counts": {},
                "items": [],
                "llm_calls": 0,
            }

        obj_rows = conn.execute(
            "SELECT * FROM standard_object_v2 ORDER BY updated_at DESC, object_id ASC"
        ).fetchall()
        objects = [object_row(r) for r in obj_rows if r is not None]

        bindings_by_obj: dict[str, list[dict[str, Any]]] = {}
        if _table_exists(conn, "domain_node_binding_v2"):
            b_rows = conn.execute(
                """
                SELECT binding_id, domain_id, node_id, object_id, config_hash, reason
                FROM domain_node_binding_v2
                WHERE ended_at IS NULL
                ORDER BY domain_id ASC, node_id ASC
                """
            ).fetchall()
            for row in b_rows:
                bindings_by_obj.setdefault(str(row["object_id"]), []).append(
                    {
                        "binding_id": str(row["binding_id"]),
                        "domain_id": str(row["domain_id"]),
                        "node_id": str(row["node_id"]),
                        "config_hash": str(row["config_hash"]),
                        "reason": str(row["reason"] or ""),
                    }
                )

        network = _safe_read_network(conn)
        in_degree: dict[str, int] = {}
        out_degree: dict[str, int] = {}
        if network:
            for edge in (network.get("graph") or {}).get("edges") or []:
                src = str(edge.get("source") or "")
                tgt = str(edge.get("target") or "")
                if src:
                    out_degree[src] = out_degree.get(src, 0) + 1
                if tgt:
                    in_degree[tgt] = in_degree.get(tgt, 0) + 1

        cards = _load_latest_cards(conn)
        recent_news_counts = _load_recent_news_counts(conn, window_days=7)
    finally:
        conn.close()

    kind_counts: dict[str, int] = {}
    domain_counts: dict[str, int] = {}
    enriched: list[dict[str, Any]] = []

    for obj in objects:
        oid = str(obj["object_id"])
        obj_kind = str(obj["kind"])
        kind_counts[obj_kind] = kind_counts.get(obj_kind, 0) + 1
        bindings = bindings_by_obj.get(oid, [])
        domain_ids = sorted({b["domain_id"] for b in bindings})
        for did in domain_ids:
            domain_counts[did] = domain_counts.get(did, 0) + 1

        news_7d = int(recent_news_counts.get(oid, 0))
        ind = int(in_degree.get(oid, 0))
        outd = int(out_degree.get(oid, 0))
        card = cards.get(oid)

        item = {
            "object_id": oid,
            "kind": obj_kind,
            "name": str(obj["name"]),
            "definition": str(obj["definition"]),
            "aliases": list(obj.get("aliases") or []),
            "bindings": bindings,
            "domain_ids": domain_ids,
            "binding_count": len(bindings),
            "in_degree": ind,
            "out_degree": outd,
            "relation_degree": ind + outd,
            "card_summary": card["summary"] if card else "",
            "recent_news_7d_count": news_7d,
            "has_recent_news": news_7d > 0,
            "updated_at": str(obj.get("updated_at") or ""),
        }

        if kind_filter and obj_kind != kind_filter:
            continue
        if domain_filter and domain_filter not in domain_ids:
            continue
        if has_recent_news is True and news_7d <= 0:
            continue
        if has_recent_news is False and news_7d > 0:
            continue
        if query_text:
            haystack = " ".join(
                [
                    oid,
                    item["name"],
                    item["definition"],
                    " ".join(str(a) for a in item["aliases"]),
                    item["card_summary"],
                ]
            ).lower()
            if query_text not in haystack:
                continue
        enriched.append(item)

    enriched.sort(
        key=lambda row: (row["recent_news_7d_count"], row["relation_degree"], row["binding_count"], row["name"]),
        reverse=True,
    )
    total = len(enriched)
    page = enriched[safe_offset : safe_offset + safe_limit]

    return {
        "network_id": network.get("network_id") if network else None,
        "network_revision": network.get("revision") if network else None,
        "total": total,
        "limit": safe_limit,
        "offset": safe_offset,
        "kind_counts": kind_counts,
        "domain_counts": domain_counts,
        "items": page,
        "llm_calls": 0,
    }


def _extract_associated_code6(
    obj: dict[str, Any],
    bindings: list[dict[str, Any]],
) -> list[str]:
    codes: list[str] = []
    seen: set[str] = set()

    def _add(raw: Any) -> None:
        text = str(raw or "").strip()
        for match in _CODE6_RE.findall(text):
            if match not in seen:
                seen.add(match)
                codes.append(match)

    identity = obj.get("identity") or {}
    if isinstance(identity, dict):
        for key in ("code6", "ticker", "symbol", "registry_id", "stock_code"):
            if identity.get(key):
                _add(identity.get(key))

    chain_cache: dict[str, dict[str, list[str]]] = {}
    for binding in bindings:
        did = str(binding.get("domain_id") or "")
        nid = str(binding.get("node_id") or "")
        if not did or not nid:
            continue
        if did not in chain_cache:
            try:
                chain = load_domain_chain(did)
                chain_cache[did] = {
                    str(n.get("node_id")): [str(c).strip() for c in (n.get("a_share_tickers") or []) if str(c).strip()]
                    for n in flatten_chain_nodes(chain)
                }
            except (FileNotFoundError, ValueError):
                chain_cache[did] = {}
        for ticker in chain_cache[did].get(nid) or []:
            _add(ticker)

    return codes[:12]


def _load_associated_stock_quotes(
    code6_list: list[str],
    *,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    if not code6_list:
        return []
    resolved_store = Path(store_path).resolve() if store_path is not None else get_market_db_path(configured_only=True)
    if resolved_store is None or not resolved_store.exists():
        return []

    from app.scoring.stock_fact_v3 import compute_stock_fact_v3

    conn = connect_ro(_resolve_store(resolved_store))
    try:
        placeholders = ",".join("?" for _ in code6_list)
        id_rows = conn.execute(
            f"""
            SELECT code6, instrument_id, name, publication_id
            FROM instrument_identity
            WHERE code6 IN ({placeholders}) AND is_a_share = 1
            ORDER BY code6 ASC, publication_id DESC
            """,
            code6_list,
        ).fetchall()
        meta_by_code: dict[str, dict[str, str]] = {}
        for row in id_rows:
            c6 = str(row["code6"])
            if c6 not in meta_by_code:
                meta_by_code[c6] = {
                    "code6": c6,
                    "symbol": str(row["instrument_id"]),
                    "stock_name": str(row["name"] or ""),
                }

        results: list[dict[str, Any]] = []
        for code6 in code6_list:
            meta = meta_by_code.get(code6)
            if not meta:
                continue
            inst = meta["symbol"]
            bars = conn.execute(
                """
                SELECT trade_day, close, amount_yuan, publication_id
                FROM stock_daily
                WHERE instrument_id = ?
                ORDER BY trade_day DESC, publication_id DESC
                LIMIT 10
                """,
                (inst,),
            ).fetchall()
            dedup_bars: list[dict[str, Any]] = []
            seen_days: set[str] = set()
            for bar in bars:
                tday = str(bar["trade_day"])
                if tday not in seen_days:
                    seen_days.add(tday)
                    dedup_bars.append(dict(bar))
            latest_bar = dedup_bars[0] if dedup_bars else None
            prev_bar = dedup_bars[1] if len(dedup_bars) >= 2 else None
            latest_close = float(latest_bar["close"]) if latest_bar and latest_bar["close"] is not None else None
            prev_close = float(prev_bar["close"]) if prev_bar and prev_bar["close"] is not None else None
            pct_1d = (
                round((latest_close / prev_close - 1.0) * 100.0, 2)
                if latest_close is not None and prev_close is not None and prev_close > 0
                else None
            )
            latest_day = str(latest_bar["trade_day"]) if latest_bar else None
            fact_v3_summary: dict[str, Any] | None = None
            if latest_day:
                try:
                    v3 = compute_stock_fact_v3(code6, latest_day, store_path=resolved_store)
                    fact_v3_summary = {
                        "score_version": v3.get("score_version"),
                        "total_score": v3.get("total_score"),
                        "rating": v3.get("rating"),
                        "quality_status": v3.get("quality_status"),
                    }
                except Exception:
                    fact_v3_summary = None

            results.append(
                {
                    "code6": code6,
                    "symbol": inst,
                    "stock_name": meta["stock_name"],
                    "trade_date": latest_day,
                    "latest_close": round(latest_close, 4) if latest_close is not None else None,
                    "pct_1d": pct_1d,
                    "amount_yuan": (
                        round(float(latest_bar["amount_yuan"]), 2)
                        if latest_bar and latest_bar["amount_yuan"] is not None
                        else None
                    ),
                    "stock_fact_v3": fact_v3_summary,
                }
            )
        return results
    finally:
        conn.close()


def get_object_panorama(
    object_id: str,
    *,
    news_limit: int = 20,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only full panorama for a single standard object (ADR-05, llm_calls == 0)."""
    oid = str(object_id or "").strip()
    if not oid:
        raise ValueError("object_id is required")
    safe_news_limit = max(1, min(int(news_limit), 100))

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM standard_object_v2 WHERE object_id = ?", (oid,)).fetchone()
        obj = object_row(row)
        if obj is None:
            raise LookupError("standard_object_not_found")

        # Latest versioned mother profile
        profile_row = (
            conn.execute(
                """
                SELECT version, profile_hash, content_json, created_at
                FROM object_profile_snapshot_v2
                WHERE object_id = ?
                ORDER BY version DESC
                LIMIT 1
                """,
                (oid,),
            ).fetchone()
            if _table_exists(conn, "object_profile_snapshot_v2")
            else None
        )
        profile: dict[str, Any] | None = None
        if profile_row is not None:
            content = _json_load(profile_row["content_json"], {})
            profile = {
                "version": int(profile_row["version"]),
                "profile_hash": str(profile_row["profile_hash"]),
                "created_at": str(profile_row["created_at"] or ""),
                "claims": list(content.get("claims") or []),
                "sources": list(content.get("sources") or []),
            }

        # Latest navigation card
        cards = _load_latest_cards(conn)
        card = cards.get(oid)

        # Active cross-domain bindings
        bindings: list[dict[str, Any]] = []
        if _table_exists(conn, "domain_node_binding_v2"):
            b_rows = conn.execute(
                """
                SELECT binding_id, domain_id, node_id, config_hash,
                       research_profile_json, reason, created_at
                FROM domain_node_binding_v2
                WHERE object_id = ? AND ended_at IS NULL
                ORDER BY domain_id ASC, node_id ASC
                """,
                (oid,),
            ).fetchall()
            for b in b_rows:
                bindings.append(
                    {
                        "binding_id": str(b["binding_id"]),
                        "domain_id": str(b["domain_id"]),
                        "node_id": str(b["node_id"]),
                        "config_hash": str(b["config_hash"]),
                        "research_profile": _json_load(b["research_profile_json"], {}),
                        "reason": str(b["reason"] or ""),
                        "created_at": str(b["created_at"] or ""),
                    }
                )

        # 1-hop directed business relation neighbors from latest published network
        network = _safe_read_network(conn)
        name_lookup: dict[str, dict[str, str]] = {}
        for r in conn.execute("SELECT object_id, name, kind FROM standard_object_v2").fetchall():
            name_lookup[str(r["object_id"])] = {"name": str(r["name"]), "kind": str(r["kind"])}

        upstream: list[dict[str, Any]] = []
        downstream: list[dict[str, Any]] = []
        if network:
            for edge in (network.get("graph") or {}).get("edges") or []:
                src = str(edge.get("source") or "")
                tgt = str(edge.get("target") or "")
                if tgt == oid:
                    peer = name_lookup.get(src, {"name": src, "kind": "unknown"})
                    upstream.append(
                        {
                            "edge_id": str(edge.get("id") or ""),
                            "object_id": src,
                            "name": peer["name"],
                            "kind": peer["kind"],
                            "relation_kind": str(edge.get("kind") or ""),
                            "role_type": edge.get("role_type"),
                            "polarity": edge.get("polarity"),
                            "lag": edge.get("lag"),
                            "mechanism": str(edge.get("mechanism") or ""),
                            "condition": str(edge.get("condition") or ""),
                        }
                    )
                elif src == oid:
                    peer = name_lookup.get(tgt, {"name": tgt, "kind": "unknown"})
                    downstream.append(
                        {
                            "edge_id": str(edge.get("id") or ""),
                            "object_id": tgt,
                            "name": peer["name"],
                            "kind": peer["kind"],
                            "relation_kind": str(edge.get("kind") or ""),
                            "role_type": edge.get("role_type"),
                            "polarity": edge.get("polarity"),
                            "lag": edge.get("lag"),
                            "mechanism": str(edge.get("mechanism") or ""),
                            "condition": str(edge.get("condition") or ""),
                        }
                    )

        # Recent frozen news timeline (ADR-05 read-only projection)
        recent_news: list[dict[str, Any]] = []
        if _table_exists(conn, "news_navigation_pair_v2") and _table_exists(conn, "news_policy_raw_v2"):
            n_rows = conn.execute(
                """
                SELECT p.news_id, p.label, n.title, n.summary, n.published_at,
                       n.event_date, n.source, n.source_id, n.url
                FROM news_navigation_pair_v2 p
                JOIN news_policy_raw_v2 n ON n.news_id = p.news_id
                WHERE p.object_id = ?
                ORDER BY COALESCE(n.published_at, n.event_date, n.fetched_at) DESC
                LIMIT ?
                """,
                (oid, safe_news_limit),
            ).fetchall()
            for nr in n_rows:
                recent_news.append(
                    {
                        "news_id": str(nr["news_id"]),
                        "label": str(nr["label"] or ""),
                        "title": str(nr["title"] or ""),
                        "summary": str(nr["summary"] or ""),
                        "published_at": nr["published_at"],
                        "event_date": nr["event_date"],
                        "source": nr["source"] or nr["source_id"],
                        "url": nr["url"],
                    }
                )
    finally:
        conn.close()

    associated_codes = _extract_associated_code6(obj, bindings)
    associated_stocks = _load_associated_stock_quotes(associated_codes, store_path=store_path)

    return {
        "object": obj,
        "profile": profile,
        "card": card,
        "bindings": bindings,
        "relations": {
            "network_id": network.get("network_id") if network else None,
            "network_revision": network.get("revision") if network else None,
            "upstream": upstream,
            "downstream": downstream,
            "in_degree": len(upstream),
            "out_degree": len(downstream),
        },
        "associated_stocks": associated_stocks,
        "recent_news": recent_news,
        "adr_05_notice": "本全景视图为严格只读投影，不修改任何题材或个股量化评分。",
        "llm_calls": 0,
    }


__all__ = ["get_object_panorama", "list_object_catalog"]
