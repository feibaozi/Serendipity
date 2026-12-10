"""Package S8 tests: single-agent qdc_market.sqlite dataset, zero-copy prepare, single-agent API, and README sync."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api.single_agent import (
    ExecutePlanRequest,
    execute_single_agent_plan,
    get_single_agent_session,
    list_single_agent_sessions,
    single_agent_catalogue,
)
from app.platform_data.market_store import connect_rw, pause_product
from app.platform_data.sync_engine import sync_qdc_market
from app.research_lab import single_agent_dataset as sad

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _ts_ms(iso_day: str) -> int:
    dt = datetime.fromisoformat(f"{iso_day}T00:00:00").replace(tzinfo=SHANGHAI)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _write_pq(root: Path, rel: str, data: dict[str, list]) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def _build_qdc_market_fixture(tmp_path: Path) -> Path:
    qdc_root = tmp_path / "qdc_src"
    market_db = tmp_path / "qdc_market_s8.sqlite"
    _write_pq(
        qdc_root,
        "cn_governance/listing_identity/full/all.parquet",
        {
            "symbol": ["600519.XSHG", "300308.XSHE"],
            "code6": ["600519", "300308"],
            "name": ["贵州茅台", "中际旭创"],
            "market": ["SH", "SZ"],
            "listing_date": [date(2001, 8, 27), date(2012, 4, 10)],
            "listing_type": ["online_ipo", "online_ipo"],
            "ipo_record_status": ["direct_ipo_available", "direct_ipo_available"],
            "predecessor_symbols": [None, None],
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
            "open": [1530.0, 1525.0],
            "high": [1540.0, 1532.0],
            "low": [1520.0, 1499.0],
            "close": [1532.88, 1502.0],
            "volume": [3500000.0, 4033400.0],
            "amount": [5365080000.0, 6113999360.0],
            "source": ["test", "test"],
        },
    )
    sync_qdc_market(
        source_root=qdc_root,
        store_path=market_db,
        domains=["identity_calendar", "stock_daily"],
    )
    return market_db


def test_s8_published_catalogue_prepare_zero_copy_and_materialize(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    market_db = _build_qdc_market_fixture(tmp_path)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))

    cat = sad.published_daily_catalogue()
    assert cat["status"] == "available"
    assert cat["store_kind"] == "qdc_market"
    assert len(cat["products"]) == 1
    prod = cat["products"][0]
    assert prod["product_id"] == "qdc.stock_daily"
    assert prod["columns"]["amount_yuan"] == "yuan"
    assert prod["columns"]["volume_shares"] == "shares"
    assert prod["start"] == "2026-12-07"
    assert prod["end"] == "2026-12-08"

    session_dir = tmp_path / "session_01"
    session_dir.mkdir()
    prepared = sad.prepare(
        session_dir,
        {
            "daily": {
                "product_id": "qdc.stock_daily",
                "symbol": "600519.SH",
                "start": "2026-12-07",
                "end": "2026-12-08",
                "columns": ["close", "volume_shares", "amount_yuan"],
            }
        },
    )
    assert prepared["status"] == "prepared"
    assert prepared["coverage_status"] == "metadata_prepared_not_observed"
    assert prepared["answer_computed"] is False
    handle = prepared["dataset_handle"]

    # Hard iron law: prepare_dataset MUST NOT copy any Parquet data!
    assert list((session_dir / "datasets").rglob("*.parquet")) == []
    assert not (session_dir / "datasets" / (handle + "-files")).exists()

    # Materialize (only invoked after formal approval) freezes immutable Parquet with amount_yuan
    mapping = sad.materialize(session_dir, handle)
    assert "daily" in mapping
    pq_file = mapping["daily"] / "input.parquet"
    assert pq_file.is_file()
    rows = pq.read_table(pq_file).to_pylist()
    assert len(rows) == 2
    assert rows[0]["instrument_id"] == "600519.XSHG"
    assert rows[1]["trade_day"] == "2026-12-08"
    assert rows[1]["close"] == pytest.approx(1502.0)
    assert rows[1]["amount_yuan"] == pytest.approx(6113999360.0)
    assert rows[1]["volume_shares"] == pytest.approx(4033400.0)

    # Second materialize reuses verified copy idempotently
    mapping2 = sad.materialize(session_dir, handle)
    assert mapping2 == mapping

    # Paused product must be rejected by prepare()
    pause_product(market_db, "qdc.stock_daily", "audit_pause")
    with pytest.raises(ValueError, match="paused"):
        sad.prepare(
            session_dir,
            {
                "daily": {
                    "product_id": "qdc.stock_daily",
                    "symbol": "600519.XSHG",
                    "start": "2026-12-07",
                    "end": "2026-12-08",
                    "columns": ["close"],
                }
            },
        )


def test_s8_single_agent_api_readonly_and_approval_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    market_db = _build_qdc_market_fixture(tmp_path)
    sa_root = tmp_path / "single_agent_root"
    (sa_root / "shared").mkdir(parents=True)
    sess = sa_root / "demo-session-01"
    sess.mkdir(parents=True)
    (sess / "current.json").write_text('{"answer":"待审演示"}', encoding="utf-8")
    (sess / "plan.json").write_text(
        '{"plan_id":"' + "a" * 64 + '","research_purpose":"验证单Agent只读入口","method":{"version":"v1","files":{}},"dataset":{"inputs":{}},"outputs":[],"resource_budgets":{},"limitations":[],"synthetic_trial":{"status":"passed"}}',
        encoding="utf-8",
    )
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_SINGLE_AGENT_ROOT", str(sa_root))

    cat_res = single_agent_catalogue()
    assert cat_res["ok"] is True
    assert cat_res["data"]["products"][0]["product_id"] == "qdc.stock_daily"

    list_res = list_single_agent_sessions()
    assert list_res["ok"] is True
    assert [x["session_id"] for x in list_res["data"]["items"]] == ["demo-session-01"]

    detail_res = get_single_agent_session("demo-session-01")
    assert detail_res["ok"] is True
    assert detail_res["data"]["answer"] == "待审演示"

    # Approval gate MUST reject approved=False or start=False with HTTP 403
    with pytest.raises(HTTPException) as exc:
        execute_single_agent_plan(
            "demo-session-01",
            ExecutePlanRequest(plan_id="a" * 64, approved=False, start=True),
        )
    assert exc.value.status_code == 403


def test_s8_research_runtime_readme_updated():
    from app.db.connection import get_project_root

    readme = (
        get_project_root() / "v2" / "backend" / "research-runtime" / "README.md"
    ).read_text(encoding="utf-8")
    assert "have no host mounts" not in readme
    assert "model_accessible=false" not in readme
    assert "/context" in readme and "/results" in readme and "/library" in readme
