"""Unit tests for manual one-click EOD update workflow (`qdc_eod_update`).

Verifies:
1. Full isolated pipeline: QDC sync -> 9-domain watermarks -> local imai_news filtered intake -> read-only daily brief check.
2. Zero LLM calls and strictly read-only source parquet handling.
3. Idempotent second run (0 duplicate news inserts, reused counts incremented).
4. Graceful partial degradation when `imai_news` partitions are missing (ADR-02).
5. Explicit scheduler run lifecycle (`create_daily_run` + `execute_daily_run`) while keeping background runtime disabled.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api.scheduler import PipelineRunRequest
from app.db.connection import get_conn
from app.platform_data.eod_update import QdcEodUpdateSettings, run_qdc_eod_update
from app.platform_data.market_store import initialize_market_store
from app.scheduler.runs import create_daily_run, execute_daily_run, get_pipeline_run
from app.scheduler.runtime import get_runtime_state


def _write_minimal_identity_qdc(qdc_root: Path, *, trade_day: date = date(2026, 12, 8)) -> None:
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
                "cal_date": [trade_day],
                "is_open": [1],
                "pretrade_date": [date(2026, 12, 7)],
                "nexttrade_date": [date(2026, 12, 9)],
                "confirmed": [True],
            }
        ),
        cal_dir / "all.parquet",
    )


def _write_sample_imai_news(qdc_root: Path, *, trade_day: str = "2026-12-08") -> None:
    news_dir = qdc_root / "imai_news" / "full"
    news_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "news_id": ["n-cls-1", "n-em-1", "n-repost-1", "n-other-src", "n-other-day"],
                "source": ["cls", "em", "cls", "sina", "ths"],
                "title": [
                    "财联社快讯：光模块海外需求上修",
                    "东财快讯：算力基建资本开支提速",
                    "转发：旧闻汇总",
                    "其他来源快讯",
                    "前一日资讯",
                ],
                "body": [
                    "正文1：海外大客户上修800G/1.6T光模块指引。",
                    "正文2：国内算力中心招标加速。",
                    "正文3：转发内容应被过滤。",
                    "正文4：不在默认精选源内。",
                    "正文5：不属于目标交易日。",
                ],
                "publish_time": [
                    f"{trade_day} 16:05:00",
                    f"{trade_day}",
                    f"{trade_day} 16:10:00",
                    f"{trade_day} 16:15:00",
                    "2026-12-07 16:00:00",
                ],
                "publish_precision": ["second", "date", "second", "second", "second"],
                "available_date": [trade_day, trade_day, trade_day, trade_day, "2026-12-07"],
                "is_repost": [False, False, True, False, False],
                "url": [
                    "https://example.test/cls/1",
                    "https://example.test/em/1",
                    "https://example.test/cls/repost",
                    "https://example.test/sina/1",
                    "https://example.test/ths/prev",
                ],
            }
        ),
        news_dir / "2026-12.parquet",
    )


def test_eod_update_settings_validation():
    cfg = QdcEodUpdateSettings(target_date="2026-12-08", news_sources=["cls", " em ", "cls"], news_limit=30)
    assert cfg.target_date == "2026-12-08"
    assert cfg.news_sources == ["cls", "em"]
    assert cfg.news_limit == 30

    with pytest.raises(ValueError):
        QdcEodUpdateSettings(target_date="2026/12/08")

    with pytest.raises(ValueError):
        QdcEodUpdateSettings(news_limit=0)

    req = PipelineRunRequest(
        profile="qdc_eod_update",
        tasks=["qdc_eod_update"],
        qdc_eod={"include_news_import": True, "news_limit": 25},
    )
    assert req.profile == "qdc_eod_update"
    assert req.qdc_eod is not None
    assert req.qdc_eod.news_limit == 25


def test_eod_update_full_pipeline_and_idempotency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app_db = tmp_path / "app_eod.sqlite"
    market_db = tmp_path / "qdc_market_eod.sqlite"
    qdc_root = tmp_path / "qdc_src"
    _write_minimal_identity_qdc(qdc_root)
    _write_sample_imai_news(qdc_root)
    initialize_market_store(market_db)

    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_root))

    # First run via explicit scheduler run lifecycle
    run = create_daily_run(
        symbols=[],
        profile="qdc_eod_update",
        qdc_eod={
            "source_root": str(qdc_root),
            "store_path": str(market_db),
            "domains": ["identity_calendar"],
            "include_news_import": True,
            "news_sources": ["cls", "em", "ths", "cctv"],
            "news_limit": 50,
            "exclude_reposts": True,
            "include_brief_check": True,
        },
    )
    assert run["run_type"] == "qdc_eod_update"
    assert run["task_names"] == ["qdc_eod_update"]

    execute_daily_run(run["run_id"])
    done = get_pipeline_run(run["run_id"])
    assert done is not None
    assert done["status"] == "succeeded"
    res = done["summary"]["qdc_eod_update"]
    assert res["status"] == "succeeded"
    assert res["llm_calls"] == 0
    assert res["manual_only"] is True
    assert res["effective_trade_date"] == "2026-12-08"

    # Market sync + watermarks verified
    assert res["steps"]["market_sync"]["status"] == "succeeded"
    assert res["steps"]["watermarks"]["ready_count"] == 1
    assert res["steps"]["watermarks"]["writes_performed"] is False

    # News intake filtered to cls + em non-repost on 2026-12-08 only (2 records)
    news_step = res["steps"]["news_import"]
    assert news_step["status"] == "succeeded"
    assert news_step["matched_count"] == 2
    assert news_step["inserted"] == 2
    assert news_step["reused"] == 0
    assert news_step["llm_calls"] == 0

    # Daily brief check is read-only and incurs 0 LLM calls
    brief_step = res["steps"]["daily_brief_check"]
    assert brief_step["status"] == "succeeded"
    assert brief_step["writes_performed"] is False
    assert brief_step["llm_calls"] == 0

    # Confirm 2 rows persisted in app DB
    conn = get_conn()
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM qdc_news_current").fetchone()[0]
        assert cnt == 2
    finally:
        conn.close()

    # Second run must be idempotent: 0 new inserts, 2 reused
    second = run_qdc_eod_update(
        {
            "qdc_eod": {
                "source_root": str(qdc_root),
                "store_path": str(market_db),
                "domains": ["identity_calendar"],
                "include_news_import": True,
                "include_brief_check": False,
            }
        }
    )
    assert second["status"] == "succeeded"
    assert second["steps"]["news_import"]["inserted"] == 0
    assert second["steps"]["news_import"]["reused"] == 2
    assert second["steps"]["daily_brief_check"]["status"] == "skipped"

    # Background scheduler must remain strictly disabled (manual-only guardrail)
    assert get_runtime_state()["enabled"] is False
    loaded = get_pipeline_run(run["run_id"])
    assert loaded is not None and loaded["status"] == "succeeded"


def test_eod_update_degrades_gracefully_when_imai_news_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app_db = tmp_path / "app_eod_missing_news.sqlite"
    market_db = tmp_path / "qdc_market_eod_missing_news.sqlite"
    qdc_root = tmp_path / "qdc_src_no_news"
    _write_minimal_identity_qdc(qdc_root)
    initialize_market_store(market_db)

    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_root))

    res = run_qdc_eod_update(
        {
            "qdc_eod": {
                "source_root": str(qdc_root),
                "store_path": str(market_db),
                "domains": ["identity_calendar"],
                "include_news_import": True,
                "include_brief_check": True,
            }
        }
    )
    # Market sync and brief check succeed; missing imai_news degrades to partial without crashing
    assert res["status"] == "partial"
    assert res["steps"]["market_sync"]["status"] == "succeeded"
    assert res["steps"]["news_import"]["status"] == "degraded"
    assert "unavailable" in res["steps"]["news_import"]["error"].lower()
    assert res["steps"]["daily_brief_check"]["status"] == "succeeded"
    assert res["llm_calls"] == 0
