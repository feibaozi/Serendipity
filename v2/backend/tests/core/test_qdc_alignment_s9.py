"""Package S9 tests: Obsidian live_chart.py qdc_market.sqlite adapter, zero-archive window switch, and old revision lookup."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.db.connection import get_project_root

PROJECT_ROOT = get_project_root()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.platform_data.query_facade import get_watermarks
from app.platform_data.sync_engine import sync_qdc_market
from scripts.obsidian_market import live_chart

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _ts_ms(iso_day: str) -> int:
    dt = datetime.fromisoformat(f"{iso_day}T00:00:00").replace(tzinfo=SHANGHAI)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _write_pq(root: Path, rel: str, data: dict[str, list]) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def test_s9_obsidian_live_chart_reads_qdc_market_window_no_extra_archive_and_old_revision(tmp_path: Path):
    qdc_root = tmp_path / "qdc_src"
    market_db = tmp_path / "qdc_market_s9.sqlite"
    archive = tmp_path / "chart_archive"
    archive.mkdir(parents=True)

    _write_pq(
        qdc_root,
        "cn_governance/listing_identity/full/all.parquet",
        {
            "symbol": ["600519.XSHG"],
            "code6": ["600519"],
            "name": ["贵州茅台"],
            "market": ["SH"],
            "listing_date": [date(2001, 8, 27)],
            "listing_type": ["online_ipo"],
            "ipo_record_status": ["direct_ipo_available"],
            "predecessor_symbols": [None],
        },
    )
    _write_pq(
        qdc_root,
        "trade_calendar/full/all.parquet",
        {
            "exchange": ["SSE", "SSE"],
            "cal_date": [date(2026, 12, 7), date(2026, 12, 8)],
            "is_open": [1, 1],
            "pretrade_date": [date(2026, 12, 4), date(2026, 12, 7)],
            "nexttrade_date": [date(2026, 12, 8), date(2026, 12, 9)],
            "confirmed": [True, True],
        },
    )
    _write_pq(
        qdc_root,
        "cn_daily_full/full/2026-12.parquet",
        {
            "ts": [_ts_ms("2026-12-07"), _ts_ms("2026-12-08")],
            "symbol": ["600519.XSHG", "600519.XSHG"],
            "open": [1518.0, 1535.0],
            "high": [1532.88, 1535.0],
            "low": [1507.5, 1502.0],
            "close": [1532.88, 1502.0],
            "volume": [4323000.0, 4033400.0],
            "amount": [6585975296.0, 6113999360.0],
            "source": ["test", "test"],
        },
    )
    sync_qdc_market(source_root=qdc_root, store_path=market_db, domains=["identity_calendar", "stock_daily"])
    pub1 = get_watermarks(market_db)["domains"]["stock_daily"]["publication_id"]

    # Revise close on 2026-12-08 in publication 2 to verify old revision replay
    _write_pq(
        qdc_root,
        "cn_daily_full/full/2026-12.parquet",
        {
            "ts": [_ts_ms("2026-12-07"), _ts_ms("2026-12-08")],
            "symbol": ["600519.XSHG", "600519.XSHG"],
            "open": [1518.0, 1535.0],
            "high": [1532.88, 1535.0],
            "low": [1507.5, 1502.0],
            "close": [1532.88, 1503.5],
            "volume": [4323000.0, 4033400.0],
            "amount": [6585975296.0, 6113999360.0],
            "source": ["test_v2", "test_v2"],
        },
    )
    sync_qdc_market(source_root=qdc_root, store_path=market_db, domains=["stock_daily"])
    pub2 = get_watermarks(market_db)["domains"]["stock_daily"]["publication_id"]
    assert pub2 > pub1

    stat_before = os.stat(market_db)
    sel_pub1 = {
        "publication_id": pub1,
        "symbol": "600519.SH",
        "start": "2026-12-07",
        "end": "2026-12-08",
        "column": "close",
    }
    snap_5y = live_chart.snapshot(
        market_db, archive, "stock_daily_close",
        source_mode="published_daily", window="5y", published_selection=sel_pub1,
    )
    snap_1y = live_chart.snapshot(
        market_db, archive, "stock_daily_close",
        source_mode="published_daily", window="1y", published_selection=sel_pub1,
    )
    snap_all = live_chart.snapshot(
        market_db, archive, "stock_daily_close",
        source_mode="published_daily", window="all", published_selection=sel_pub1,
    )
    # Switching windows MUST keep exact same revision and add ZERO new archive files!
    assert snap_5y["revision"] == snap_1y["revision"] == snap_all["revision"]
    index = json.loads((archive / "dynamic-chart-index.json").read_text(encoding="utf-8"))
    assert len(index["versions"]) == 1
    assert snap_5y["points"][-1]["value"] == pytest.approx(1502.0)

    # Querying pub2 creates a distinct immutable archive version while pub1 remains intact
    sel_pub2 = dict(sel_pub1, publication_id=pub2)
    snap_pub2 = live_chart.snapshot(
        market_db, archive, "stock_daily_close",
        source_mode="published_daily", window="5y", published_selection=sel_pub2,
    )
    assert snap_pub2["points"][-1]["value"] == pytest.approx(1503.5)
    assert snap_pub2["revision"] != snap_5y["revision"]

    # Also verify amount_yuan series directly from qdc_market.sqlite
    snap_amt = live_chart.snapshot(
        market_db,
        archive,
        "stock_daily_amount",
        source_mode="published_daily",
        window="all",
        published_selection={
            "publication_id": pub2,
            "symbol": "600519",
            "start": "2026-12-07",
            "end": "2026-12-08",
            "column": "amount_yuan",
        },
    )
    assert snap_amt["unit"] == "元"
    assert snap_amt["points"][-1]["value"] == pytest.approx(6113999360.0)

    # Old pub1 lookup still returns original 1502.0 and does not mutate archive
    snap_pub1_again = live_chart.snapshot(
        market_db, archive, "stock_daily_close",
        source_mode="published_daily", window="5y", published_selection=sel_pub1,
    )
    assert snap_pub1_again["revision"] == snap_5y["revision"]
    assert snap_pub1_again["points"][-1]["value"] == pytest.approx(1502.0)

    stat_after = os.stat(market_db)
    assert stat_before.st_mtime_ns == stat_after.st_mtime_ns
    assert stat_before.st_size == stat_after.st_size
