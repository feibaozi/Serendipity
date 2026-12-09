"""Build read-only board and member readers for normal application routes."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from app.db.connection import get_daily_facts_path, get_market_db_path
from app.platform_data.board_reader import PublishedBoardReader, QdcMarketBoardReader
from app.platform_data.daily_products import _market_identity


def _latest_publication(path: Path, table: str) -> int | None:
    uri = path.resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        row = conn.execute(f'SELECT MAX(id) FROM {table}').fetchone()
    return row[0] if row else None


def _member_daily_reader(path: Path, publication_id: int):
    def read(members, trade_date):
        rows = []
        requested_by_instrument = {}
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            for offset in range(0, len(members), 400):
                batch = members[offset:offset + 400]
                if not batch:
                    continue
                batch_instruments = set()
                for symbol in batch:
                    identity = _market_identity(symbol)
                    if identity is None:
                        continue
                    instrument_id = f'{identity[0]}.{identity[1]}'
                    if (instrument_id in requested_by_instrument
                            and requested_by_instrument[instrument_id] != symbol):
                        raise ValueError(f'Conflicting member identity: {instrument_id}')
                    requested_by_instrument[instrument_id] = symbol
                    batch_instruments.add(instrument_id)
                instruments = sorted(batch_instruments)
                if not instruments:
                    continue
                placeholders = ','.join('?' for _ in instruments)
                rows.extend(conn.execute(
                    f'''WITH selected AS (
                           SELECT instrument_id, trade_day, MAX(publication_id) AS publication_id
                           FROM daily_revision
                           WHERE trade_day=? AND publication_id<=?
                             AND instrument_id IN ({placeholders})
                           GROUP BY instrument_id, trade_day
                       )
                       SELECT r.instrument_id AS symbol, r.trade_day, r.open, r.high,
                              r.low, r.close, r.volume, r.amount
                       FROM daily_revision r
                       JOIN selected s USING (instrument_id, trade_day, publication_id)
                       ORDER BY r.instrument_id''',
                    [trade_date, publication_id, *instruments]).fetchall())
        return [{**dict(row), 'symbol': requested_by_instrument.get(row['symbol'], row['symbol'])}
                for row in rows]
    return read


def configured_published_board_reader():
    """Use unified qdc_market.sqlite when SERENDIPITY_MARKET_DB is configured,
    otherwise fall back to legacy SERENDIPITY_BOARD_FACTS_DB pilot store."""
    market_db = get_market_db_path(configured_only=True)
    if market_db is not None:
        try:
            return QdcMarketBoardReader(market_db)
        except (OSError, sqlite3.Error) as exc:
            raise ValueError("published_board_store_unavailable") from exc

    configured_board_path = os.environ.get('SERENDIPITY_BOARD_FACTS_DB')
    if not configured_board_path:
        return None
    board_path = Path(configured_board_path).resolve()
    try:
        board_publication_id = _latest_publication(board_path, 'board_publication')
    except (OSError, sqlite3.Error) as exc:
        raise ValueError('published_board_store_unavailable') from exc
    if board_publication_id is None:
        raise ValueError('published_board_store_empty')

    daily_path = get_daily_facts_path(configured_only=True)
    stock_rows_reader = None
    if daily_path is not None:
        try:
            daily_publication_id = _latest_publication(daily_path, 'daily_publication')
        except (OSError, sqlite3.Error) as exc:
            raise ValueError('published_board_member_daily_store_unavailable') from exc
        if daily_publication_id is not None:
            stock_rows_reader = _member_daily_reader(daily_path, daily_publication_id)
    return PublishedBoardReader(
        board_path, board_publication_id, stock_rows_reader=stock_rows_reader)
