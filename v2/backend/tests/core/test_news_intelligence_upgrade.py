"""Core unit tests for SOP 20 Packages N0 & N1:
- rev=4 edge roles passthrough in navigation.py & projections.py (with legacy frozen hash compat)
- /text-research/ask confirm_paid_llm=true 403 gate, default qwen route & slot_health reporting
- /news-policy/retry-failed 403 gate, checkpoint reuse & failed inbox status
- QDC 0-LLM pre-cleaning, four-bucket triage (with missing security-link fallback), /qdc-import & /inbox/{id}/detail
- eod_update integration (news_limit default 300 / max 1000, llm_calls=0)
- entity_clues 4 quality mechanisms (stopwords/weighting, homonym clustering, mapped exclusion/alias merge, read-only wizard_seed)
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from fastapi import HTTPException
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import news_policy as news_policy_api
from app.api import text_research as text_research_api
from app.db.connection import get_conn, init_db
from app.llm import slot_health
from app.news_policy import entity_clues, inbox_service, navigation, projections, qdc_triage, research, research_routes
from app.news_policy.event_profile import make_material, traversal_source
from app.news_policy.traversal import digest, encoded
from app.platform_data.eod_update import QdcEodUpdateSettings, run_qdc_eod_update
from app.platform_data.market_store import initialize_market_store

pytestmark = pytest.mark.core


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "n0n1_app.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    monkeypatch.delenv("SERENDIPITY_MARKET_DB", raising=False)
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(tmp_path / "missing_qdc"))
    init_db()
    slot_health.clear_runtime_slot_overrides()
    return db_path


def _seed_object(conn, object_id: str, name: str, kind: str = "organization", aliases: list[str] | None = None, definition: str = "标准对象定义") -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    identity = {"name": name, "kind": kind}
    conn.execute(
        """
        INSERT OR REPLACE INTO standard_object_v2
        (object_id, kind, name, definition, identity_hash, identity_json, aliases_json, evidence_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?, ?)
        """,
        (
            object_id,
            kind,
            name,
            definition,
            hashlib.sha256(f"{object_id}|{name}".encode()).hexdigest(),
            json.dumps(identity, ensure_ascii=False),
            json.dumps(aliases or [], ensure_ascii=False),
            now_iso,
            now_iso,
        ),
    )


def _seed_snapshot_with_edges(conn, edges: list[dict], node_ids: list[str]) -> str:
    payload = {
        "graph": {
            "profiles": [{"id": nid, "terminal": False} for nid in node_ids],
            "edges": edges,
        },
        "profile_versions": {},
        "bindings": [],
    }
    net_id = digest(payload)
    conn.execute(
        "INSERT INTO matching_network_snapshot_v2 (network_id, payload_json, created_at) VALUES (?, ?, ?)",
        (net_id, encoded(payload), datetime.now(timezone.utc).isoformat()),
    )
    return net_id


# ---------------------------------------------------------------------------
# N0.1: rev=4 edge roles passthrough & legacy frozen packet hash compatibility
# ---------------------------------------------------------------------------

def test_navigation_edge_roles_passthrough_and_legacy_compat(isolated_env: Path) -> None:
    """Old edges without role_type/polarity/lag must NOT inject None keys (preserving legacy packet_hash)."""
    conn = get_conn()
    try:
        _seed_object(conn, "obj_a", "光模块", kind="product_technology")
        _seed_object(conn, "obj_b", "中际旭创", kind="organization")
        now_iso = "2026-12-08T10:00:00+08:00"
        news_id = hashlib.sha256(b"nav-edge-role-test").hexdigest()
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, content, source_id, source, fetched_at)
            VALUES (?, ?, '2026-12-08', '800G光模块需求大增', '光模块放量', '海外云厂商上修800G光模块资本开支指引。', 'cls', '财联社', ?)
            """,
            (news_id, now_iso, now_iso),
        )
        mat = make_material(dict(conn.execute("SELECT * FROM news_policy_raw_v2 WHERE news_id=?", (news_id,)).fetchone()))
        src = traversal_source(mat)

        # Verify _read_pair works on a legacy frozen packet (only 4 keys in relations[R1])
        legacy_packet = {
            "news": src["spans"],
            "objects": {"O1": {"name": "中际旭创", "kind": "organization", "definition": "d", "business": "b", "limits": "l", "links": ["R1"]}},
            "relations": {"R1": {"from": "光模块", "to": "中际旭创", "mechanism": "需求拉动", "condition": ""}},
            "schema": navigation.Navigation.model_json_schema(),
        }
        bindings = {"O1": {"object_id": "obj_b", "profile_version": 1, "content_hash": "h"}}
        raw_ans = json.dumps({"groups": [{"direction": "positive", "path": "需求→出货", "condition": "", "objects": ["O1"]}], "excluded": [], "unknown": []}, ensure_ascii=False)
        ans_obj = navigation.validate(raw_ans, legacy_packet)
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2
            (job_id, news_id, run_key, source_hash, packet_json, packet_hash, bindings_json, bindings_hash,
             contract_version, prompt, created_at, decided_at, status, raw_answer, answer_hash, attempts_json)
            VALUES ('job_legacy', ?, 'rk_leg', ?, ?, ?, ?, ?, ?, ?, 100.0, 101.0, 'succeeded', ?, ?, '[]')
            """,
            (
                news_id,
                digest(src),
                encoded(legacy_packet),
                digest(legacy_packet),
                encoded(bindings),
                digest(bindings),
                navigation.VERSION,
                navigation.PROMPT,
                raw_ans,
                digest(ans_obj),
            ),
        )
        conn.execute("INSERT INTO news_navigation_pair_v2 VALUES (?, 'obj_b', 'job_legacy', 'O1')", (news_id,))

        # Publish rev=4 snapshot with typed edge
        _seed_snapshot_with_edges(
            conn,
            [
                {
                    "id": "e_ab",
                    "source": "obj_a",
                    "target": "obj_b",
                    "kind": "company",
                    "mechanism": "需求拉动",
                    "condition": "",
                    "evidence_refs": [],
                    "role_type": "demand_pull",
                    "polarity": 1,
                    "lag": "short_1_5d",
                }
            ],
            ["obj_a", "obj_b"],
        )
        conn.commit()

        # Legacy frozen pair still reads cleanly
        pair = navigation._read_pair(conn, news_id, "obj_b", digest(src))
        assert pair is not None
        assert pair["disposition"] == "related"

        # Projections read-only edge_roles enrichment
        by_obj, by_pair = projections._load_latest_edge_roles(conn)
        assert len(by_obj["obj_b"]) == 1
        assert by_obj["obj_b"][0]["role_type"] == "demand_pull"
        assert by_obj["obj_b"][0]["polarity"] == 1
        assert by_obj["obj_b"][0]["lag"] == "short_1_5d"

        shared = projections.shared_impacts(conn, as_of=datetime(2026, 12, 9, tzinfo=timezone.utc))
        assert shared["llm_calls"] == 0
        assert shared["writes_performed"] is False
        assert shared["formal_score_impact"] is False

        # Detail endpoint also surfaces frozen groups + rev=4 edge_roles
        detail = inbox_service.get_news_inbox_detail(conn, news_id)
        assert detail["llm_calls"] == 0
        assert detail["writes_performed"] is False
        assert len(detail["navigation"]["groups"]) == 1
        g0 = detail["navigation"]["groups"][0]
        assert g0["direction"] == "positive"
        assert any(er["role_type"] == "demand_pull" and er["lag"] == "short_1_5d" for er in g0["edge_roles"])
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# N0.2: /text-research/ask 403 gate, default qwen route & slot_health
# ---------------------------------------------------------------------------

def test_text_research_ask_403_gate_default_qwen_and_slot_health(isolated_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-placeholder-deepseek")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-placeholder-dashscope")
    conn = get_conn()
    try:
        assert research_routes.default_route(conn) == "qwen"
    finally:
        conn.close()

    nid = hashlib.sha256(b"ask-gate-test").hexdigest()
    with pytest.raises(HTTPException) as exc_info:
        text_research_api.ask_question(
            text_research_api.Question(
                news_id=nid,
                object_id="obj_1",
                question="分析影响",
                as_of="2026-12-08T16:00:00+08:00",
                confirm_paid_llm=False,
            )
        )
    assert exc_info.value.status_code == 403

    # Verify _record_research_slot_health writes sanitized statuses without secrets
    err_402 = RuntimeError("deepseek_request_failed")
    cause_402 = RuntimeError("Insufficient Balance")
    cause_402.status_code = 402  # type: ignore[attr-defined]
    err_402.__cause__ = cause_402
    research._record_research_slot_health("deepseek", ok=False, exc=err_402)
    research._record_research_slot_health("qwen", ok=True)

    health = slot_health.get_llm_slot_health()
    by_env = {s["env_key_name"]: s for s in health["slots"]}
    assert by_env["DEEPSEEK_API_KEY"]["health_status"] == "quota_exhausted_402"
    assert by_env["DASHSCOPE_API_KEY"]["health_status"] == "healthy"


# ---------------------------------------------------------------------------
# N0.3: /retry-failed 403 gate, checkpoint reuse & failed inbox status
# ---------------------------------------------------------------------------

def test_retry_failed_checkpoint_and_403_gate(isolated_env: Path) -> None:
    conn = get_conn()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, content, source_id, source, fetched_at)
            VALUES (?, ?, '2026-12-08', ?, ?, ?, 'cls', '财联社', ?)
            """,
            [
                ("n_failed_nav", None, "算力芯片新品发布", "摘要", "正文内容", now_iso),
                ("n_already_ok", None, "储能装机超预期", "摘要", "正文内容", now_iso),
            ],
        )
        # n_failed_nav: source_low succeeded, screening complete, navigation job failed
        conn.execute(
            """
            INSERT INTO news_event_profile_v2
            (news_id, input_hash, material_json, request_json, prompt_version, schema_version, prompt_text, status, created_at, profile_json)
            VALUES ('n_failed_nav', 'h1', '{}', '{}', 'v4', 's1', 'p', 'succeeded', 1.0, '{"events":[]}')
            """
        )
        conn.execute(
            """
            INSERT INTO news_screening_run_v2
            (run_key, news_id, input_json, status, result_json, created_at, updated_at, completed_at)
            VALUES ('rk_fail', 'n_failed_nav', '{}', 'complete', '{"candidates":["obj_1"]}', 1.0, 1.0, 1.0)
            """
        )
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2
            (job_id, news_id, run_key, source_hash, packet_json, packet_hash, bindings_json, bindings_hash,
             contract_version, prompt, created_at, status, attempts_json)
            VALUES ('job_fail_1', 'n_failed_nav', 'rk_fail', 'sh', '{}', 'ph', '{}', 'bh', 'v1', 'p', 2.0, 'failed', '[{"error_type":"TimeoutError"}]')
            """
        )
        # n_already_ok: navigation succeeded
        conn.execute(
            """
            INSERT INTO news_navigation_job_v2
            (job_id, news_id, run_key, source_hash, packet_json, packet_hash, bindings_json, bindings_hash,
             contract_version, prompt, created_at, decided_at, status, raw_answer, answer_hash, attempts_json)
            VALUES ('job_ok_1', 'n_already_ok', 'rk_ok', 'sh', '{}', 'ph', '{}', 'bh', 'v1', 'p', 2.0, 3.0, 'succeeded', '{}', 'ah', '[]')
            """
        )
        conn.commit()

        # 1. Inbox status=failed returns n_failed_nav with failure_summary
        failed_inbox = inbox_service.list_news_inbox(conn, status="failed", limit=20, offset=0)
        assert [i["news_id"] for i in failed_inbox["items"]] == ["n_failed_nav"]
        assert failed_inbox["items"][0]["nav_status"] == "failed"
        assert "TimeoutError" in (failed_inbox["items"][0]["failure_summary"] or "")

        # 2. 403 gate on API without confirm_paid_llm=True
        with pytest.raises(HTTPException) as unconfirmed:
            news_policy_api.news_policy_retry_failed(
                news_policy_api.RetryFailedNewsRequest(news_id="n_failed_nav", confirm_paid_llm=False)
            )
        assert unconfirmed.value.status_code == 403

        # 3. Already-succeeded returns reused=True, llm_calls=0 without invoking runner
        calls: list[list[str]] = []

        def mock_runner(c, ids, *, mode):
            calls.append(list(ids))
            return {"report": {"selected_count": len(ids)}, "llm_calls": 1}

        reused_res = inbox_service.retry_failed_news(
            conn, news_id="n_already_ok", confirm_paid_llm=True, executor_runner=mock_runner
        )
        assert reused_res["reused"] is True
        assert reused_res["retried"] is False
        assert reused_res["llm_calls"] == 0
        assert calls == []

        # 4. Failed item reuses source_low & screening and retries navigation
        retry_res = inbox_service.retry_failed_news(
            conn, news_id="n_failed_nav", confirm_paid_llm=True, executor_runner=mock_runner
        )
        assert retry_res["reused"] is False
        assert retry_res["retried"] is True
        assert "source_low" in retry_res["reused_stages"]
        assert "screening" in retry_res["reused_stages"]
        assert retry_res["retried_stages"] == ["navigation"]
        assert calls == [["n_failed_nav"]]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# N1.1 & N1.3: QDC 0-LLM pre-cleaning, four-bucket triage & missing-file fallback
# ---------------------------------------------------------------------------

def _write_qdc_triage_fixture(qdc_root: Path, *, with_security_links: bool = True) -> None:
    news_dir = qdc_root / "imai_news" / "full"
    news_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "news_id": [
                    "ext_direct",
                    "ext_direct_repost",
                    "ext_graph",
                    "ext_macro",
                    "ext_rest",
                    "ext_ceremonial",
                    "ext_intraday_flash",
                    "ext_sina_short",
                ],
                "source": ["cls", "em", "cls", "ths", "em", "cctv", "cls", "sina"],
                "title": [
                    "中际旭创披露800G光模块产能扩建进展",
                    "转发：中际旭创披露800G光模块产能扩建进展",
                    "液冷散热技术渗透率持续提升，数据中心热管理迎来拐点",
                    "美联储议息会议释放偏鸽信号，国际原油与黄金同步走强",
                    "某地方文旅消费季启动，带动周边餐饮住宿稳步恢复",
                    "国家领导人致贺电祝贺某国总统当选并举行欢迎仪式",
                    "算力板块异动拉升，多股涨超5%封板",
                    "午间快讯",
                ],
                "body": [
                    "300308 中际旭创公告称，公司高速光模块出货量持续增长，满足北美云厂商算力建设需求。",
                    "转发内容",
                    "随着高功耗AI服务器放量，液冷散热方案在新建智算中心的导入速度显著加快。",
                    "美联储官员表示通胀回落趋势延续，市场押注降息节奏提前，布伦特原油走高。",
                    "当地联合多家商圈推出文旅促消费活动，周末客流同比增长明显，餐饮住宿表现平稳。",
                    "领导人向对方致贺电并表示愿加强友好交流。",
                    "算力板块盘中异动拉升，多只个股直线拉升触及涨停。",
                    "简短碎片。",
                ],
                "publish_time": ["2026-12-08 16:00:00"] * 8,
                "publish_precision": ["second"] * 8,
                "available_date": ["2026-12-08"] * 8,
                "is_repost": [False, True, False, False, False, False, False, False],
                "origin_news_id": [
                    "ext_direct",
                    "ext_direct",
                    "ext_graph",
                    "ext_macro",
                    "ext_rest",
                    "ext_ceremonial",
                    "ext_intraday_flash",
                    "ext_sina_short",
                ],
                "url": [f"https://example.test/{i}" for i in range(8)],
            }
        ),
        news_dir / "2026-12.parquet",
    )

    if with_security_links:
        link_dir = qdc_root / "imai_infolayer" / "news_security_link_scored" / "full"
        link_dir.mkdir(parents=True, exist_ok=True)
        pq.write_table(
            pa.table(
                {
                    "news_id": ["ext_direct"],
                    "symbol": ["300308.XSHE"],
                    "matched_name": ["中际旭创"],
                    "publish_time": ["2026-12-08 16:00:00"],
                    "available_date": ["2026-12-08"],
                    "rel_tier": ["high"],
                    "relevance": [95],
                }
            ),
            link_dir / "2026-12.parquet",
        )


def test_qdc_triage_cleaning_four_buckets_and_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_db = tmp_path / "triage_app.sqlite"
    qdc_with_links = tmp_path / "qdc_with_links"
    qdc_no_links = tmp_path / "qdc_no_links"
    _write_qdc_triage_fixture(qdc_with_links, with_security_links=True)
    _write_qdc_triage_fixture(qdc_no_links, with_security_links=False)

    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_with_links))
    init_db()

    conn = get_conn()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO user_watchlist_item_v1
            (item_id, group_name, stock_code, stock_name, note, pinned, sort_order, created_at, updated_at)
            VALUES ('wl_1', '核心关注', '300308', '中际旭创', '', 1, 0, ?, ?)
            """,
            (now_iso, now_iso),
        )
        _seed_object(conn, "obj_liquid_cooling", "液冷散热", kind="product_technology", aliases=["液冷", "热管理"])
        _seed_snapshot_with_edges(conn, [], ["obj_liquid_cooling"])
        conn.commit()

        # 1. With security_link_scored parquet present
        res = qdc_triage.import_qdc_news_day(
            conn,
            source_root=qdc_with_links,
            target_date="2026-12-08",
            sources=["cls", "em", "ths", "cctv", "sina"],
            limit=300,
            apply_noise_filter=True,
        )
        assert res["status"] == "succeeded"
        assert res["llm_calls"] == 0
        assert res["degraded_security_links"] is False
        assert res["skipped_reposts"] == 1
        assert res["filtered_noise"] == 3  # ceremonial + intraday_flash + sina_short
        assert res["inserted"] == 4
        assert res["bucket_counts"] == {"direct": 1, "graph": 1, "macro": 1, "rest": 1}

        # 2. Verify GET /inbox four-bucket counts and filtering
        inbox_all = inbox_service.list_news_inbox(conn, bucket="all", source_root=qdc_with_links)
        assert inbox_all["total"] == 4
        assert inbox_all["bucket_counts"] == {"all": 4, "direct": 1, "graph": 1, "macro": 1, "rest": 1}
        by_bucket = {it["bucket"]: it for it in inbox_all["items"]}
        assert by_bucket["direct"]["direct_linked_stocks"][0]["stock_code"] == "300308"
        assert by_bucket["graph"]["predicted_objects"][0]["name"] == "液冷散热"
        assert len(by_bucket["macro"]["macro_tags"]) >= 1

        inbox_graph = inbox_service.list_news_inbox(conn, bucket="graph", source_root=qdc_with_links)
        assert inbox_graph["total"] == 1
        assert inbox_graph["items"][0]["bucket"] == "graph"

        # 3. Graceful fallback when news_security_link_scored parquet is absent
        fallback_prep = qdc_triage.select_and_triage_qdc_news(
            conn,
            qdc_no_links,
            target_date="2026-12-08",
            sources=["cls", "em", "ths", "cctv", "sina"],
            limit=300,
            apply_noise_filter=True,
        )
        assert fallback_prep["triage_stats"]["degraded_security_links"] is True
        assert fallback_prep["triage_stats"]["bucket_counts"]["direct"] == 1
        assert fallback_prep["triage_stats"]["llm_calls"] == 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# N1.1b: eod_update integration (default 300, max 1000, llm_calls=0)
