from __future__ import annotations

from datetime import date
from typing import Any

from app.db.connection import get_conn


def _has_universe_snapshot_table(conn) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_universe_snapshot_v2'"
        ).fetchone()
    )


def resolve_universe_scope(universe_snapshot_id: str | None) -> dict[str, Any]:
    """Resolve an explicit universe snapshot without falling back to the latest one."""
    snapshot_id = str(universe_snapshot_id or '').strip()
    if not snapshot_id:
        return {
            'status': 'scope_missing',
            'universe_snapshot_id': None,
            'snapshot': None,
            'is_strict': False,
        }

    conn = get_conn()
    try:
        row = (
            conn.execute(
                'SELECT * FROM market_universe_snapshot_v2 WHERE snapshot_id=?',
                (snapshot_id,),
            ).fetchone()
            if _has_universe_snapshot_table(conn)
            else None
        )
    finally:
        conn.close()
    if row is None:
        return {
            'status': 'scope_not_found',
            'universe_snapshot_id': snapshot_id,
            'snapshot': None,
            'is_strict': False,
        }

    return _resolved_scope(dict(row), resolution_mode='explicit_id')


def resolve_universe_scope_for_trade_date(
    trade_date: str,
    *,
    rule_id: str = 'BACKTEST_A',
    market: str = 'A_SHARE',
) -> dict[str, Any]:
    """Resolve the exact point-in-time universe snapshot for one trade date.

    Historical materialization must resolve scope by date instead of reusing one
    selected snapshot across a range. No latest-date fallback is allowed.
    """
    try:
        normalized_date = date.fromisoformat(str(trade_date or '')[:10]).isoformat()
    except ValueError as exc:
        raise ValueError('trade_date must be an ISO date') from exc

    conn = get_conn()
    try:
        row = (
            conn.execute(
                'SELECT * FROM market_universe_snapshot_v2 '
                'WHERE rule_id=? AND market=? AND as_of_date=? '
                'ORDER BY built_at DESC, snapshot_id DESC LIMIT 1',
                (str(rule_id or '').strip(), str(market or '').strip(), normalized_date),
            ).fetchone()
            if _has_universe_snapshot_table(conn)
            else None
        )
    finally:
        conn.close()

    if row is None:
        return {
            'status': 'scope_not_found_for_date',
            'universe_snapshot_id': None,
            'snapshot': None,
            'is_strict': False,
            'trade_date': normalized_date,
            'rule_id': rule_id,
            'market': market,
            'resolution_mode': 'exact_trade_date',
        }

    return _resolved_scope(dict(row), resolution_mode='exact_trade_date', trade_date=normalized_date)


def _resolved_scope(
    snapshot: dict[str, Any],
    *,
    resolution_mode: str,
    trade_date: str | None = None,
) -> dict[str, Any]:
    snapshot_id = str(snapshot.get('snapshot_id') or '').strip() or None
    completed = str(snapshot.get('status') or '').lower() == 'completed'
    quality = str(snapshot.get('quality_status') or 'unknown').lower()
    state_quality = str(snapshot.get('state_quality_status') or 'unverified').lower()
    status = 'resolved' if completed else 'scope_not_completed'
    return {
        'status': status,
        'universe_snapshot_id': snapshot_id,
        'snapshot': snapshot,
        'is_strict': bool(completed and quality == 'verified' and state_quality == 'verified'),
        'trade_date': trade_date or snapshot.get('as_of_date'),
        'resolution_mode': resolution_mode,
    }
