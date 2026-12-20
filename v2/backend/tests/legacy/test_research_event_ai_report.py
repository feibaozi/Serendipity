from fastapi.testclient import TestClient
import json
import pytest

from app import db
from app.main import app
from app.research import event_report
from app.db.connection import get_conn, init_db
from app.research.event_report import save_research_event_report_feedback


def _report_reply(content, validate, **metadata):
    try:
        sections = validate(content)
    except ValueError:
        return {'status':'failed','error_category':'invalid_report'}
    return {'status':'success','content':content,'validated':sections,**metadata}


def _explanation() -> dict:
    return {
        "ok": True,
        "data": {
            "conclusion": {"label": "趋势延续", "reason": "T+5 与 T+20 均跑赢基准", "quality_status": "passed", "confidence": "medium"},
            "thesis": {"theme_name": "示例题材", "event_date": "2026-08-14", "stock_count": 2},
            "decision_chain": {
                "version": "research_decision_chain_explanation_v1",
                "status": "partial",
                "available_count": 3,
                "required_count": 4,
                "missing_nodes": ["market_confirmation"],
                "nodes": [],
            },
            "evidence_chain": [{"key": "theme_score", "label": "题材评分", "value": 78, "status": "available"}],
            "score_timeline": [{"trade_date": "2026-08-14", "theme_score": 78, "action_label": "track"}],
            "return_validation": {
                "settlement_status": "partial",
                "settled_horizons": [5],
                "horizon_count": 2,
                "horizons": [],
            },
            "risk_flags": [{"code": "input_quality_partial", "label": "输入质量部分可用", "severity": "warning"}],
            "sources": ["research_event_v2", "research_basket_return_v2"],
            "future_data_used": False,
        },
        "error": None,
    }


def _event() -> dict:
    return {
        "ok": True,
        "data": {
            "event": {
                "research_event_id": "re-demo",
                "event_type": "theme_push",
                "event_time": "2026-08-14T09:30:00+08:00",
                "domain_id": "demo",
                "theme_id": "theme-demo",
                "status": "active",
                "scope_status": "resolved",
                "universe_snapshot_id": "uv-demo",
                "metadata": {"theme_name": "示例题材"},
            },
            "basket": [
                {"stock_code": "000001.SZ", "stock_name": "示例公司", "weight": 0.5, "entry_trade_date": "2026-08-14", "entry_price": 10, "selection_reason": {"method": "equal"}},
            ],
            "returns": [
                {"horizon_days": 5, "calc_date": "2026-08-21", "status": "settled", "basket_return_pct": 4, "benchmark_return_pct": 1, "excess_return_pct": 3, "max_drawdown_pct": -2, "detail": {"review": {"summary": "跑赢基准"}, "attribution": {"top_contributors": [{"stock_code": "000001.SZ", "stock_name": "示例公司", "contribution_pct": 2}]}}},
            ],
        },
        "error": None,
    }


def test_report_messages_preserve_complete_fact_json_beyond_old_character_limit():
    facts = {'research_event_id': 're-long', 'evidence_chain': [{'detail': '原始依据' * 5000}],
             'risk_flags': ['forward_data_incomplete'], 'future_data_used': False}
    messages = event_report.build_research_event_report_messages(facts)
    payload = messages[1]['content'].split('\n', 1)[1]
    assert len(payload) > 16000
    assert json.loads(payload) == facts


