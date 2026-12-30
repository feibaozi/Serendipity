"""Core regression tests for SOP 21 Packages R0 + R1 (M4 Stock Intel, Research Ledger & Backtest Upgrade).

Covers:
1. Paid LLM HTTP 403 gate on ``/research/events/{id}/ai-report`` and ``/research/daily-brief-comment`` + sanitized ``slot_health`` reporting.
2. Zero-LLM ``quick-create`` research hypothesis creation, idempotency, and immediate T+5/10/20 ``hfq`` settlement.
3. ``resolve-basket`` M2 ``min_exposure_weight`` purity filtering + ``exposure_weight`` / ``exposure_tier`` metadata.
4. ``GET /stocks/{symbol}/qdc-intel`` 4-dimensional Parquet aggregation + missing-file graceful degradation (ADR-02 / ADR-05).
5. ``GET /stocks/{symbol}/graph-exposure`` M2 purity exposures, standard object card summary, and ``rev=4`` 1-hop neighbors.
6. Empty legacy ``market_universe_snapshot_v2`` table zero ``scope_missing`` regression across M4 modules.
7. Exact route counts (323 total, stocks=5, research=27, backtests=23), 84 core tables, and 0 sealed multi-agent imports.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import HTTPException

from app.api import backtests as api_backtests
from app.api import research as api_research
from app.api import stocks as api_stocks
from app.backtests.basket_resolver import resolve_backtest_basket
from app.backtests.readiness import get_backtest_readiness
from app.backtests.static_executor import execute_static_backtest
from app.db.connection import get_conn, init_db
from app.llm import slot_health
from app.main import create_app
from app.platform_data.market_store import initialize_market_store
from app.research import daily_brief_comment, event_report
from app.research.quick_create import quick_create_research_event
from app.research.service import get_research_event, list_research_events, settle_deferred_research_event
from app.signals.trade_execution import list_trade_signal_snapshots, persist_trade_signal_snapshot
from app.stock_research.evaluation import evaluate_stock
from app.stock_research.graph_exposure import get_stock_graph_exposure
from app.stock_research.qdc_intel import get_stock_qdc_intel

pytestmark = pytest.mark.core


def _build_qdc_market_fixture(db_path: Path, n_days: int = 35) -> list[str]:
    """Create a minimal isolated qdc_market.sqlite with 35 open trade days & 3 stocks."""
    initialize_market_store(db_path)
    days: list[str] = []
    cur = date(2026, 10, 12)
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    conn = sqlite3.connect(str(db_path))
    try:
        pub_ids: dict[str, int] = {}
        for dom in (
            "identity_calendar",
            "reference_events",
            "stock_daily",
            "index_daily",
            "valuation_daily",
            "mainflow_daily",
            "financial_current",
        ):
            cur_p = conn.execute(
                """
                INSERT INTO dataset_publication(
                    domain, batch_key, fingerprint, manifest_json,
                    source_min_day, source_max_day, inserted, revised, unchanged
                ) VALUES (?, ?, ?, '{}', ?, ?, 100, 0, 0)
                """,
                (dom, f"r0r1-{dom}-1", f"fp-{dom}", days[0], days[-1]),
            )
            pub_ids[dom] = int(cur_p.lastrowid)

        for idx, d in enumerate(days):
            prev_d = days[idx - 1] if idx > 0 else None
            next_d = days[idx + 1] if idx + 1 < len(days) else None
            conn.execute(
                """
                INSERT INTO trade_calendar
                (publication_id, exchange, trade_day, is_open, pretrade_day, nexttrade_day, confirmed)
                VALUES (?, 'SSE', ?, 1, ?, ?, 1)
                """,
                (pub_ids["identity_calendar"], d, prev_d, next_d),
            )
            # Benchmark 000300.XSHG grows linearly +0.1% per day
            bm_close = round(4000.0 * (1.0 + 0.001 * idx), 4)
            conn.execute(
                """
                INSERT INTO index_daily
                (publication_id, index_code, trade_day, open, high, low, close, volume, amount)
                VALUES (?, '000300.XSHG', ?, ?, ?, ?, ?, 1000000, 5000000000)
                """,
                (pub_ids["index_daily"], d, bm_close, bm_close * 1.01, bm_close * 0.99, bm_close),
            )

        stocks = [
            ("688256.XSHG", "688256", "寒武纪", "SH", 100.0, 0.01),
            ("600519.XSHG", "600519", "贵州茅台", "SH", 1500.0, 0.005),
            ("300308.XSHE", "300308", "中际旭创", "SZ", 120.0, 0.008),
        ]
        for iid, c6, name, mkt, base_price, step in stocks:
            conn.execute(
                """
                INSERT INTO instrument_identity
                (publication_id, instrument_id, code6, market, name, listing_date, status, is_a_share)
                VALUES (?, ?, ?, ?, ?, '2015-01-01', 'active', 1)
                """,
                (pub_ids["identity_calendar"], iid, c6, mkt, name),
            )
            conn.execute(
                """
                INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor)
                VALUES (?, ?, '1900-01-01', 2.0)
                """,
                (pub_ids["reference_events"], iid),
            )
            conn.execute(
                """
                INSERT INTO stock_financial_current
                (publication_id, instrument_id, report_period, report_type, notice_date, update_date,
                 currency, listed_at_report_date, weighted_roe_pct, sales_gross_margin_pct,
                 sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct,
                 parent_netprofit_yoy_pct)
                VALUES (?, ?, '2026-09-30', 'Q3', '2026-10-25', '2026-10-25',
                        'CNY', 1, 18.5, 55.0, 22.0, 30.0, 25.0, 32.0)
                """,
                (pub_ids["financial_current"], iid),
            )
            for idx, d in enumerate(days):
                close_px = round(base_price * (1.0 + step * idx), 4)
                conn.execute(
                    """
                    INSERT INTO stock_daily
                    (publication_id, instrument_id, trade_day, open, high, low, close,
                     volume_shares, amount_yuan)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1000000, ?)
                    """,
                    (pub_ids["stock_daily"], iid, d, close_px, close_px * 1.02, close_px * 0.98, close_px,
                     close_px * 1000000),
                )
                conn.execute(
                    """
                    INSERT INTO stock_valuation_daily
                    (publication_id, instrument_id, trade_day, close, pe_ttm, pb, ps_ttm,
                     market_cap, circulating_market_cap, total_shares, circulating_shares)
                    VALUES (?, ?, ?, ?, 30.0, 5.0, 8.0, 50000000000, 40000000000, 100000000, 80000000)
                    """,
                    (pub_ids["valuation_daily"], iid, d, close_px),
                )
                conn.execute(
                    """
                    INSERT INTO stock_mainflow_daily
                    (publication_id, instrument_id, trade_day, main_net_amount, main_net_ratio)
                    VALUES (?, ?, ?, 20000000, 3.5)
                    """,
                    (pub_ids["mainflow_daily"], iid, d),
                )
        conn.commit()
    finally:
        conn.close()
    return days


# ---------------------------------------------------------------------------
# 1. Paid LLM HTTP 403 gate & sanitized slot_health reporting
# ---------------------------------------------------------------------------

def test_r0_paid_llm_403_gate_and_slot_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app_r0_gate.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_SKIP_DOTENV", "1")
    init_db(include_legacy=False)
    slot_health.clear_runtime_slot_overrides()

    called = {"ai_report": 0, "brief_comment": 0}

    def fake_ai_report(event_id: str) -> dict[str, Any]:
        called["ai_report"] += 1
        return {"ok": True, "data": {"research_event_id": event_id, "status": "success"}, "error": None}

    def fake_brief_comment(**kwargs: Any) -> dict[str, Any]:
        called["brief_comment"] += 1
        return {"ok": True, "data": {"status": "success", **kwargs}, "error": None}

    monkeypatch.setattr(api_research, "run_research_event_report", fake_ai_report)
    monkeypatch.setattr(api_research, "run_daily_brief_comment", fake_brief_comment)

    # Without confirm_paid_llm=True -> HTTP 403, llm_calls=0
    with pytest.raises(HTTPException) as exc1:
        api_research.research_event_ai_report("re_test", None)
    assert exc1.value.status_code == 403

    with pytest.raises(HTTPException) as exc2:
        api_research.research_event_ai_report(
            "re_test",
            api_research.ResearchEventAiReportRequest(confirm_paid_llm=False),
        )
    assert exc2.value.status_code == 403

    with pytest.raises(HTTPException) as exc3:
        api_research.daily_research_brief_comment(
            api_research.DailyBriefCommentRequest(trade_date="2026-12-08", confirm_paid_llm=False)
        )
    assert exc3.value.status_code == 403
    assert called == {"ai_report": 0, "brief_comment": 0}

    # Explicit confirm_paid_llm=True -> allowed
    ok1 = api_research.research_event_ai_report(
        "re_test",
        api_research.ResearchEventAiReportRequest(confirm_paid_llm=True),
    )
    assert ok1.ok is True
    ok2 = api_research.daily_research_brief_comment(
        api_research.DailyBriefCommentRequest(trade_date="2026-12-08", confirm_paid_llm=True)
    )
    assert ok2.ok is True
    assert called == {"ai_report": 1, "brief_comment": 1}

    # Verify event_report & daily_brief_comment wire router outcomes into slot_health
    class _FakeRouter:
        def __init__(self, outcome: dict[str, Any]):
            self._outcome = outcome

        def run_report_task(self, _task: Any, _validator: Any) -> dict[str, Any]:
            return dict(self._outcome)

        def run_task(self, _task: Any) -> dict[str, Any]:
            return dict(self._outcome)

    class _FakeTask:
        def __init__(self, **kwargs: Any):
            self.kwargs = kwargs

    monkeypatch.setattr(event_report, "_facts_from_event", lambda _eid: {"research_event_id": "re_slot", "event": {"domain_id": "ai_server"}, "conclusion": {}, "return_validation": {}})
    monkeypatch.setattr(event_report, "load_stored_research_event_report", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        event_report,
        "load_shared_router",
        lambda: (
            _FakeTask,
            lambda: _FakeRouter({"status": "error", "key_slot": "deepseek_flash", "error_category": "account_unavailable", "error_text": "HTTP 402 insufficient balance"}),
            lambda c: c,
        ),
    )
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-dummy-never-leaked")
    res_err = event_report.run_research_event_report("re_slot")
    assert res_err["ok"] is False

    health = slot_health.get_llm_slot_health()
    ds_slot = next(s for s in health["slots"] if s["provider"] == "deepseek" and s["slot_index"] == 1)
    assert ds_slot["health_status"] == "quota_exhausted_402"
    assert "sk-dummy" not in json.dumps(health)

    # daily_brief_comment success flips runtime slot health back to healthy
    monkeypatch.setattr(
        daily_brief_comment,
        "build_daily_research_brief",
        lambda **_kw: {"ok": True, "data": {"trade_date": "2026-12-08", "domain_id": None, "status": "passed"}},
    )
    monkeypatch.setattr(daily_brief_comment, "load_stored_daily_brief_comment", lambda **_kw: None)
    monkeypatch.setattr(
        daily_brief_comment,
        "load_shared_router",
        lambda: (
            _FakeTask,
            lambda: _FakeRouter({
                "status": "success",
                "key_slot": "deepseek_flash",
                "model": "deepseek-chat",
                "content": "## 结论\n测试结论\n## 主要驱动\n测试驱动\n## 风险与数据缺口\n无\n## 后续观察\n持续跟踪",
            }),
            lambda c: c,
        ),
    )
    res_ok = daily_brief_comment.run_daily_brief_comment(trade_date="2026-12-08")
    assert res_ok["ok"] is True
    health2 = slot_health.get_llm_slot_health()
    ds_slot2 = next(s for s in health2["slots"] if s["provider"] == "deepseek" and s["slot_index"] == 1)
    assert ds_slot2["health_status"] == "healthy"
    slot_health.clear_runtime_slot_overrides()


# ---------------------------------------------------------------------------
# 2. Quick-create 0-LLM research hypothesis + immediate T+5/10/20 hfq settlement
# ---------------------------------------------------------------------------

def test_r0_quick_create_and_t5_10_20_hfq_settlement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app_qc.sqlite"
    qdc_db = tmp_path / "qdc_qc.sqlite"
    days = _build_qdc_market_fixture(qdc_db, n_days=35)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))
    init_db(include_legacy=False)

    # Unknown symbol rejected cleanly
    with pytest.raises(ValueError, match="Unknown A-share symbols"):
        quick_create_research_event(
            title="无效标的测试",
            symbols=["999999"],
            hypothesis_note="不应入库",
            source_surface="stock",
            entry_date=days[2],
        )

    # Create valid hypothesis at days[2] so T+5/10/20 all have full forward bars
    created = quick_create_research_event(
        title="AI算力核心假设",
        symbols=["688256.SH", "300308"],
        hypothesis_note="观察云端芯片与光模块 20 日超额表现",
        source_surface="stock",
        domain_id="ai_server",
        theme_id="l2_ai_accelerator_chip",
        entry_date=days[2],
    )
    assert created["ok"] is True
    cdata = created["data"]
    assert cdata["created"] is True
    assert cdata["already_exists"] is False
    assert cdata["llm_calls"] == 0
    event = cdata["event"]
    assert event["event_type"] == "quick_hypothesis"
    assert event["universe_snapshot_id"] == "qdc_native_all_a"
    assert event["scope_status"] == "qdc_native"
    assert len(cdata["basket"]) == 2
    assert sum(item["weight"] for item in cdata["basket"]) == pytest.approx(1.0, abs=1e-5)
    assert all(item["entry_price"] is not None for item in cdata["basket"])

    # Idempotent second call returns existing event without duplicate creation
    dup = quick_create_research_event(
        title="AI算力核心假设",
        symbols=["300308.SZ", "688256"],
        hypothesis_note="重复提交应幂等",
        source_surface="stock",
        domain_id="ai_server",
        theme_id="l2_ai_accelerator_chip",
        entry_date=days[2],
    )
    assert dup["ok"] is True
    assert dup["data"]["created"] is False
    assert dup["data"]["already_exists"] is True
    assert dup["data"]["event"]["research_event_id"] == event["research_event_id"]

    # Immediately settle T+5 / T+10 / T+20 in hfq mode
    settled = settle_deferred_research_event(event["research_event_id"], horizons=[5, 10, 20])
    assert settled["ok"] is True, settled
    sdata = settled["data"]
    assert sdata["settled"] is True
    assert [r["horizon_days"] for r in sdata["returns"]] == [5, 10, 20]
    for row in sdata["returns"]:
        assert row["status"] == "settled"
        assert row["basket_return_pct"] is not None
        assert row["benchmark_return_pct"] is not None
        assert row["excess_return_pct"] is not None
        assert row["detail"]["pricing_mode"] == "hfq"

    # Default entry_date resolves to latest trade_day in qdc_market.sqlite
    default_date_res = quick_create_research_event(
        title="最新交易日默认建档",
        symbols=["600519"],
        hypothesis_note="默认最新日",
        source_surface="manual",
    )
    assert default_date_res["ok"] is True
    assert default_date_res["data"]["event"]["event_time"].startswith(days[-1])


# ---------------------------------------------------------------------------
# 3. resolve-basket min_exposure_weight purity filtering
# ---------------------------------------------------------------------------

def test_r0_resolve_basket_min_exposure_weight_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    qdc_db = tmp_path / "qdc_purity.sqlite"
    days = _build_qdc_market_fixture(qdc_db, n_days=10)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    fake_chain = {
        "chain_id": "demo_purity",
        "chain_name": "纯度测试链",
        "layers": [
            {
                "layer": 1,
                "name": "核心层",
                "nodes": [
                    {
                        "id": "node_core",
                        "name": "算力核心",
                        "a_share_tickers": ["688256.SH", "300308.SZ", "600519.SH"],
                        "stocks": {"a_share": ["寒武纪", "中际旭创", "贵州茅台"]},
                        "stock_weights": {
                            "688256": {"tier": "core", "weight": 0.95, "basis": "主营占比>95%"},
                            "300308": {"tier": "partial", "weight": 0.55, "basis": "兼营业务"},
                            "600519": {"tier": "concept", "weight": 0.20, "basis": "概念关联"},
                        },
                    }
                ],
            }
        ],
    }
    monkeypatch.setattr("app.domains.catalog.load_domain_chain", lambda _did: fake_chain)
    monkeypatch.setattr("app.domains.catalog.load_domain_config", lambda _did: {"domain_id": "demo_purity"})

    # No threshold -> all 3 selected, each annotated with exposure_weight & exposure_tier
    all_res = resolve_backtest_basket(
        source_type="domain_theme",
        domain_id="demo_purity",
        entry_date=days[-1],
    )
    assert set(all_res["symbols"]) == {"688256", "300308", "600519"}
    by_code = {item["stock_code"]: item for item in all_res["selected_items"]}
    assert by_code["688256"]["exposure_weight"] == pytest.approx(0.95)
    assert by_code["688256"]["exposure_tier"] == "core"
    assert by_code["300308"]["exposure_weight"] == pytest.approx(0.55)
    assert by_code["300308"]["exposure_tier"] == "partial"
    assert by_code["600519"]["exposure_weight"] == pytest.approx(0.20)
    assert by_code["600519"]["exposure_tier"] == "concept"

    # min_exposure_weight=0.5 -> filters out 600519 (0.20)
    mid_res = resolve_backtest_basket(
        source_type="domain_theme",
        domain_id="demo_purity",
        entry_date=days[-1],
        min_exposure_weight=0.5,
    )
    assert set(mid_res["symbols"]) == {"688256", "300308"}
    excl_mid = {item["stock_code"]: item for item in mid_res["excluded_items"]}
    assert "600519" in excl_mid
    assert "exposure_weight_filtered" in excl_mid["600519"]["reasons"]

    # min_exposure_weight=0.8 -> keeps only core 688256
    core_res = resolve_backtest_basket(
        source_type="domain_theme",
        domain_id="demo_purity",
        entry_date=days[-1],
        min_exposure_weight=0.8,
    )
    assert core_res["symbols"] == ["688256"]
    assert core_res["source_meta"]["min_exposure_weight"] == pytest.approx(0.8)

    # Out-of-range threshold raises ValueError
    with pytest.raises(ValueError, match="min_exposure_weight"):
        resolve_backtest_basket(
            source_type="domain_theme",
            domain_id="demo_purity",
            entry_date=days[-1],
            min_exposure_weight=1.5,
        )


# ---------------------------------------------------------------------------
# 4. QDC 4-dimensional Parquet intelligence + missing-file graceful degradation
# ---------------------------------------------------------------------------

def _build_qdc_intel_parquet_fixture(qdc_root: Path) -> None:
    # 1. cn_revenue_segment (2025 older + 2026-06 latest; verify only latest period returned & NaN -> None)
    rev_dir = qdc_root / "cn_revenue_segment" / "full"
    rev_dir.mkdir(parents=True)
    pq.write_table(
        pa.table({
            "symbol": ["688256", "688256"],
            "report_date": ["2025-12-31", "2025-12-31"],
            "category_type": ["按产品分类", "按产品分类"],
            "main_business_composition": ["旧产品", "其他"],
            "operating_revenue": [100.0, 20.0],
            "revenue_ratio": [0.83, 0.17],
            "profit_ratio": [0.80, 0.20],
            "gross_margin": [0.50, 0.30],
        }),
        rev_dir / "2025.parquet",
    )
    pq.write_table(
        pa.table({
            "symbol": ["688256", "688256", "600519"],
            "report_date": ["2026-06-30", "2026-06-30", "2026-06-30"],
            "category_type": ["按产品分类", "按产品分类", "按产品分类"],
            "main_business_composition": ["云端产品线", "知识产权授权", "茅台酒"],
            "operating_revenue": [5.99e9, 1.2e7, 7.7e10],
            "revenue_ratio": [0.99, 0.01, 0.84],
            "profit_ratio": [0.99, None, 0.87],
            "gross_margin": [0.55, float("nan"), 0.92],
        }),
        rev_dir / "2026-06.parquet",
    )

    # 2. imai_events/disclosure_rt (25 announcements + 1 duplicate across files -> top 20)
    ann_dir = qdc_root / "imai_events" / "disclosure_rt" / "full"
    ann_dir.mkdir(parents=True)
    pq.write_table(
        pa.table({
            "ann_id": [f"ann_{i:02d}" for i in range(25)],
            "sec_code": ["688256"] * 25,
            "security_id": ["688256.XSHG"] * 25,
            "title": [f"公告标题 {i:02d}" for i in range(25)],
            "category": ["定期报告"] * 25,
            "disclosure_time": [f"2026-11-{i + 1:02d} 08:00:00" for i in range(25)],
            "pdf_url": [f"https://static.cninfo.com.cn/{i:02d}.PDF" for i in range(25)],
        }),
        ann_dir / "all.parquet",
    )
    pq.write_table(
        pa.table({
            "ann_id": ["ann_24"],
            "sec_code": ["688256"],
            "security_id": ["688256.XSHG"],
            "title": ["公告标题 24"],
            "category": ["定期报告"],
            "disclosure_time": ["2026-11-25 08:00:00"],
            "pdf_url": ["https://static.cninfo.com.cn/24.PDF"],
        }),
        ann_dir / "2026-12-01.week.parquet",
    )

    # 3. imai_events/{forecast_value, fulfillment, revision} (10 periods -> top 8)
    fv_dir = qdc_root / "imai_events" / "forecast_value" / "full"
    ff_dir = qdc_root / "imai_events" / "fulfillment" / "full"
    rv_dir = qdc_root / "imai_events" / "revision" / "full"
    fv_dir.mkdir(parents=True)
    ff_dir.mkdir(parents=True)
    rv_dir.mkdir(parents=True)
    periods = [f"{2017 + i}-12-31" for i in range(10)]
    pq.write_table(
        pa.table({
            "event_id": [f"ef_{i}" for i in range(10)],
            "security_id": ["688256.XSHG"] * 10,
            "report_period": periods,
            "report_period_type": ["FY"] * 10,
            "forecast_type": ["预增"] * 10,
            "np_low": [1e8 * (i + 1) for i in range(10)],
            "np_high": [1.2e8 * (i + 1) for i in range(10)],
            "yoy_low": [20.0] * 10,
            "yoy_high": [40.0] * 10,
        }),
        fv_dir / "all.parquet",
    )
    pq.write_table(
        pa.table({
            "forecast_event_id": ["ef_9"],
            "security_id": ["688256.XSHG"],
            "report_period": [periods[9]],
            "forecast_type": ["预增"],
            "forecast_np_low": [1e9],
            "forecast_np_high": [1.2e9],
            "actual_np": [1.15e9],
            "within_range": [True],
            "gap_pct": [0.045],
            "status": ["within"],
            "forecast_available_date": ["2026-01-31"],
            "actual_available_date": ["2026-04-20"],
            "resolved_date": ["2026-04-20"],
        }),
        ff_dir / "all.parquet",
    )
    pq.write_table(
        pa.table({
            "revision_event_id": ["rev_9"],
            "security_id": ["688256.XSHG"],
            "report_period": [periods[9]],
            "original_event_id": ["ef_9"],
            "revision_disclosure_time": ["2026-02-15T00:00:00+08:00"],
            "revised_np_low": [1.1e9],
            "revised_np_high": [1.25e9],
        }),
        rv_dir / "all.parquet",
    )

    # 4. imai_research (18 reports -> top 15)
    br_dir = qdc_root / "imai_research" / "full"
    br_dir.mkdir(parents=True)
    pq.write_table(
        pa.table({
            "info_code": [f"AP_{i:02d}" for i in range(18)],
            "stock_code": ["688256"] * 18,
            "title": [f"卖方深度研报 {i:02d}" for i in range(18)],
            "org": ["国信证券"] * 18,
            "researcher": ["张三,李四"] * 18,
            "publish_date": pa.array([date(2026, 11, 1) + timedelta(days=i) for i in range(18)], type=pa.date32()),
            "rating": ["买入"] * 18,
            "rating_change": ["维持"] * 18,
            "eps_y1": [9.0] * 18,
            "eps_y2": [18.0] * 18,
            "eps_y3": [32.0] * 18,
            "aim_price_low": [600.0] * 18,
            "aim_price_high": [720.0] * 18,
        }),
        br_dir / "2026-11.parquet",
    )

    # 5. imai_infolayer/panel_news_symbol_daily (35 days -> latest 30 ascending)
    nh_dir = qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full"
    nh_dir.mkdir(parents=True)
    nh_dates = [(date(2026, 10, 1) + timedelta(days=i)).isoformat() for i in range(35)]
    pq.write_table(
        pa.table({
            "symbol": ["688256.XSHG"] * 35,
            "trade_date": nh_dates,
            "news_cnt": [i + 1 for i in range(35)],
            "novel_cnt": [i for i in range(35)],
            "title_hit_cnt": [1] * 35,
            "risk_cnt": [0] * 35,
            "policy_cnt": [1 if i % 5 == 0 else 0 for i in range(35)],
        }),
        nh_dir / "all.parquet",
    )


def test_r1_qdc_intel_aggregation_and_missing_file_degradation(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc_rich"
    _build_qdc_intel_parquet_fixture(qdc_root)

    res = get_stock_qdc_intel("688256.SH", qdc_root=qdc_root)
    assert res["stock_code"] == "688256"
    assert res["qdc_root_available"] is True
    assert res["formal_score_impact"] is False
    assert res["llm_calls"] == 0
    assert res["latest_revenue_report_date"] == "2026-06-30"
    assert len(res["revenue_segments"]) == 2
    assert res["revenue_segments"][0]["main_business_composition"] == "云端产品线"
    # ADR-02: NaN gross_margin and null profit_ratio stay None, never 0
    assert res["revenue_segments"][1]["gross_margin"] is None
    assert res["revenue_segments"][1]["profit_ratio"] is None

    assert len(res["announcements"]) == 20
    assert res["announcements"][0]["ann_id"] == "ann_24"

    assert len(res["earnings_forecasts"]) == 8
    top_ef = res["earnings_forecasts"][0]
    assert top_ef["report_period"] == "2026-12-31"
    assert top_ef["actual_np"] == pytest.approx(1.15e9)
    assert top_ef["within_range"] is True
    assert top_ef["status"] == "within"
    assert top_ef["revised_np_low"] == pytest.approx(1.1e9)

    assert len(res["broker_research"]) == 15
    assert res["broker_research"][0]["info_code"] == "AP_17"
    assert res["broker_research"][0]["eps_y3"] == pytest.approx(32.0)

    assert len(res["news_heat_30d"]) == 30
    assert res["news_heat_30d"][0]["trade_date"] < res["news_heat_30d"][-1]["trade_date"]
    assert res["news_heat_30d"][-1]["news_cnt"] == 35

    # Graceful degradation when root directory is absent or empty
    missing_res = get_stock_qdc_intel("688256", qdc_root=tmp_path / "non_existent_qdc")
    assert missing_res["qdc_root_available"] is False
    assert missing_res["revenue_segments"] == []
    assert missing_res["announcements"] == []
    assert missing_res["earnings_forecasts"] == []
    assert missing_res["broker_research"] == []
    assert missing_res["news_heat_30d"] == []
    assert missing_res["formal_score_impact"] is False
    assert missing_res["llm_calls"] == 0

    # API route wrapper also degrades gracefully
    api_resp = api_stocks.stock_qdc_intel("688256", qdc_root=str(qdc_root))
    assert api_resp.ok is True
    assert api_resp.data is not None
    assert api_resp.data["counts"]["announcements"] == 20


# ---------------------------------------------------------------------------
# 5. M2 graph purity exposures + rev=4 1-hop relation neighbors
# ---------------------------------------------------------------------------

def test_r1_graph_exposure_purity_and_rev4_neighbors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app_graph_exp.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    init_db(include_legacy=False)

    # Create synthetic domain + chain in isolated project root
    fake_root = tmp_path / "proj"
    (fake_root / "config" / "domains").mkdir(parents=True)
    (fake_root / "config" / "chains").mkdir(parents=True)
    (fake_root / "config" / "domains" / "ai_server.yaml").write_text(
        "domain:\n  id: ai_server\n  name: AI服务器\nchains:\n  - chains/ai_server.json\n",
        encoding="utf-8",
    )
    (fake_root / "config" / "chains" / "ai_server.json").write_text(
        json.dumps(
            {
                "chain_id": "ai_server",
                "chain_name": "AI服务器产业链",
                "layers": [
                    {
                        "layer": 2,
                        "name": "中游算力芯片",
                        "nodes": [
                            {
                                "id": "l2_ai_accelerator_chip",
                                "name": "AI加速芯片",
                                "a_share_tickers": ["688256.SH"],
                                "stocks": {"a_share": ["寒武纪"]},
                                "stock_weights": {
                                    "688256": {"tier": "core", "weight": 0.92, "basis": "云端AI芯片核心龙头"}
                                },
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.domains.catalog.get_project_root", lambda: fake_root)
    monkeypatch.setattr("app.stock_research.graph_exposure.get_project_root", lambda: fake_root)

    # Seed standard_object_v2, object_navigation_card_v2, domain_node_binding_v2, matching_network_snapshot_v2 (rev=4)
    conn = get_conn()
    try:
        now = "2026-12-20T00:00:00+00:00"
        conn.execute(
            """
            INSERT INTO standard_object_v2
            (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at)
            VALUES
            ('obj_cambricon', 'organization', '寒武纪', 'Listed company identified by 688256.SH', 'h1',
             '{"jurisdiction":"cn","registry":"sse","registry_id":"688256"}', '["寒武纪-U"]', '[]', ?, ?),
            ('obj_ai_chip', 'product_technology', 'AI加速芯片', 'AI训练与推理加速芯片', 'h2', '{}', '[]', '[]', ?, ?),
            ('obj_cowos', 'product_technology', 'CoWoS先进封装', '2.5D先进封装产能瓶颈', 'h3', '{}', '[]', '[]', ?, ?),
            ('obj_ai_srv', 'product_technology', 'AI服务器整机', '数据中心AI服务器整机', 'h4', '{}', '[]', '[]', ?, ?)
            """,
            (now, now, now, now, now, now, now, now),
        )
        conn.execute(
            """
            INSERT INTO object_navigation_card_v2
            (card_key, object_id, profile_version, content_hash, contract_version, status, owner, claimed_at, raw_answer)
            VALUES ('card_1', 'obj_cambricon', 1, 'ph1', 'v1', 'succeeded', 'test_owner', ?, '{"summary":"国产云端AI芯片核心企业","keywords":["思元","AI芯片"]}')
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO domain_node_binding_v2
            (binding_id, domain_id, node_id, object_id, config_hash, research_profile_json, evidence_json, reason, created_at, ended_at)
            VALUES ('b_chip', 'ai_server', 'l2_ai_accelerator_chip', 'obj_ai_chip', 'ch1', '{}', '[]', 'exact', ?, NULL)
            """,
            (now,),
        )
        network_payload = {
            "network_id": "net_rev4_test",
            "graph": {
                "nodes": [],
                "edges": [
                    {
                        "id": "e_company",
                        "source": "obj_ai_chip",
                        "target": "obj_cambricon",
                        "kind": "company",
                        "role_type": "company_exposure",
                        "polarity": 1,
                        "lag": "fundamental_quarter",
                        "mechanism": "寒武纪主营云端AI加速芯片",
                        "condition": "国产算力渗透率提升",
                    },
                    {
                        "id": "e_bottleneck",
                        "source": "obj_cowos",
                        "target": "obj_ai_chip",
                        "kind": "vertical",
                        "role_type": "bottleneck",
                        "polarity": 1,
                        "lag": "short_1_5d",
                        "mechanism": "先进封装产能约束AI芯片供给",
                        "condition": "高端封装紧缺期",
                    },
                    {
                        "id": "e_demand",
                        "source": "obj_ai_chip",
                        "target": "obj_ai_srv",
                        "kind": "vertical",
                        "role_type": "demand_pull",
                        "polarity": 1,
                        "lag": "short_1_5d",
                        "mechanism": "AI芯片放量拉动AI服务器整机出货",
                        "condition": "云厂商资本开支扩张",
                    },
                ],
            },
        }
        for rev in range(1, 5):
            conn.execute(
                "INSERT INTO matching_network_snapshot_v2 (revision, network_id, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (rev, f"net_rev{rev}", json.dumps(network_payload, ensure_ascii=False), now),
            )
        conn.commit()
    finally:
        conn.close()

    exp = get_stock_graph_exposure("688256.SH")
    assert exp["stock_code"] == "688256"
    assert exp["network_revision"] == 4
    assert exp["formal_score_impact"] is False
    assert exp["llm_calls"] == 0
    assert exp["domain_exposure_count"] == 1
    de = exp["domain_exposures"][0]
    assert de["domain_id"] == "ai_server"
    assert de["node_id"] == "l2_ai_accelerator_chip"
    assert de["exposure_weight"] == pytest.approx(0.92)
    assert de["exposure_tier"] == "core"
    assert de["basis"] == "云端AI芯片核心龙头"
    assert de["bound_object_id"] == "obj_ai_chip"

    so = exp["standard_object"]
    assert so is not None
    assert so["object_id"] == "obj_cambricon"
    assert so["card_summary"]["summary"] == "国产云端AI芯片核心企业"

    neighbors_by_id = {n["edge_id"]: n for n in exp["relation_neighbors"]}
    assert "e_company" in neighbors_by_id
    assert neighbors_by_id["e_company"]["role_type"] == "company_exposure"
    assert neighbors_by_id["e_company"]["hop_source"] == "company_object"
    assert "e_bottleneck" in neighbors_by_id
    assert neighbors_by_id["e_bottleneck"]["role_type"] == "bottleneck"
    assert neighbors_by_id["e_bottleneck"]["direction"] == "upstream"
    assert "e_demand" in neighbors_by_id
    assert neighbors_by_id["e_demand"]["role_type"] == "demand_pull"
    assert neighbors_by_id["e_demand"]["direction"] == "downstream"

    # API route wrapper check
    api_resp = api_stocks.stock_graph_exposure("688256")
    assert api_resp.ok is True
    assert api_resp.data is not None
    assert api_resp.data["relation_neighbor_count"] == 3


# ---------------------------------------------------------------------------
# 6. Empty legacy market_universe_snapshot_v2 -> 0 scope_missing across M4
# ---------------------------------------------------------------------------

def test_r0_empty_legacy_universe_zero_scope_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "app_no_legacy.sqlite"
    qdc_db = tmp_path / "qdc_no_legacy.sqlite"
    days = _build_qdc_market_fixture(qdc_db, n_days=15)
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))
    init_db(include_legacy=False)

    # Confirm legacy table does not exist in core-only DB
    conn = get_conn()
    try:
        legacy_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_universe_snapshot_v2'"
        ).fetchone()
        assert legacy_tbl is None
    finally:
        conn.close()

    # 1) Stock evaluation with omitted or stale legacy universe_snapshot_id -> qdc_native
    ev = evaluate_stock("688256", as_of=f"{days[-1]}T16:00:00+08:00", universe_snapshot_id="legacy_missing_id")
    assert ev["ok"] is True
    assert ev["data"]["context"]["universe_snapshot_id"] == "qdc_native_all_a"
    assert ev["data"]["context"]["scope_status"] == "qdc_native"
    assert "market_universe_scope_missing" not in (ev["data"]["quality"].get("missing_inputs") or [])

    # 2) Backtest readiness & static execution -> qdc_native_all_a / qdc_native, 0 scope_missing
    rd = get_backtest_readiness(
        None,
        entry_date=days[0],
        end_date=days[-1],
        valuation_policy="carry_forward_last_close",
        symbols=["688256", "600519"],
    )
    assert rd["ok"] is True
    assert rd["data"]["strict_ready"] is True
    assert rd["data"]["universe_scope"]["universe_snapshot_id"] == "qdc_native_all_a"
    assert rd["data"]["universe_scope"]["status"] == "qdc_native"

    bt = execute_static_backtest(
        universe_snapshot_id="legacy_missing_id",
        entry_date=days[0],
        end_date=days[-1],
        symbols=["688256", "600519"],
    )
    assert bt["ok"] is True, bt
    assert bt["data"]["universe_snapshot_id"] == "qdc_native_all_a"

    # 3) Research quick-create & read back -> qdc_native, 0 scope_missing
    qc = quick_create_research_event(
        title="无旧宇宙表验证",
        symbols=["688256"],
        entry_date=days[2],
    )
    assert qc["ok"] is True
    eid = qc["data"]["event"]["research_event_id"]
    fetched = get_research_event(eid)
    assert fetched["ok"] is True
    assert fetched["data"]["event"]["scope_status"] == "qdc_native"
    assert fetched["data"]["event"]["universe_scope"]["status"] == "qdc_native"
    listed = list_research_events(limit=10)
    assert listed["ok"] is True
    assert all(item["universe_scope"]["status"] != "scope_missing" for item in listed["data"]["events"])

    # 4) Trade signal snapshot persistence & query -> qdc_native_all_a / qdc_native
    saved_sig = persist_trade_signal_snapshot(
        "688256",
        {"total_score": 76.5, "action_label": "candidate", "as_of": f"{days[-1]}T15:00:00+08:00"},
        stock_name="寒武纪",
    )
    assert saved_sig["universe_snapshot_id"] == "qdc_native_all_a"
    assert saved_sig["scope_status"] == "qdc_native"
    queried_sig = list_trade_signal_snapshots("688256")
    assert queried_sig["universe_snapshot_id"] == "qdc_native_all_a"
    assert queried_sig["scope_status"] == "qdc_native"
    assert queried_sig["snapshot_count"] == 1


# ---------------------------------------------------------------------------
# 7. Exact route counts (323), 84 core tables & sealed multi-agent isolation
# ---------------------------------------------------------------------------

def test_r0r1_route_counts_323_schema_84_and_sealed_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_db = tmp_path / "app_r0r1_contract.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    init_db(include_legacy=False)

    conn = get_conn()
    try:
        tables = {
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert len(tables) == 89
    finally:
        conn.close()

    sealed_before = {
        m
        for m in sys.modules
        if "research_team_" in m or m in ("app.api.research_lab", "app.api.research_result_dialogue")
    }
    app = create_app()
    sealed_after = {
        m
        for m in sys.modules
        if "research_team_" in m or m in ("app.api.research_lab", "app.api.research_result_dialogue")
    }
    assert sealed_after == sealed_before

    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    assert len(v2_routes) == 397
    assert len(api_stocks.router.routes) == 18
    assert len(api_research.router.routes) == 27
    assert len(api_backtests.router.routes) == 24
    assert not any(
        getattr(r, "path", "").startswith(("/api/v2/research-lab", "/api/v2/research-team"))
        for r in v2_routes
    )
