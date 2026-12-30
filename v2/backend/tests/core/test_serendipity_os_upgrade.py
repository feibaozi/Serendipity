"""Core offline unit tests for SOP 23 Packages O0 & O1 (Serendipity OS upgrade).

Covers:
1. Online WAL-safe personal asset cold backup (SHA-256 manifest, quick_check=ok,
   10-archive rotation, strict exclusion of .env & qdc_market.sqlite, read-only list).
2. Read-only cross-DB global entity search & 4-step post-market daily ritual status.
3. All 5 Serendipity builtin PIT factors:
   - graph_demand_pull_diffusion_5d
   - graph_cost_substitute_pressure_10d
   - chain_purity_mainflow_consensus_5d
   - earnings_surprise_credibility_pit
   - news_novelty_risk_adjusted_5d
   including ADR-18 truncation-perturbation lookahead tests, ADR-02 null preservation,
   missing-file graceful degradation, and quant_factor_v1 + Parquet registration.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import zipfile

import polars as pl
import pytest

from app.db import connection as db_connection
from app.platform_data.market_store import initialize_market_store
from app.platform_data.personal_backup import (
    MAX_PERSONAL_BACKUPS,
    create_personal_backup,
    list_personal_backups,
)
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.factor_auditor import run_lookahead_truncation_test
from app.quant_studio.serendipity_factors import (
    SERENDIPITY_BUILTIN_FACTORS,
    compute_serendipity_builtin_factor,
    list_serendipity_builtin_factors,
    register_serendipity_builtin_factors,
)
from app.workspace.global_search import get_daily_ritual_status, search_global_entities


pytestmark = pytest.mark.core


def _init_isolated_app_db(db_path: Path) -> None:
    schema_path = Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def _build_synthetic_panel(days: int = 45) -> pl.DataFrame:
    start = date(2026, 1, 5)
    trade_days: list[str] = []
    cur = start
    while len(trade_days) < days:
        if cur.weekday() < 5:
            trade_days.append(cur.isoformat())
        cur += timedelta(days=1)

    stocks = [
        ("688256.XSHG", 100.0, 0.008, 1.5e7),  # upstream demand_pull source / core purity 1.0
        ("300308.XSHE", 80.0, 0.003, 0.9e7),   # target of demand_pull & cost_input / purity 0.8
        ("002475.XSHE", 50.0, 0.012, -0.5e7),  # cost_input source / purity 0.5
        ("600519.XSHG", 1500.0, 0.001, 2.0e7), # unmapped in graph & M2 chains (ADR-02 null check)
    ]
    rows: list[dict[str, object]] = []
    for inst_id, p0, drift, base_mf in stocks:
        price = p0
        for idx, td in enumerate(trade_days):
            ret = drift + ((idx % 7) - 3) * 0.004
            price = max(1.0, price * (1.0 + ret))
            amt = 5.0e8 + (idx % 5) * 1.0e8
            mf = base_mf * (1.0 + ((idx % 4) - 1.5) * 0.25)
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst_id,
                    "hfq_close": round(price, 4),
                    "ret_1d": round(ret, 6),
                    "amount_yuan": amt,
                    "main_net_inflow": mf,
                    "main_net_inflow_ratio": mf / amt,
                    "sw_l1_code": "801080",
                    "is_tradable": True,
                }
            )
    return pl.DataFrame(rows)


# ---------------------------------------------------------------------------
# Package O0 Tests: Personal Cold Backup
# ---------------------------------------------------------------------------


def test_personal_backup_integrity_sha256_rotation_and_zero_env(tmp_path: Path) -> None:
    fake_root = tmp_path / "repo"
    (fake_root / "config" / "domains").mkdir(parents=True)
    (fake_root / "config" / "chains").mkdir(parents=True)
    (fake_root / "config" / "domains" / "ai_server.yaml").write_text("domain_id: ai_server\n", encoding="utf-8")
    (fake_root / "config" / "chains" / "ai_server.json").write_text('{"nodes": []}\n', encoding="utf-8")
    (fake_root / "config" / "llm_routing.yaml").write_text("models: []\n", encoding="utf-8")
    # Place forbidden secret & market DB files in fake root to verify strict exclusion
    (fake_root / ".env").write_text("DEEPSEEK_API_KEY=sk-secret-must-never-leak\n", encoding="utf-8")
    (fake_root / "config" / ".env.local").write_text("TOKEN=secret\n", encoding="utf-8")
    (fake_root / "qdc_market.sqlite").write_bytes(b"not-for-personal-backup")

    app_db = tmp_path / "serendipity_app.sqlite"
    _init_isolated_app_db(app_db)
    conn = sqlite3.connect(str(app_db))
    try:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO user_watchlist_item_v1
            (item_id, group_name, stock_code, stock_name, note, pinned, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("wl_1", "核心关注", "688256", "寒武纪", "AI芯片", 1, 0, now, now),
        )
        conn.commit()
    finally:
        conn.close()

    backup_dir = tmp_path / "backups"

    # Read-only list before directory exists must NOT create the directory
    pre_list = list_personal_backups(backup_dir=backup_dir)
    assert pre_list["writes_performed"] is False
    assert pre_list["llm_calls"] == 0
    assert pre_list["directory_exists"] is False
    assert not backup_dir.exists()

    # Forbidden destination guard
    with pytest.raises(ValueError):
        list_personal_backups(backup_dir=Path("D:/个人知识库/backups"))

    # Create 12 backups with distinct timestamps to verify 10-archive rotation
    base_ts = datetime(2026, 12, 21, 16, 0, 0, tzinfo=timezone.utc)
    last_receipt = None
    for i in range(MAX_PERSONAL_BACKUPS + 2):
        last_receipt = create_personal_backup(
            backup_dir=backup_dir,
            app_db_path=app_db,
            project_root=fake_root,
            timestamp=base_ts + timedelta(seconds=i),
        )

    assert last_receipt is not None
    assert last_receipt["llm_calls"] == 0
    assert last_receipt["sqlite_quick_check"] == "ok"
    assert last_receipt["contains_env"] is False
    assert last_receipt["retained_count"] == MAX_PERSONAL_BACKUPS

    listed = list_personal_backups(backup_dir=backup_dir)
    assert listed["count"] == MAX_PERSONAL_BACKUPS
    assert listed["writes_performed"] is False
    assert listed["llm_calls"] == 0

    # Deep verify latest zip archive: manifest SHA-256, extracted quick_check=ok, 0 .env
    latest_zip = Path(last_receipt["archive_path"])
    with zipfile.ZipFile(latest_zip, "r") as zf:
        names = zf.namelist()
        assert "manifest.json" in names
        assert "db/serendipity_app.sqlite" in names
        assert "config/domains/ai_server.yaml" in names
        assert "config/chains/ai_server.json" in names
        assert "config/llm_routing.yaml" in names
        assert all(".env" not in n.lower() for n in names)
        assert all("qdc_market.sqlite" not in n.lower() for n in names)

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["sqlite_quick_check"] == "ok"
        assert manifest["table_row_counts"]["user_watchlist_item_v1"] == 1

        for entry in manifest["files"]:
            raw_bytes = zf.read(entry["arcname"])
            assert len(raw_bytes) == entry["size_bytes"]
            assert hashlib.sha256(raw_bytes).hexdigest() == entry["sha256"]

        extracted_db = tmp_path / "restored.sqlite"
        extracted_db.write_bytes(zf.read("db/serendipity_app.sqlite"))
        rconn = sqlite3.connect(str(extracted_db))
        try:
            assert rconn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            row = rconn.execute("SELECT stock_code, stock_name FROM user_watchlist_item_v1").fetchone()
            assert row == ("688256", "寒武纪")
        finally:
            rconn.close()


# ---------------------------------------------------------------------------
# Package O0 Tests: Global Search & 4-Step Daily Ritual Status
# ---------------------------------------------------------------------------


def test_global_search_and_daily_ritual_status_read_only(tmp_path: Path) -> None:
    market_db = tmp_path / "qdc_market.sqlite"
    initialize_market_store(market_db)
    app_db = tmp_path / "serendipity_app.sqlite"
    _init_isolated_app_db(app_db)

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    anchor_day = "2026-12-08"

    mconn = sqlite3.connect(str(market_db))
    try:
        mconn.execute(
            """
            INSERT INTO dataset_publication
            (id, domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day, inserted, revised, unchanged)
            VALUES (1, 'stock_daily', 'b1', 'fp1', '{}', ?, ?, 2, 0, 0)
            """,
            (anchor_day, anchor_day),
        )
        mconn.execute(
            """
            INSERT INTO instrument_identity
            (instrument_id, publication_id, code6, market, name, listing_date, status, is_a_share)
            VALUES ('688256.XSHG', 1, '688256', 'XSHG', '寒武纪', '2020-07-20', 'L', 1),
                   ('300308.XSHE', 1, '300308', 'XSHE', '中际旭创', '2012-04-10', 'L', 1)
            """
        )
        mconn.execute(
            """
            INSERT INTO stock_daily
            (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan)
            VALUES ('688256.XSHG', ?, 1, 100, 105, 99, 104, 1000000, 104000000)
            """,
            (anchor_day,),
        )
        mconn.execute(
            """
            INSERT INTO board_directory
            (system, board_code, trade_day, publication_id, name, classification, directory_pct)
            VALUES ('eastmoney', 'BK1138', ?, 1, '液冷概念', 'concept', 3.25)
            """,
            (anchor_day,),
        )
        mconn.commit()
    finally:
        mconn.close()

    aconn = sqlite3.connect(str(app_db))
    try:
        aconn.execute(
            """
            INSERT INTO user_watchlist_item_v1
            (item_id, group_name, stock_code, stock_name, note, pinned, sort_order, created_at, updated_at)
            VALUES ('wl1', '核心关注', '688256', '寒武纪', '算力核心', 1, 0, ?, ?)
            """,
            (now, now),
        )
        aconn.execute(
            """
            INSERT INTO standard_object_v2
            (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at)
            VALUES ('obj_cdu', 'product_technology', '液冷散热', '服务器液冷散热方案', 'h_cdu', '{}', '["CDU","冷板式液冷"]', '{}', ?, ?)
            """,
            (now, now),
        )
        aconn.execute(
            """
            INSERT INTO pipeline_run_v2
            (run_id, run_type, status, requested_at, started_at, finished_at)
            VALUES ('run_eod_1', 'qdc_eod_update', 'completed', ?, ?, ?)
            """,
            (f"{anchor_day}T16:00:00+08:00", f"{anchor_day}T16:00:01+08:00", f"{anchor_day}T16:01:00+08:00"),
        )
        aconn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1
            (portfolio_id, name, strategy_id, latest_trade_day, status, created_at, updated_at)
            VALUES ('pp1', '主线策略', 'strat_1', ?, 'active', ?, ?)
            """,
            (anchor_day, now, now),
        )
        aconn.execute(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, source_id, title, content, published_at, event_date, fetched_at, raw_hash)
            VALUES ('n1', 'qdc', '液冷放量', '正文', ?, ?, ?, 'rh1')
            """,
            (f"{anchor_day}T09:00:00+08:00", anchor_day, now),
        )
        aconn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, user_note, status, created_at)
            VALUES ('re1', ?, 'stock_thesis', '寒武纪跟踪', 'active', ?)
            """,
            (anchor_day, f"{anchor_day}T15:30:00+08:00"),
        )
        aconn.commit()
    finally:
        aconn.close()

    # 1. Search by stock code
    res_code = search_global_entities("688256", market_db_path=market_db, app_db_path=app_db)
    assert res_code["writes_performed"] is False
    assert res_code["llm_calls"] == 0
    assert len(res_code["groups"]["stocks"]) >= 1
    assert len(res_code["groups"]["watchlist"]) == 1
    assert res_code["groups"]["stocks"][0]["url"] == "/?view=stock&symbol=688256"

    # 2. Search by Chinese name & alias across standard objects + Eastmoney boards
    res_lc = search_global_entities("液冷", market_db_path=market_db, app_db_path=app_db)
    assert len(res_lc["groups"]["objects"]) == 1
    assert res_lc["groups"]["objects"][0]["id"] == "obj_cdu"
    assert len(res_lc["groups"]["boards"]) == 1
    assert res_lc["groups"]["boards"][0]["id"] == "BK1138"

    res_alias = search_global_entities("CDU", market_db_path=market_db, app_db_path=app_db)
    assert any(item["id"] == "obj_cdu" for item in res_alias["groups"]["objects"])

    # 3. Empty query degrades cleanly
    res_empty = search_global_entities("   ", market_db_path=market_db, app_db_path=app_db)
    assert res_empty["total"] == 0

    # 4. Daily ritual status
    ritual = get_daily_ritual_status(
        trade_date=anchor_day,
        market_db_path=market_db,
        app_db_path=app_db,
        qdc_root=tmp_path / "missing_qdc",
    )
    assert ritual["writes_performed"] is False
    assert ritual["llm_calls"] == 0
    assert ritual["trade_date"] == anchor_day
    assert ritual["total_steps"] == 4
    steps_by_id = {s["id"]: s for s in ritual["steps"]}
    assert steps_by_id["eod_sync"]["completed"] is True
    assert steps_by_id["market_and_watchlist"]["completed"] is True
    assert steps_by_id["market_and_watchlist"]["metrics"]["watchlist_count"] == 1
    assert steps_by_id["market_and_watchlist"]["metrics"]["active_paper_count"] == 1
    assert steps_by_id["news_and_domain"]["metrics"]["imported_today_count"] == 1
    assert steps_by_id["news_and_domain"]["metrics"]["pending_today_count"] == 1
    assert steps_by_id["stock_and_hypothesis"]["metrics"]["created_today_count"] == 1


