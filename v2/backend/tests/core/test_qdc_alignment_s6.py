"""Package S6 offline unit tests:
1) M2 domains/securities & object_graph/stock_preparation cutover to qdc_market.sqlite:instrument_identity
2) M3 platform_data/news_import source + is_repost=False filtering
3) M3 dual-branch intraday_strict=True (0 calls) vs mode='eod_research' (intraday_usable=False) + projections
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.domains.securities import bind_generated_securities, generation_security_candidates
from app.news_policy import batch
from app.news_policy.event_profile import make_material
from app.news_policy.navigation_views import object_view
from app.news_policy.projections import target_impacts
from app.object_graph.stock_preparation import stock_record
from app.platform_data.market_store import initialize_market_store
from app.platform_data.news_import import (
    EOD_RESEARCH_NOTICE,
    ingest_news,
    ingest_prepared_news,
    initialize_news_intake,
    news_available_at_cutoff,
    news_qdc_time_metadata,
    select_news_from_partitions,
)


def _init_app_db(path: Path) -> sqlite3.Connection:
    from app.db.connection import get_project_root

    schema = get_project_root() / "v2" / "db" / "schema_app_core.sql"
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(schema.read_text(encoding="utf-8"))
    initialize_news_intake(conn)
    return conn


def _init_qdc_identity_db(path: Path) -> None:
    initialize_market_store(path)
    conn = sqlite3.connect(str(path))
    try:
        cur = conn.execute(
            """
            INSERT INTO dataset_publication(
                domain, batch_key, fingerprint, manifest_json,
                source_min_day, source_max_day, inserted, revised, unchanged
            ) VALUES ('identity_calendar', 's6-id-1', 'fp-id-1', '{}', '2026-01-01', '2026-12-08', 3, 0, 0)
            """
        )
        pub_id = int(cur.lastrowid)
        for iid, code6, mkt, name, list_dt in [
            ("600519.XSHG", "600519", "SH", "贵州茅台", "2001-08-27"),
            ("300308.XSHE", "300308", "SZ", "中际旭创", "2012-04-10"),
            ("601138.XSHG", "601138", "SH", "工业富联", "2018-06-08"),
        ]:
            conn.execute(
                """
                INSERT INTO instrument_identity(
                    publication_id, instrument_id, code6, market, name, listing_date, status, is_a_share
                ) VALUES (?, ?, ?, ?, ?, ?, 'active', 1)
                """,
                (pub_id, iid, code6, mkt, name, list_dt),
            )
        conn.commit()
    finally:
        conn.close()


def test_s6_securities_and_stock_preparation_read_qdc_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """When SERENDIPITY_MARKET_DB is set, domains/securities and stock_preparation use instrument_identity."""
    qdc_db = tmp_path / "qdc_s6.sqlite"
    _init_qdc_identity_db(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    # stock_record works even with an empty app DB (no stock_basic_v2 rows)
    sym, rows = stock_record(None, "300308")
    assert sym == "300308.SZ"
    assert rows[0]["stock_name"] == "中际旭创"
    assert rows[0]["source_id"] == "qdc/instrument_identity"

    chain = {
        "layers": [
            {
                "nodes": [
                    {
                        "node_id": "n1",
                        "a_share_tickers": ["300308", "601138"],
                        "stocks": {"a_share": ["中际旭创", "工业富联"]},
                    }
                ]
            }
        ],
        "stock_profiles": [
            {"symbol": "300308.SH", "profile_materials": ["光模块龙头"]},
            {"symbol": "601138.SH", "profile_materials": ["AI服务器代工"]},
        ],
    }
    candidates = generation_security_candidates(chain)
    assert {c["symbol"]: c["name"] for c in candidates} == {
        "300308.SZ": "中际旭创",
        "601138.SH": "工业富联",
    }

    bound = bind_generated_securities(chain)
    # 300308.SH is corrected to authoritative 300308.SZ from QDC instrument_identity
    assert bound["stock_profiles"][0]["symbol"] == "300308.SZ"
    assert bound["stock_profiles"][1]["symbol"] == "601138.SH"


def test_s6_news_import_source_and_non_repost_filter(tmp_path: Path):
    """select_news_from_partitions filters by source, is_repost=False, and date window."""
    src_root = tmp_path / "qdc_src"
    part_dir = src_root / "imai_news" / "full"
    part_dir.mkdir(parents=True)
    tbl = pa.table(
        {
            "news_id": ["cls_1", "cls_2_repost", "sina_3", "cctv_4"],
            "source": ["cls", "cls", "sina", "cctv"],
            "publish_time": [
                "2026-12-04 08:00:00",
                "2026-12-04 08:05:00",
                "2026-12-04 08:10:00",
                "2026-12-04",
            ],
            "publish_precision": ["second", "second", "second", "day"],
            "title": ["AI服务器液冷放量", "转发：AI服务器", "新浪快讯", "央视新闻联播算力"],
            "body": ["正文1：AI服务器液冷需求大增。", "转发正文", "新浪正文", "央视正文：全国算力枢纽建设提速。"],
            "available_date": ["2026-12-04", "2026-12-04", "2026-12-04", "2026-12-04"],
            "available_time": ["2026-12-04 08:01:00", "2026-12-04 08:06:00", "2026-12-04 08:11:00", None],
            "available_rule": ["rt_first_seen", "rt_first_seen", "rt_first_seen", "day_eod"],
            "is_repost": [False, True, False, False],
            "origin_news_id": [None, "cls_1", None, None],
            "rule_version": ["v1", "v1", "v1", "v1"],
        }
    )
    pq.write_table(tbl, part_dir / "2026-12.parquet")

    selected = select_news_from_partitions(
        src_root,
        sources=["cls", "cctv"],
        exclude_reposts=True,
        start_date="2026-12-04",
        end_date="2026-12-04",
    )
    ids = [r["news_id"] for r in selected["records"]]
    assert ids == ["cctv_4", "cls_1"]

    app_conn = _init_app_db(tmp_path / "app_s6.sqlite")
    try:
        res = ingest_prepared_news(
            app_conn,
            selected,
            observed_at="2026-12-04T20:00:00+08:00",
            source_timezone=None,
        )
        assert res["inserted"] == 2
        # Re-ingest is 100% idempotent
        res2 = ingest_prepared_news(
            app_conn,
            selected,
            observed_at="2026-12-04T20:00:00+08:00",
            source_timezone=None,
        )
        assert res2["reused"] == 2
        assert res2["inserted"] == 0
    finally:
        app_conn.close()


def test_s6_dual_branch_intraday_strict_vs_eod_research_and_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Same unknown-tz / day-level QDC article:
    - intraday_strict=True => 0 LLM calls hard-blocked
    - mode='eod_research' (available_date > target_eod_date) => 0 LLM calls blocked
    - mode='eod_research' (available_date <= target_eod_date) => admitted with intraday_usable=False
    - projection under intraday_strict=True excludes it; default EOD projection displays notice.
    """
    app_conn = _init_app_db(tmp_path / "app_dual.sqlite")
    try:
        rec = {
            "news_id": "cls_2552569",
            "source": "cls",
            "publish_time": "2026-12-04 06:24:08",
            "publish_precision": "second",
            "title": "华为昇腾产业链概念火热",
            "body": "国内算力供需格局持续偏紧，当前昇腾系列产品的核心瓶颈集中在晶圆制造与HBM供应。",
            "available_date": "2026-12-04",
            "available_time": "2026-12-04 06:24:45",
            "available_rule": "rt_first_seen",
            "is_repost": False,
        }
        ingest_news(
            app_conn,
            [rec],
            observed_at="2026-12-04T20:00:00+08:00",
            source_timezone=None,
        )
        nid = app_conn.execute("SELECT news_id FROM qdc_news_current").fetchone()[0]

        # Raw table must NOT forge an intraday published_at timestamp
        raw_row = dict(app_conn.execute("SELECT * FROM news_policy_raw_v2 WHERE news_id=?", (nid,)).fetchone())
        assert raw_row["published_at"] is None
        meta = news_qdc_time_metadata(app_conn, nid)
        assert meta["intraday_usable"] is False
        assert meta["available_date"] == "2026-12-04"
        assert meta["time_scope_notice"] == EOD_RESEARCH_NOTICE

        cutoff = datetime.fromisoformat("2026-12-04T20:30:00+08:00")
        assert news_available_at_cutoff(app_conn, nid, cutoff, mode="intraday_strict") == (
            False,
            "qdc_available_time_unknown",
        )
        assert news_available_at_cutoff(
            app_conn, nid, cutoff, mode="eod_research", target_eod_date="2026-12-03"
        ) == (False, "qdc_after_eod_date")
        assert news_available_at_cutoff(
            app_conn, nid, cutoff, mode="eod_research", target_eod_date="2026-12-04"
        ) == (True, None)

        class StubCatalog:
            drivers = []

            def model_copy(self, deep=True):
                return self

            def model_dump(self, **kwargs):
                return {"drivers": []}

        # Branch A: intraday_strict=True => 0 calls hard-blocked
        calls = {"count": 0}

        def spy_pipeline(*args, **kwargs):
            calls["count"] += 1
            return {"completion": {"status": "related", "reason": "stub", "cleanup_authorized": False}}

        monkeypatch.setattr(batch, "run_news_pipeline", spy_pipeline)
        monkeypatch.setattr(
            batch,
            "assess_news",
            lambda *a, **kw: {"status": "related", "reason": "stub", "cleanup_authorized": False},
        )
        monkeypatch.setattr(batch, "load_required_driver_ids", lambda c: [])

        strict_report = batch.run_news_batch(
            app_conn,
            catalog=StubCatalog(),
            driver_ids={},
            index=SimpleNamespace(index_hash="h1", validate_profiles=lambda p: None),
            graph={},
            profiles={},
            source_cutoff=cutoff,
            archive_root=tmp_path / "archive",
            news_ids=[nid],
            intraday_strict=True,
        )
        assert strict_report["selected_count"] == 0
        assert calls["count"] == 0
        assert strict_report["skipped"][0]["reason"] in {"invalid_source_time", "qdc_available_time_unknown"}

        # Conflicting intraday_strict=True + mode='eod_research' is rejected loudly
        with pytest.raises(ValueError, match="conflicting_intraday_strict_and_eod_mode"):
            batch.run_news_batch(
                app_conn,
                catalog=StubCatalog(),
                driver_ids={},
                index=SimpleNamespace(index_hash="h1", validate_profiles=lambda p: None),
                graph={},
                profiles={},
                source_cutoff=cutoff,
                archive_root=tmp_path / "archive",
                news_ids=[nid],
                mode="eod_research",
                intraday_strict=True,
            )

        # Branch B: mode='eod_research' with target_eod_date='2026-12-04' admits & flags intraday_usable=False
        eod_report = batch.run_news_batch(
            app_conn,
            catalog=StubCatalog(),
            driver_ids={},
            index=SimpleNamespace(index_hash="h1", validate_profiles=lambda p: None),
            graph={},
            profiles={},
            source_cutoff=cutoff,
            archive_root=tmp_path / "archive",
            news_ids=[nid],
            mode="eod_research",
            target_eod_date="2026-12-04",
        )
        assert eod_report["mode"] == "eod_research"
        assert eod_report["intraday_strict"] is False
        assert eod_report["selected_count"] == 1
        assert calls["count"] == 1
        assert eod_report["items"][0]["intraday_usable"] is False
        assert eod_report["items"][0]["time_scope_notice"] == EOD_RESEARCH_NOTICE

        # Projection check: insert a succeeded navigation job + pair for an object & verify both modes
        material = make_material(raw_row)
        assert material["intraday_usable"] is False
        assert material["published_at"] == "2026-12-04"
        from app.news_policy.event_profile import traversal_source
        from app.news_policy.navigation import VERSION as NAV_VERSION, validate as validate_nav
        from app.news_policy.traversal import digest, encoded

        source_hash = digest(traversal_source(material))
        app_conn.execute(
            """
            INSERT INTO standard_object_v2(
                object_id, kind, name, definition, identity_json, identity_hash,
                aliases_json, evidence_json, created_at, updated_at
            )
            VALUES (
                'obj_hbm', 'product_technology', 'HBM高带宽内存', 'HBM', '{"k":"hbm"}', 'ih_hbm',
                '[]', '[]', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
            )
            """
        )
        now_ts = cutoff.timestamp() - 60
        bindings = {"O1": {"object_id": "obj_hbm", "profile_version": 1}}
        packet = {"objects": {"O1": {"name": "HBM高带宽内存"}}}
        raw_ans = json.dumps(
            {
                "groups": [
                    {
                        "direction": "positive",
                        "path": "算力供需偏紧带动HBM瓶颈关注",
                        "condition": "",
                        "objects": ["O1"],
                    }
                ],
                "unknown": [],
                "excluded": [],
            },
            ensure_ascii=False,
        )
        ans_obj = validate_nav(raw_ans, packet)
        app_conn.execute(
            """
            INSERT INTO news_navigation_job_v2(
                job_id, news_id, run_key, source_hash, packet_json, packet_hash,
                bindings_json, bindings_hash, contract_version, prompt,
                created_at, decided_at, status, raw_answer, answer_hash, attempts_json
            ) VALUES (
                'job_1', ?, 'rk_1', ?, ?, ?, ?, ?, ?, 'prompt', ?, ?, 'succeeded', ?, ?, '[]'
            )
            """,
            (
                nid,
                source_hash,
                encoded(packet),
                digest(packet),
                encoded(bindings),
                digest(bindings),
                NAV_VERSION,
                now_ts,
                now_ts,
                raw_ans,
                digest(ans_obj),
            ),
        )
        app_conn.execute(
            """
            INSERT INTO news_navigation_pair_v2(news_id, object_id, job_id, label)
            VALUES (?, 'obj_hbm', 'job_1', 'O1')
            """,
            (nid,),
        )
        app_conn.commit()

        # Intraday-strict projection MUST exclude intraday_usable=False item (0 leakage!)
        strict_view = object_view(app_conn, "obj_hbm", as_of=cutoff, intraday_strict=True)
        assert strict_view["items"] == []

        # Default EOD projection MUST include it with explicit intraday_usable=False & Chinese notice
        eod_view = object_view(app_conn, "obj_hbm", as_of=cutoff, intraday_strict=False)
        assert len(eod_view["items"]) == 1
        item = eod_view["items"][0]
        assert item["intraday_usable"] is False
        assert item["available_date"] == "2026-12-04"
        assert item["time_scope"] == "eod_research_only"
        assert item["time_scope_notice"] == EOD_RESEARCH_NOTICE
    finally:
        app_conn.close()