def test_research_event_report_builds_bounded_prompt_and_persists(monkeypatch):
    captured = {}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["task"] = kwargs

    class FakeRouter:
        def run_report_task(self, task, validate):
            return _report_reply("## 复盘结论\n趋势延续\n## 主要驱动\n评分与收益一致\n## 贡献个股\n000001.SZ 示例公司\n## 风险与数据缺口\n结算尚不完整\n## 后续观察\n等待 T+10。", validate,
                key_slot="agnes_primary",model="agnes-2.0-flash",selection_reason="preferred_slot")

    monkeypatch.setattr(event_report, "build_research_event_explanation", lambda _: _explanation())
    monkeypatch.setattr(event_report, "get_research_event", lambda *_args, **_kwargs: _event())
    monkeypatch.setattr(event_report, "load_stored_research_event_report", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(event_report, "_persist_report", lambda data: {**data, "cache_source": "database"})
    monkeypatch.setattr(event_report, "load_shared_router", lambda: (FakeTask, lambda: FakeRouter(), lambda _: "其他"))

    result = event_report.run_research_event_report("re-demo")

    assert result["ok"] is True
    assert result["data"]["sections"]["复盘结论"] == "趋势延续"
    assert captured["task"]["task_type"] == "L5_research_event_report"
    assert "max_tokens" not in captured["task"]  # The selected model sets its own output budget.
    assert "不得补造价格" in captured["task"]["messages"][0]["content"]
    assert "decision_chain" in captured["task"]["messages"][1]["content"]
    assert result["data"]["facts"]["decision_chain"]["available_count"] == 3
    assert "示例公司" in captured["task"]["messages"][1]["content"]


def test_research_event_report_reuses_same_fact_signature_without_llm(monkeypatch):
    saved = {"status": "success", "content": "已保存报告", "cache_source": "database"}
    monkeypatch.setattr(event_report, "build_research_event_explanation", lambda _: _explanation())
    monkeypatch.setattr(event_report, "get_research_event", lambda *_args, **_kwargs: _event())
    monkeypatch.setattr(event_report, "load_stored_research_event_report", lambda *_args, **_kwargs: saved)
    monkeypatch.setattr(event_report, "load_shared_router", lambda: (_ for _ in ()).throw(AssertionError("same facts must reuse report")))

    result = event_report.run_research_event_report("re-demo")

    assert result["ok"] is True
    assert result["data"]["content"] == "已保存报告"


def test_research_event_report_rejects_incomplete_llm_output(monkeypatch):
    class FakeTask:
        def __init__(self, **kwargs):
            pass

    class FakeRouter:
        def run_report_task(self, task, validate):
            return _report_reply("## 复盘结论\n-",validate)

    monkeypatch.setattr(event_report, "build_research_event_explanation", lambda _: _explanation())
    monkeypatch.setattr(event_report, "get_research_event", lambda *_args, **_kwargs: _event())
    monkeypatch.setattr(event_report, "load_stored_research_event_report", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(event_report, "load_shared_router", lambda: (FakeTask, lambda: FakeRouter(), lambda _: "其他"))
    monkeypatch.setattr(event_report, "_persist_report", lambda _: (_ for _ in ()).throw(AssertionError("incomplete report must not persist")))

    result = event_report.run_research_event_report("re-demo")

    assert result["ok"] is False
    assert "未保存" in result["error"]


def test_research_event_report_rejects_long_output_missing_required_sections(monkeypatch):
    class FakeTask:
        def __init__(self, **kwargs):
            pass

    class FakeRouter:
        def run_report_task(self, task, validate):
            return _report_reply('## 复盘结论\n' + '仅有部分收益事实。' * 12 +
                    '\n## 主要驱动\n依据有限。\n## 贡献个股\n尚未完整输出',validate)

    monkeypatch.setattr(event_report, 'build_research_event_explanation', lambda _: _explanation())
    monkeypatch.setattr(event_report, 'get_research_event', lambda *_args, **_kwargs: _event())
    monkeypatch.setattr(event_report, 'load_stored_research_event_report', lambda *_args: None)
    monkeypatch.setattr(event_report, 'load_shared_router', lambda: (FakeTask, lambda: FakeRouter(), lambda _: '其他'))
    monkeypatch.setattr(event_report, '_persist_report', lambda _: pytest.fail('Incomplete report must not persist'))
    result = event_report.run_research_event_report('re-demo')
    assert result['ok'] is False
    assert '未保存' in result['error']


def test_research_event_ai_report_api_reads_and_generates(monkeypatch):
    from app.api import research as api_research

    generated = {"status": "success", "research_event_id": "re-demo", "content": "报告"}
    monkeypatch.setattr(api_research, "run_research_event_report", lambda event_id: {"ok": True, "data": {**generated, "research_event_id": event_id}, "error": None})
    monkeypatch.setattr(api_research, "load_latest_research_event_report", lambda event_id: {**generated, "research_event_id": event_id})
    client = TestClient(app)

    post_response = client.post("/api/v2/research/events/re-demo/ai-report", json={"confirm_paid_llm": True})
    get_response = client.get("/api/v2/research/events/re-demo/ai-report")

    assert post_response.status_code == 200
    assert post_response.json()["data"]["research_event_id"] == "re-demo"
    assert get_response.status_code == 200
    assert get_response.json()["data"]["content"] == "报告"


def test_research_event_report_feedback_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setattr(db.connection, "get_v2_db_path", lambda: tmp_path / "report_feedback.db")
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO research_event_v2
            (research_event_id, event_time, event_type, domain_id, theme_id, status, metadata_json, created_at)
            VALUES ('re-feedback', '2026-08-14T00:00:00+08:00', 'theme_push', 'demo', 'theme-demo', 'active', '{}', '2026-08-14')
            """
        )
        conn.execute(
            """
            INSERT INTO research_event_ai_report_v2
            (report_id, research_event_id, report_version, input_signature, status, content,
             sections_json, input_quality_status, settlement_status, source_tables_json,
             source_dates_json, facts_json, created_at, updated_at)
            VALUES ('report-feedback', 're-feedback', 'research_event_ai_report_v1', 'sig-a', 'success',
                    '报告内容', '{}', 'partial', 'pending', '[]', '[]', '{}', '2026-08-14', '2026-08-14')
            """
        )
        conn.commit()
    finally:
        conn.close()

    first = save_research_event_report_feedback(
        research_event_id='re-feedback', report_id='report-feedback', rating='helpful', comment='事实链清晰'
    )
    second = save_research_event_report_feedback(
        research_event_id='re-feedback', report_id='report-feedback', rating='needs_revision', comment='补充数据缺口'
    )

    assert first["ok"] is True
    assert second["data"]["rating"] == "needs_revision"
    assert second["data"]["comment"] == "补充数据缺口"
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS count, rating, input_signature FROM research_event_ai_report_feedback_v2 WHERE report_id='report-feedback'"
        ).fetchone()
    finally:
        conn.close()
    assert row["count"] == 1
    assert row["rating"] == "needs_revision"
    assert row["input_signature"] == "sig-a"


def test_report_identity_separates_versions_for_identical_facts():
    init_db()
    with get_conn() as conn:
        conn.execute("""INSERT INTO research_event_v2
            (research_event_id,event_time,event_type,domain_id,theme_id,status,metadata_json,created_at)
            VALUES ('re-version','2026-09-30','theme_push','demo','theme','active','{}','2026-10-28')""")
        conn.commit()
    data = {'research_event_id':'re-version','input_signature':'same-facts',
            'status':'success','content':'First response','report_version':'v1'}
    first = event_report._persist_report(data)
    second = event_report._persist_report({**data,'report_version':'v2','content':'New response'})
    assert first['report_id'] != second['report_id']
    assert second['report_version'] == 'v2' and second['content'] == 'New response'


def test_research_event_report_feedback_api_validates_and_persists(monkeypatch):
    from app.api import research as api_research

    monkeypatch.setattr(
        api_research,
        "save_research_event_report_feedback",
        lambda **kwargs: {"ok": True, "data": kwargs, "error": None},
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/research/events/re-demo/ai-report/feedback",
        json={"report_id": "report-demo", "rating": "helpful", "comment": "有帮助"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["rating"] == "helpful"
    invalid = client.post(
        "/api/v2/research/events/re-demo/ai-report/feedback",
        json={"report_id": "report-demo", "rating": "unknown", "comment": ""},
    )
    assert invalid.status_code == 422
