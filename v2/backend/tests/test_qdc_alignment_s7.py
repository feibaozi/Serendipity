"""Package S7 tests: read-only 9-domain QDC watermarks API and explicit qdc_platform_sync."""
from __future__ import annotations

from datetime import date
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api.data_history import history_qdc_watermarks
from app.api.scheduler import PipelineRunRequest, scheduler_qdc_watermarks
from app.platform_data.market_store import DOMAINS, connect_rw, initialize_market_store, upsert_product_pointer
from app.platform_data.query_facade import get_qdc_watermarks_overview, get_watermarks
from app.scheduler.runs import create_daily_run, execute_daily_run, get_pipeline_run
from app.scheduler.runtime import get_runtime_state


def _write_minimal_identity_qdc(qdc_root: Path) -> None:
    ident_dir = qdc_root / "cn_governance" / "listing_identity" / "full"
    ident_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["600519.XSHG", "300308.XSHE"],
                "code6": ["600519", "300308"],
                "name": ["贵州茅台", "中际旭创"],
                "market": ["SH", "SZ"],
                "listing_date": [date(2001, 8, 27), date(2012, 4, 10)],
                "listing_type": ["online_ipo", "online_ipo"],
                "ipo_record_status": ["direct_ipo_available", "direct_ipo_available"],
                "predecessor_symbols": [None, None],
            }
        ),
        ident_dir / "all.parquet",
    )
    cal_dir = qdc_root / "trade_calendar" / "full"
    cal_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "exchange": ["SSE"],
                "cal_date": [date(2026, 12, 8)],
                "is_open": [1],
                "pretrade_date": [date(2026, 12, 7)],
                "nexttrade_date": [date(2026, 12, 9)],
                "confirmed": [True],
            }
        ),
        cal_dir / "all.parquet",
    )


def test_s7_watermarks_unconfigured_degrades_cleanly(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SERENDIPITY_MARKET_DB", raising=False)
    res = scheduler_qdc_watermarks()
    assert res.ok is True
    assert res.data["configured"] is False
    assert res.data["store_exists"] is False
    assert res.data["writes_performed"] is False
    assert res.data["domain_count"] == 9
    assert len(res.data["domain_list"]) == 9
    assert history_qdc_watermarks().data["domain_count"] == 9


def test_s7_explicit_qdc_platform_sync_profile_and_readonly_watermarks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app_db = tmp_path / "app_s7.sqlite"
    market_db = tmp_path / "qdc_market_s7.sqlite"
    qdc_root = tmp_path / "qdc_src"
    _write_minimal_identity_qdc(qdc_root)
    initialize_market_store(market_db)

    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_root))

    # Validate PipelineRunRequest accepts explicit qdc_platform_sync profile
    req = PipelineRunRequest(
        profile="qdc_platform_sync",
        qdc_market={
            "source_root": str(qdc_root),
            "store_path": str(market_db),
            "domains": ["identity_calendar"],
        },
    )
    assert req.profile == "qdc_platform_sync"

    run = create_daily_run(
        symbols=[],
        profile=req.profile,
        qdc_market=req.qdc_market.model_dump(mode="json") if req.qdc_market else None,
    )
    assert run["run_type"] == "qdc_platform_sync"
    assert run["task_names"] == ["qdc_platform_sync"]

    execute_daily_run(run["run_id"])
    finished = get_pipeline_run(run["run_id"])
    assert finished is not None
    assert finished["status"] == "succeeded"

    # Mark one product pointer paused to verify watermark surfaces pause state cleanly
    conn = connect_rw(market_db)
    try:
        pub_id = conn.execute(
            "SELECT MAX(id) FROM dataset_publication WHERE domain='identity_calendar'"
        ).fetchone()[0]
        upsert_product_pointer(
            conn,
            product_id="qdc.identity_calendar",
            domain="identity_calendar",
            purpose="identity",
            definition={"table": "instrument_identity"},
            publication_id=pub_id,
            pause_reason="manual_maintenance_check",
            enabled=False,
        )
        conn.commit()
    finally:
        conn.close()

    # Record file mtime + size BEFORE read-only watermark calls
    stat_before = os.stat(market_db)
    wm = get_watermarks(market_db)
    api_sched = scheduler_qdc_watermarks()
    api_hist = history_qdc_watermarks()
    stat_after = os.stat(market_db)

    assert stat_before.st_mtime_ns == stat_after.st_mtime_ns
    assert stat_before.st_size == stat_after.st_size
    assert wm["writes_performed"] is False
    assert api_sched.ok is True and api_hist.ok is True
    assert api_sched.data["domain_count"] == len(DOMAINS) == 9
    assert api_sched.data["ready_count"] == 1
    assert api_sched.data["paused_count"] == 1
    ident = api_sched.data["domains"]["identity_calendar"]
    assert ident["row_count"] >= 3
    assert ident["paused"] is True
    assert ident["pause_reason"] == "manual_maintenance_check"
    assert "已暂停" in ident["gap_summary"]
    assert api_sched.data["domains"]["stock_daily"]["status"] == "empty"
    assert api_sched.data["domains"]["stock_daily"]["gap_summary"] == "尚未同步"

    # Auto scheduler must remain disabled
    runtime = get_runtime_state()
    assert runtime["enabled"] is False