# ---------------------------------------------------------------------------
# Package O1 Tests: 5 Serendipity Builtin PIT Factors
# ---------------------------------------------------------------------------


def _setup_o1_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, include_qdc_files: bool = True) -> tuple[QdcDuckDbPanelProvider, pl.DataFrame]:
    app_db = tmp_path / "app_o1.sqlite"
    _init_isolated_app_db(app_db)
    monkeypatch.setattr(db_connection, "get_v2_db_path", lambda: app_db)

    qdc_root = tmp_path / "qdc_ro"
    lake_root = tmp_path / "quant_lake"
    (lake_root / "pit_panels").mkdir(parents=True)
    panel = _build_synthetic_panel(days=45)
    panel.write_parquet(lake_root / "pit_panels" / "2026.parquet")

    # Populate matching_network_snapshot_v2 (rev=4) & domain_node_binding_v2
    payload = {
        "graph": {
            "profiles": [
                {"id": "obj_gpu", "terminal": False},
                {"id": "obj_optical", "terminal": False},
                {"id": "obj_copper", "terminal": False},
            ],
            "edges": [
                {"id": "e1", "source": "obj_gpu", "target": "obj_optical", "role_type": "demand_pull", "polarity": 1},
                {"id": "e2", "source": "obj_copper", "target": "obj_optical", "role_type": "cost_input", "polarity": -1},
            ],
        },
        "bindings": [
            {"domain_id": "ai_test", "node_id": "n_gpu", "object_id": "obj_gpu"},
            {"domain_id": "ai_test", "node_id": "n_optical", "object_id": "obj_optical"},
            {"domain_id": "ai_test", "node_id": "n_copper", "object_id": "obj_copper"},
        ],
    }
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = sqlite3.connect(str(app_db))
    try:
        conn.execute(
            "INSERT INTO matching_network_snapshot_v2 (network_id, payload_json, created_at) VALUES (?, ?, ?)",
            ("net_rev4", json.dumps(payload), now),
        )
        conn.commit()
    finally:
        conn.close()

    # Patch M2 domain chain catalog to return deterministic stock_weights
    fake_chain = {
        "layers": [
            {
                "layer": 1,
                "name": "上游",
                "nodes": [
                    {
                        "id": "n_gpu",
                        "name": "AI算力芯片",
                        "a_share_tickers": ["688256"],
                        "stock_weights": {"688256": 1.0},
                    },
                    {
                        "id": "n_copper",
                        "name": "铜缆材料",
                        "a_share_tickers": ["002475"],
                        "stock_weights": {"002475": 0.5},
                    },
                ],
            },
            {
                "layer": 2,
                "name": "中游",
                "nodes": [
                    {
                        "id": "n_optical",
                        "name": "光模块",
                        "a_share_tickers": ["300308"],
                        "stock_weights": {"300308": 0.8},
                    },
                ],
            },
        ]
    }
    monkeypatch.setattr(
        "app.quant_studio.serendipity_factors.list_domains",
        lambda: [{"domain_id": "ai_test", "name": "AI测试域"}],
    )
    monkeypatch.setattr(
        "app.quant_studio.serendipity_factors.load_domain_chain",
        lambda did: fake_chain,
    )

    if include_qdc_files:
        # Synthetic imai_events/{forecast_value,fulfillment}
        fv_dir = qdc_root / "imai_events" / "forecast_value" / "full"
        ff_dir = qdc_root / "imai_events" / "fulfillment" / "full"
        fv_dir.mkdir(parents=True)
        ff_dir.mkdir(parents=True)

        pl.DataFrame(
            [
                {"event_id": "ev1", "security_id": "688256.SH", "report_period": "2025Q4", "yoy_low": 40.0, "yoy_high": 60.0},
                {"event_id": "ev2", "security_id": "300308.SZ", "report_period": "2025Q4", "yoy_low": 20.0, "yoy_high": 30.0},
                {"event_id": "ev3", "security_id": "688256.SH", "report_period": "2026Q1", "yoy_low": 80.0, "yoy_high": 100.0},
            ]
        ).write_parquet(fv_dir / "all.parquet")

        pl.DataFrame(
            [
                {
                    "forecast_event_id": "ev0",
                    "security_id": "688256.SH",
                    "report_period": "2025Q3",
                    "within_range": 1,
                    "forecast_available_date": "2025-10-15",
                    "actual_available_date": "2025-10-30",
                    "resolved_date": "2025-10-30",
                },
                {
                    "forecast_event_id": "ev1",
                    "security_id": "688256.SH",
                    "report_period": "2025Q4",
                    "within_range": 1,
                    "forecast_available_date": "2026-01-15",
                    "actual_available_date": "2026-02-20",
                    "resolved_date": "2026-02-20",
                },
                {
                    "forecast_event_id": "ev2",
                    "security_id": "300308.SZ",
                    "report_period": "2025Q4",
                    "within_range": 0,
                    "forecast_available_date": "2026-01-20",
                    "actual_available_date": "2026-02-18",
                    "resolved_date": "2026-02-18",
                },
                {
                    "forecast_event_id": "ev3",
                    "security_id": "688256.SH",
                    "report_period": "2026Q1",
                    "within_range": None,
                    "forecast_available_date": "2026-02-25",
                    "actual_available_date": None,
                    "resolved_date": None,
                },
            ]
        ).write_parquet(ff_dir / "all.parquet")

        # Synthetic imai_infolayer/panel_news_symbol_daily
        news_dir = qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full"
        news_dir.mkdir(parents=True)
        tdays = sorted(panel["trade_day"].unique().to_list())
        news_rows = []
        for idx, td in enumerate(tdays):
            news_rows.append(
                {
                    "symbol": "688256.XSHG",
                    "trade_date": td,
                    "news_cnt": 5,
                    "novel_cnt": 2 + (idx % 4),
                    "risk_cnt": 1 if idx % 6 == 0 else 0,
                }
            )
            news_rows.append(
                {
                    "symbol": "300308.XSHE",
                    "trade_date": td,
                    "news_cnt": 3,
                    "novel_cnt": 1 + (idx % 3),
                    "risk_cnt": 2 if idx % 5 == 0 else 0,
                }
            )
        pl.DataFrame(news_rows).write_parquet(news_dir / "all.parquet")

        # Synthetic quant_lake/etf_passive_flow/2026.parquet (6th builtin PIT factor, Package E3)
        etf_dir = lake_root / "etf_passive_flow"
        etf_dir.mkdir(parents=True, exist_ok=True)
        etf_rows = []
        for idx, td in enumerate(tdays):
            etf_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": "688256.XSHG",
                    "passive_flow_yuan": float(1_500_000 + idx * 50_000),
                }
            )
            etf_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": "300308.XSHE",
                    "passive_flow_yuan": float(800_000 - idx * 10_000),
                }
            )
        pl.DataFrame(etf_rows).write_parquet(etf_dir / "2026.parquet")

    cfg = QuantStudioConfig(
        qdc_root=qdc_root,
        quant_lake_root=lake_root,
        market_db_path=None,
        app_db_path=app_db,
    )
    return QdcDuckDbPanelProvider(cfg), panel