# ---------------------------------------------------------------------------

def test_eod_update_uses_qdc_triage_with_zero_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert QdcEodUpdateSettings().news_limit == 300
    assert QdcEodUpdateSettings(news_limit=1000).news_limit == 1000

    app_db = tmp_path / "eod_n1_app.sqlite"
    market_db = tmp_path / "eod_n1_market.sqlite"
    qdc_root = tmp_path / "eod_n1_qdc"

    ident_dir = qdc_root / "cn_governance" / "listing_identity" / "full"
    ident_dir.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.table(
            {
                "symbol": ["300308.XSHE"],
                "code6": ["300308"],
                "name": ["中际旭创"],
                "market": ["SZ"],
                "listing_date": [date(2012, 4, 10)],
                "listing_type": ["online_ipo"],
                "ipo_record_status": ["direct_ipo_available"],
                "predecessor_symbols": [None],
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
    _write_qdc_triage_fixture(qdc_root, with_security_links=True)
    initialize_market_store(market_db)

    monkeypatch.setenv("SERENDIPITY_APP_DB", str(app_db))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(market_db))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_root))

    out = run_qdc_eod_update(
        {
            "qdc_eod": {
                "source_root": str(qdc_root),
                "store_path": str(market_db),
                "domains": ["identity_calendar"],
                "target_date": "2026-12-08",
                "include_news_import": True,
                "news_sources": ["cls", "em", "ths", "cctv", "sina"],
                "include_brief_check": False,
                "include_domain_snapshots": False,
            }
        }
    )
    assert out["llm_calls"] == 0
    news_step = out["steps"]["news_import"]
    assert news_step["status"] == "succeeded"
    assert news_step["llm_calls"] == 0
    assert news_step["filtered_noise"] == 3
    assert news_step["inserted"] == 4


