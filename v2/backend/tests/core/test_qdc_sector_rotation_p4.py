from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.api.market_discovery import (
    MarketDiscoveryQdcCandidateRequest,
    create_market_discovery_qdc_candidate,
    get_market_discovery_qdc_sector_rotation,
)
from app.market_discovery.candidates import (
    create_candidate_from_qdc_boards,
    get_candidate_draft,
    list_candidate_drafts,
)
from app.platform_data.market_store import initialize_market_store
from app.platform_data.query_facade import get_qdc_sector_rotation

pytestmark = pytest.mark.core


def _seed_qdc_rotation_fixture(store_path: Path) -> None:
    initialize_market_store(store_path)
    conn = sqlite3.connect(str(store_path))
    try:
        # 21 trading days: 2026-03-01 .. 2026-03-21
        days = [f"2026-03-{d:02d}" for d in range(1, 22)]
        pub = "pub-p4-test"

        # Benchmark 000300.XSHG: close 4000 -> 4100 (+2.5% over 20D)
        for i, day in enumerate(days):
            close = 4000.0 + i * 5.0
            conn.execute(
                """
                INSERT INTO index_daily(index_code, trade_day, publication_id, open, high, low, close, volume, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("000300.XSHG", day, pub, close, close, close, close, 1e9, 1e11),
            )

        # Two Eastmoney boards: BK0145.DC (industry, strong up) & BK0800.DC (concept, partial missing)
        conn.execute(
            """
            INSERT INTO board_directory(system, board_code, trade_day, publication_id, name, classification, directory_pct)
            VALUES
              ('eastmoney', 'BK0145.DC', '2026-03-21', ?, '半导体', 'industry', 3.45),
              ('eastmoney', 'BK0800.DC', '2026-03-21', ?, '算力概念', 'concept', -1.20)
            """,
            (pub, pub),
        )
        for i, day in enumerate(days):
            # BK0145.DC rises linearly from 1000 -> 1200 (+20% over 20D)
            c1 = 1000.0 + i * 10.0
            p1 = 3.45 if day == "2026-03-21" else 0.9
            conn.execute(
                """
                INSERT INTO board_daily(system, board_code, trade_day, publication_id, open, high, low, close, price_pct, volume, amount)
                VALUES ('eastmoney', 'BK0145.DC', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (day, pub, c1, c1, c1, c1, p1, 5e7, 8e9),
            )
            # BK0800.DC only has last 6 days (no 10D/20D history -> ADR-02 null, never zero-filled)
            if i >= 15:
                c2 = 2000.0 - (i - 15) * 10.0
                p2 = -1.20 if day == "2026-03-21" else -0.5
                conn.execute(
                    """
                    INSERT INTO board_daily(system, board_code, trade_day, publication_id, open, high, low, close, price_pct, volume, amount)
                    VALUES ('eastmoney', 'BK0800.DC', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (day, pub, c2, c2, c2, c2, p2, 2e7, 3e9),
                )

        # Members
        conn.execute(
            """
            INSERT INTO board_member_set(system, board_code, trade_day, publication_id, member_set_hash, observed_member_count, expected_member_count)
            VALUES
              ('eastmoney', 'BK0145.DC', '2026-03-21', ?, 'hash-semi', 3, NULL),
              ('eastmoney', 'BK0800.DC', '2026-03-21', ?, 'hash-ai', 1, NULL)
            """,
            (pub, pub),
        )
        conn.executemany(
            "INSERT INTO board_member(member_set_hash, member_code) VALUES (?, ?)",
            [
                ("hash-semi", "600001.XSHG"),
                ("hash-semi", "600002.XSHG"),
                ("hash-semi", "600003.XSHG"),
                ("hash-ai", "300001.XSHE"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO instrument_identity(instrument_id, publication_id, code6, market, name, is_a_share)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            [
                ("600001.XSHG", pub, "600001", "XSHG", "中芯样例"),
                ("600002.XSHG", pub, "600002", "XSHG", "北方样例"),
                ("600003.XSHG", pub, "600003", "XSHG", "韦尔样例"),
                ("300001.XSHE", pub, "300001", "XSHE", "算力样例"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO stock_daily(instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan)
            VALUES (?, '2026-03-21', ?, 10, 11, 9.5, ?, 1e6, ?)
            """,
            [
                ("600001.XSHG", pub, 50.0, 2e9),
                ("600002.XSHG", pub, 80.0, 1.5e9),
                ("600003.XSHG", pub, 30.0, 5e8),
                ("300001.XSHE", pub, 25.0, 4e8),
            ],
        )
        conn.executemany(
            """
            INSERT INTO stock_limit_status(instrument_id, trade_day, publication_id, pct_chg, trading_state, close_limit_up, close_limit_down)
            VALUES (?, '2026-03-21', ?, ?, 'normal', 0, 0)
            """,
            [
                ("600001.XSHG", pub, 6.5),
                ("600002.XSHG", pub, 2.2),
                ("600003.XSHG", pub, -0.8),
                ("300001.XSHE", pub, -2.5),
            ],
        )
        # Mainflow for BK0145 members across 5 days; none for BK0800 member (must stay None, not 0)
        for day in days[-5:]:
            conn.executemany(
                """
                INSERT INTO stock_mainflow_daily(instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    ("600001.XSHG", day, pub, 1.2e8, 6.0),
                    ("600002.XSHG", day, pub, 0.8e8, 5.3),
                    ("600003.XSHG", day, pub, -0.2e8, -4.0),
                ],
            )
        conn.commit()
    finally:
        conn.close()


def test_qdc_sector_rotation_horizons_excess_diffusion_and_adr02(tmp_path: Path) -> None:
    store = tmp_path / "qdc_market.sqlite"
    _seed_qdc_rotation_fixture(store)

    res = get_qdc_sector_rotation(trade_date="2026-03-21", sector_type="all", limit=50, store_path=store)
    assert res["trade_date"] == "2026-03-21"
    assert res["benchmark_code"] == "000300.XSHG"
    assert res["expected_member_count"] is None
    assert res["member_ranking_ready"] is False
    assert "expected_member_count=NULL" in res["observation_scope_note"]
    assert res["total_boards"] == 2

    semi = res["items"][0]
    assert semi["board_code"] == "BK0145.DC"
    assert semi["name"] == "半导体"
    assert semi["ret_1d"] == 3.45
    assert semi["ret_5d"] is not None and semi["ret_5d"] > 0
    assert semi["ret_10d"] is not None and semi["ret_10d"] > 0
    assert semi["ret_20d"] == 20.0
    assert semi["excess_20d"] == round(20.0 - 2.5, 2)
    assert semi["observed_member_count"] == 3
    assert semi["expected_member_count"] is None
    assert semi["member_ranking_ready"] is False
    assert semi["advance_count"] == 2
    assert semi["decline_count"] == 1
    assert semi["advance_ratio_pct"] == 66.7
    assert semi["main_net_amount_1d"] == pytest.approx(1.8e8)
    assert semi["main_net_amount_5d"] == pytest.approx(9.0e8)
    assert semi["main_net_ratio_1d"] == pytest.approx(4.5)
    assert [l["symbol"] for l in semi["top_leaders"]] == ["600001.XSHG", "600002.XSHG", "600003.XSHG"]

    # Partial-missing board must keep missing horizons and mainflow as None (ADR-02)
    ai = res["items"][1]
    assert ai["board_code"] == "BK0800.DC"
    assert ai["ret_5d"] is not None
    assert ai["ret_10d"] is None
    assert ai["ret_20d"] is None
    assert ai["excess_10d"] is None
    assert ai["main_net_amount_1d"] is None
    assert ai["main_net_amount_5d"] is None

    # Sector type filtering
    ind_only = get_qdc_sector_rotation(trade_date="2026-03-21", sector_type="industry", limit=50, store_path=store)
    assert [row["board_code"] for row in ind_only["items"]] == ["BK0145.DC"]


def test_create_candidate_from_qdc_boards_single_and_joint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = tmp_path / "qdc_market.sqlite"
    app_db = tmp_path / "serendipity_app.sqlite"
    _seed_qdc_rotation_fixture(store)

    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(store))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))

    # Single board candidate via API wrapper
    resp = create_market_discovery_qdc_candidate(
        MarketDiscoveryQdcCandidateRequest(trade_date="2026-03-21", board_codes=["BK0145.DC"])
    )
    assert resp.ok is True
    assert resp.data is not None
    assert resp.data["status"] == "draft"
    assert resp.data["sector_source_id"] == "eastmoney"
    assert resp.data["writes_performed"] is True
    cid = resp.data["candidate_id"]
    loaded = get_candidate_draft(cid)
    assert loaded is not None
    assert loaded["candidate_name"] == "半导体（东财）"
    assert "600001.XSHG" in loaded["candidate"]["related_stock_codes"]

    # Joint 2-board candidate
    joint = create_candidate_from_qdc_boards(
        trade_date="2026-03-21",
        board_codes=["BK0145.DC", "BK0800.DC"],
        note="半导体与算力共振",
        store_path=str(store),
    )
    assert joint["candidate_type"] == "candidate_chain"
    assert joint["candidate"]["candidate_mode"] == "joint"
    assert len(joint["source_snapshot_ids"]) == 2

    listed = list_candidate_drafts(trigger_date="2026-03-21", status="all", limit=50)
    assert listed["count"] == 2

    # API rotation wrapper
    rot_resp = get_market_discovery_qdc_sector_rotation(
        trade_date="2026-03-21", sector_type="all", limit=20, sort_by="ret_1d"
    )
    assert rot_resp.ok is True
    assert rot_resp.data is not None
    assert rot_resp.data["returned_count"] == 2

    # > 3 boards rejected
    with pytest.raises(ValueError, match="At most 3"):
        create_candidate_from_qdc_boards(
            trade_date="2026-03-21",
            board_codes=["BK0145.DC", "BK0800.DC", "BK0001.DC", "BK0002.DC"],
            store_path=str(store),
        )