def test_five_serendipity_builtin_factors_pit_causality_and_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider, panel = _setup_o1_fixture(tmp_path, monkeypatch, include_qdc_files=True)

    catalog = list_serendipity_builtin_factors(provider=provider)
    assert catalog["count"] == 6
    assert catalog["ready_count"] == 6
    assert catalog["registered_count"] == 0
    assert catalog["writes_performed"] is False
    assert catalog["llm_calls"] == 0

    for fid in SERENDIPITY_BUILTIN_FACTORS:
        df, meta = compute_serendipity_builtin_factor(fid, provider, panel=panel)
        assert df.columns == ["trade_day", "instrument_id", "factor_value"]
        assert meta["degraded"] is False

        valid_cnt = int(df["factor_value"].is_finite().sum())
        assert valid_cnt > 0, f"{fid} produced zero finite values"

        # ADR-02 check: unmapped stock 600519.XSHG must stay NULL (never 0-filled)
        unmapped = df.filter(pl.col("instrument_id") == "600519.XSHG")
        assert int(unmapped["factor_value"].is_finite().sum()) == 0, f"{fid} violated ADR-02 null rule"

        # ADR-18 strict truncation-perturbation lookahead test
        full_for_audit = df.rename({"factor_value": "raw_value"})

        def _recompute(trunc_panel: pl.DataFrame, _cutoff: str, _fid: str = fid) -> pl.DataFrame:
            sub, _ = compute_serendipity_builtin_factor(_fid, provider, panel=trunc_panel)
            return sub.rename({"factor_value": "raw_value"})

        audit = run_lookahead_truncation_test(full_for_audit, panel, _recompute)
        assert audit["passed"] is True, f"{fid} failed PIT lookahead test: {audit}"
        assert audit["finite_mismatch_total"] == 0
        assert audit["max_abs_diff"] <= 1e-9

    # Register all 6 factors through the standard audit + Parquet persistence pipeline
    reg_res = register_serendipity_builtin_factors(provider=provider)
    assert reg_res["llm_calls"] == 0
    assert reg_res["requested_count"] == 6
    assert reg_res["registered_count"] == 6
    for item in reg_res["results"]:
        assert item["lookahead_passed"] is True
        assert item["parquet_rel_path"] is not None
        assert (provider.config.quant_lake_root / item["parquet_rel_path"]).is_file()

    # Catalog should now report all 6 registered
    catalog_after = list_serendipity_builtin_factors(provider=provider)
    assert catalog_after["registered_count"] == 6


def test_qdc_event_and_news_factors_graceful_degradation_when_files_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider, panel = _setup_o1_fixture(tmp_path, monkeypatch, include_qdc_files=False)

    for fid in ("earnings_surprise_credibility_pit", "news_novelty_risk_adjusted_5d"):
        df, meta = compute_serendipity_builtin_factor(fid, provider, panel=panel)
        assert df.columns == ["trade_day", "instrument_id", "factor_value"]
        assert meta["degraded"] is True
        assert int(df["factor_value"].is_finite().sum()) == 0


def test_o0_o1_active_route_counts_and_sealed_isolation() -> None:
    from app.api import quant_studio, scheduler, workspace_cockpit
    from app.main import app

    active_v2 = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    assert len(scheduler.router.routes) == 33
    assert len(workspace_cockpit.router.routes) == 30
    assert len(quant_studio.router.routes) == 102
    assert len(active_v2) == 397
    sealed = [r for r in active_v2 if "/research-lab/" in getattr(r, "path", "")]
    assert len(sealed) == 0