# ---------------------------------------------------------------------------
# N1.2: entity_clues 4 quality mechanisms
# ---------------------------------------------------------------------------

def test_unmapped_entity_clues_four_quality_mechanisms(isolated_env: Path) -> None:
    conn = get_conn()
    try:
        # Existing mapped object (should be excluded by Mechanism 3)
        _seed_object(conn, "obj_huawei", "华为", kind="organization", aliases=["华为技术"])

        now_iso = datetime.now(timezone.utc).isoformat()
        profiles = [
            # 1 & 2: NVIDIA / 英伟达 (alias merge + high-weight non-market)
            (
                "ep_1",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "technology",
                            "actors": ["英伟达", "公司", "华为"],
                            "objects": ["净利润", "Q3净利润", "归属于上市公司股东的净利润", "目标价", "上证指数"],
                            "claim": "英伟达发布新一代AI算力GPU芯片架构，数据中心需求强劲。",
                        }
                    ]
                },
            ),
            (
                "ep_2",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "order",
                            "actors": ["NVIDIA"],
                            "objects": ["AI服务器"],
                            "claim": "NVIDIA获得多家云厂商大规模AI算力芯片订单。",
                        }
                    ]
                },
            ),
            # 3 & 4: Homonym "苹果" (tech company vs agricultural commodity)
            (
                "ep_3",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "technology",
                            "actors": ["苹果"],
                            "objects": ["端侧AI手机"],
                            "claim": "苹果新一代手机搭载端侧AI芯片与大模型功能。",
                        }
                    ]
                },
            ),
            (
                "ep_4",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "order",
                            "actors": ["苹果"],
                            "objects": ["消费电子"],
                            "claim": "苹果手机供应链订单上修，半导体备货提速。",
                        }
                    ]
                },
            ),
            (
                "ep_5",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "price",
                            "actors": [],
                            "objects": ["苹果"],
                            "claim": "陕西产区冷库苹果现货与期货价格受天气减产影响大幅上涨，每吨涨幅明显。",
                        }
                    ]
                },
            ),
            (
                "ep_6",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "price",
                            "actors": [],
                            "objects": ["苹果"],
                            "claim": "农产品期货市场苹果库存下降，水果现货价格走强。",
                        }
                    ]
                },
            ),
            # 7 & 8: Pure [market]连板 noise entity (should be excluded when exclude_market_only=True)
            (
                "ep_7",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "market",
                            "actors": ["连板妖股甲"],
                            "objects": [],
                            "claim": "连板妖股甲午后封板涨停。",
                        }
                    ]
                },
            ),
            (
                "ep_8",
                {
                    "events": [
                        {
                            "event_id": "e0",
                            "category": "market",
                            "actors": ["连板妖股甲"],
                            "objects": [],
                            "claim": "连板妖股甲录得五连板。",
                        }
                    ]
                },
            ),
        ]

        for nid, prof in profiles:
            conn.execute(
                """
                INSERT INTO news_policy_raw_v2
                (news_id, published_at, event_date, title, summary, content, source_id, source, fetched_at)
                VALUES (?, NULL, '2026-12-08', ?, '', '', 'cls', '财联社', ?)
                """,
                (nid, nid, now_iso),
            )
            conn.execute(
                """
                INSERT INTO news_event_profile_v2
                (news_id, input_hash, material_json, request_json, prompt_version, schema_version, prompt_text, status, created_at, profile_json)
                VALUES (?, 'h', '{}', '{}', 'v4', 's1', 'p', 'succeeded', 1.0, ?)
                """,
                (nid, json.dumps(prof, ensure_ascii=False)),
            )
        conn.commit()

        before_obj_count = conn.execute("SELECT COUNT(*) FROM standard_object_v2").fetchone()[0]
        res = entity_clues.extract_unmapped_entity_clues(conn, min_news_count=2, exclude_market_only=True, limit=30)
        after_obj_count = conn.execute("SELECT COUNT(*) FROM standard_object_v2").fetchone()[0]

        # Mechanism 4: zero DB writes & zero LLM calls
        assert before_obj_count == after_obj_count == 1
        assert res["llm_calls"] == 0
        assert res["writes_performed"] is False

        names = [item["canonical_name"] for item in res["items"]]
        # Mechanism 1: stopwords, financial metrics, broad indices, and market-only entity excluded
        assert "公司" not in names
        assert "净利润" not in names
        assert "Q3净利润" not in names
        assert "归属于上市公司股东的净利润" not in names
        assert "目标价" not in names
        assert "上证指数" not in names
        assert "连板妖股甲" not in names
        # Mechanism 3a: already-mapped standard_object_v2 excluded
        assert "华为" not in names

        # Mechanism 3b: 英伟达 + NVIDIA merged into one clue with alias
        nv = next(item for item in res["items"] if item["canonical_name"] in {"英伟达", "NVIDIA"})
        assert nv["distinct_news_count"] == 2
        assert nv["non_market_event_count"] == 2
        assert len(nv["candidate_aliases"]) == 1
        assert nv["wizard_seed"]["target_route"] == "/?view=domain&section=config"
        assert len(nv["sample_claims"]) == 2

        # Mechanism 2: Homonym "苹果" split into two disjoint semantic clusters (tech vs commodity)
        apple_clusters = [item for item in res["items"] if item["canonical_name"] == "苹果"]
        assert len(apple_clusters) == 2
        ctx_labels = {c["context_label"] for c in apple_clusters}
        assert "科技/AI/电子" in ctx_labels
        assert "商品/能源/农业" in ctx_labels
        kinds = {c["suggested_kind"] for c in apple_clusters}
        assert "commodity" in kinds
    finally:
        conn.close()


def test_n0n1_route_counts_320_and_news_policy_19(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from app.main import create_app

    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    np_routes = [r for r in v2_routes if getattr(r, "path", "").startswith("/api/v2/news-policy")]
    assert len(v2_routes) == 397
    assert len(np_routes) == 19
    assert "app.api.research_lab" not in sys.modules
    assert "app.api.research_result_dialogue" not in sys.modules
