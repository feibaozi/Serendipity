"""Local scan reservations and private artifacts in the existing research ledger."""
from contextlib import closing
from datetime import date, datetime, time
import json
from math import isfinite
from pathlib import Path
import sqlite3

from . import chain_budget, intraday_trade_window, intraday_window, project_closure
from .planning import canonical, seal


def _operation(intent):
    op = intent.get("op")
    if op == "members" and intent.keys() == {"op", "day", "industry"}:
        args = (date.fromisoformat(intent["day"]), intent["industry"])
        if not isinstance(args[1], str) or not 1 <= len(args[1]) <= 32:
            raise ValueError("invalid industry")
        return intraday_window.quote_members, intraday_window.member_snapshot, args, "symbols"
    if op == "minute_window" and intent.keys() == {"op", "table", "day", "start", "end", "symbols"}:
        args = (intent["table"], date.fromisoformat(intent["day"]), time.fromisoformat(intent["start"]),
                time.fromisoformat(intent["end"]), intent["symbols"])
        return intraday_window.quote_minute_window, intraday_window.minute_window, args, "rows"
    if op == "trade_window" and intent.keys() == {"op", "day", "start", "end", "codes"}:
        args = (date.fromisoformat(intent["day"]), time.fromisoformat(intent["start"]),
                time.fromisoformat(intent["end"]), intent["codes"])
        return intraday_trade_window.quote_count_window, intraday_trade_window.count_window, args, "trade_counts"
    if op == "trade_candidates" and intent.keys() == {"op", "day", "start", "end"}:
        args = (date.fromisoformat(intent["day"]), time.fromisoformat(intent["start"]),
                time.fromisoformat(intent["end"]))
        return intraday_trade_window.quote_candidates, intraday_trade_window.discover_candidates, args, "trade_candidates"
    raise ValueError("unsupported local read or unexpected parameters")


class ResearchChainExpired(ValueError):
    """The authorized time window ended before the requested local operation."""


def _check(conn, project, chain, round_number):
    project_closure.require_open(conn, project)
    chain_budget.require_binding(conn, project, chain, round_number)
    if chain is None:
        raise ValueError("an active research chain is required")
    doc = chain_budget._document(conn, chain)
    reason = chain_budget._gate(conn, doc, project, round_number)
    if reason == 'expired':
        raise ResearchChainExpired(reason)
    if reason:
        raise ValueError(reason)


def _minute_quality(intent, values):
    """Coverage against the requested grid, not coverage of the expected trading universe."""
    day = date.fromisoformat(intent["day"])
    start, end = (datetime.combine(day, time.fromisoformat(intent[k])) for k in ("start", "end"))
    minutes = int((end - start).total_seconds()) // 60
    universe = set(intent["symbols"])
    requested = minutes * len(universe)
    valid = sum(type(r["close"]) in (int, float) and isfinite(r["close"]) and r["close"] > 0 for r in values)
    if not 0 <= valid <= len(values) <= requested or requested <= 0:
        raise ValueError("returned minute grid outside requested bounds")
    return dict(grid="requested_symbols_times_minutes", expected_cells=requested, observed_cells=len(values),
                valid_close_cells=valid, missing_cells=requested - len(values), invalid_close_cells=len(values)-valid,
                coverage=valid / requested,
                state="no_matching_rows" if not values else "complete" if valid == requested else "partial")


def execute(root, *, project, chain, round_number, review_version, work_binding, intent, allowed_sources=None):
    """Internal boundary: callers must obtain work identity from the current role journal."""
    if not review_version or not work_binding:
        raise ValueError("a durable work binding is required")
    lock = Path(root) / "local-scan-lock.sqlite"
    if lock.is_symlink():
        raise ValueError("unexpected local scan lock")
    with closing(sqlite3.connect(lock, timeout=0)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                raise ValueError("local_read_busy") from error
            raise
        return _execute(root, project, chain, round_number, review_version, work_binding, intent, allowed_sources)


def _execute(root, project, chain, round_number, review_version, work_binding, intent, allowed_sources):
    preflight, reader, args, key = _operation(intent)
    quote = preflight(*args)
    if allowed_sources is not None and allowed_sources.get(quote["partition"]) != quote["source_version"]:
        raise ValueError("selected partition unavailable or changed; review its directory again")
    ticket = seal([project, chain, round_number, review_version, work_binding, intent, quote["quote_hash"]])
    with project_closure._transaction(root) as conn:
        conn.row_factory = sqlite3.Row
        _check(conn, project, chain, round_number)
        conn.execute("""CREATE TABLE IF NOT EXISTS research_local_reads (
            ticket TEXT PRIMARY KEY, chain TEXT NOT NULL, project TEXT NOT NULL, review TEXT NOT NULL,
            work TEXT NOT NULL, bytes INTEGER NOT NULL, intent TEXT NOT NULL, artifact TEXT, summary TEXT)""")
        row = conn.execute("SELECT summary FROM research_local_reads WHERE ticket=?", (ticket,)).fetchone()
        if row:
            if row["summary"] is None:
                raise ValueError("local_read_unreconciled")
            return json.loads(row["summary"]) | {"cache_hit": True}
        usage = conn.execute("""SELECT count(*) AS n, COALESCE(sum(bytes),0) AS bytes
            FROM research_local_reads WHERE chain=?""", (chain,)).fetchone()
        if conn.execute("""SELECT 1 FROM research_local_reads WHERE chain=? AND project=? AND review=?
            AND work=? AND summary IS NULL""", (chain, project, review_version, work_binding)).fetchone():
            raise ValueError("local_read_unreconciled")
        if usage["n"] >= 8 or usage["bytes"] + quote["projected_bytes"] > 512 * 1024**2:
            raise ValueError("local_read_budget_exhausted")
        conn.execute("INSERT INTO research_local_reads VALUES (?,?,?,?,?,?,?,NULL,NULL)",
                     (ticket, chain, project, review_version, work_binding, quote["projected_bytes"], canonical(intent)))
    found = reader(*args, expected_quote=quote["quote_hash"])
    values = found[key]
    artifact = canonical(values)
    quality = _minute_quality(intent, values) if key == "rows" else None
    count = sum(v["records"] for v in values) if key == "trade_counts" else len(values)
    summary = dict(status="available" if count else "empty", count=count, coverage=None,
                   operation=intent["op"], result_ref=ticket, content_hash=seal(values), **quote)
    if quality is not None:
        summary["window_quality"] = quality
    if key == "trade_counts":
        summary["instrument_counts"] = values
    if key == "trade_candidates":
        summary.update(candidates=values, observed_code_count=found["observed_code_count"],
                       selection="first_native_codes_in_lexical_order_not_a_research_sample")
    with project_closure._transaction(root) as conn:
        conn.row_factory = sqlite3.Row
        _check(conn, project, chain, round_number)
        conn.execute("UPDATE research_local_reads SET artifact=?, summary=? WHERE ticket=?",
                     (artifact, canonical(summary), ticket))
    return summary | {"cache_hit": False}


def _published(root, *, project, chain, round_number, review_version, result_ref):
    with chain_budget.connection(root) as conn:
        _check(conn, project, chain, round_number)
        row = None
        if project_closure._exists(conn, "research_local_reads"):
            row = conn.execute("""SELECT intent,summary FROM research_local_reads
                WHERE ticket=? AND chain=? AND project=? AND review=?""",
                (result_ref, chain, project, review_version)).fetchone()
    if not row or row["summary"] is None:
        raise ValueError("unknown or unavailable result reference")
    intent, summary = json.loads(row["intent"]), json.loads(row["summary"])
    preflight, _, args, _ = _operation(intent)
    try:
        current = preflight(*args)
    except FileNotFoundError as error:
        raise ValueError("read scope or source changed since publication") from error
    if current["quote_hash"] != summary["quote_hash"]:
        raise ValueError("read scope or source changed since publication")
    return intent, summary


def inspect(root, *, project, chain, round_number, review_version, result_ref):
    """Return current quality metadata, never local rows or member identifiers."""
    _, summary = _published(root, project=project, chain=chain, round_number=round_number,
                            review_version=review_version, result_ref=result_ref)
    return summary


def evidence_scope(root, *, project, chain, round_number, review_version, result_ref):
    """Return the bound request scope and current aggregate, never its private artifact."""
    return _published(root, project=project, chain=chain, round_number=round_number,
                      review_version=review_version, result_ref=result_ref)


def plan_input(root, *, project, chain, round_number, review_version, result_ref):
    """Resolve a private, immutable input for plan compilation, without loading observations."""
    intent, summary = _published(root, project=project, chain=chain, round_number=round_number,
                                review_version=review_version, result_ref=result_ref)
    if intent["op"] != "minute_window" or summary["status"] != "available":
        raise ValueError("plan input must be a nonempty minute read")
    return dict(intent=intent, result_ref=result_ref, content_hash=summary["content_hash"],
                source_version=summary["source_version"])


def _verified_rows(root, *, project, chain, round_number, review_version, expected):
    """Private worker input. Never call from a context or message projection."""
    scope = dict(project=project, chain=chain, round_number=round_number, review_version=review_version)
    ref = expected["result_ref"]
    if plan_input(root, **scope, result_ref=ref) != expected:
        raise ValueError("price plan input binding changed")
    with chain_budget.connection(root) as conn:
        _check(conn, project, chain, round_number)
        row = conn.execute("""SELECT artifact FROM research_local_reads WHERE ticket=? AND chain=?
            AND project=? AND review=?""", (ref, chain, project, review_version)).fetchone()
    if row is None or row["artifact"] is None:
        raise ValueError("price artifact unavailable")
    observations = json.loads(row["artifact"])
    if seal(observations) != expected["content_hash"]:
        raise ValueError("price artifact content changed")
    return observations
