import uuid
from pathlib import Path

from db import connection


def make_workspace_tmp_dir() -> Path:
    base = Path(__file__).resolve().parents[2] / "data_cache" / "pytest_tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = base / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def setup_isolated_db(tmp_dir: Path, monkeypatch):
    db_path = tmp_dir / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_actionable_report_tracks_pending_theme_queue(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import set_theme_registry_status, sync_domain_theme_registry
    from core.domain.change_report import create_or_update_domain_change_report, get_latest_actionable_report, sync_latest_domain_change_report

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-04", "demo_domain", "Alpha", 88.0, 0, 0, 0, 0, "surging", 3),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("demo_domain", lookback_days=7, anchor_date="2026-07-04")
    create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)

    actionable = get_latest_actionable_report("demo_domain")
    assert actionable is not None
    assert actionable["action_counts"]["themes"] == 1
    assert actionable["action_counts"]["total"] == 1

    set_theme_registry_status("demo_domain", "Alpha", "official", note="approved")
    synced = sync_latest_domain_change_report("demo_domain")
    assert synced is not None
    assert synced["status"] == "applied"


def test_followup_completion_can_auto_close_latest_report(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.change_report import create_or_update_domain_change_report, get_latest_actionable_report, list_domain_change_reports
    from core.domain.followup_tasks import register_followup_task, set_followup_task_status

    setup_isolated_db(tmp_dir, monkeypatch).close()

    task = register_followup_task(
        "demo_domain",
        "stock",
        "600001",
        "stock_score_backfill",
        "Backfill stock score",
        details={"stock_code": "600001"},
    )
    create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)

    actionable = get_latest_actionable_report("demo_domain")
    assert actionable is not None
    assert actionable["action_counts"]["followups"] == 1

    set_followup_task_status(int(task["id"]), "completed", note="done")
    reports = list_domain_change_reports("demo_domain", limit=1)
    assert reports[0]["status"] == "applied"


def test_actionable_report_exposes_focus_section_and_digest(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import register_stock_candidate, sync_domain_theme_registry
    from core.domain.change_report import create_or_update_domain_change_report, get_latest_actionable_report
    from core.domain.followup_tasks import register_followup_task

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-04", "demo_domain", "Alpha", 88.0, 0, 0, 0, 0, "surging", 3),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("demo_domain", lookback_days=7, anchor_date="2026-07-04")
    register_stock_candidate(
        "demo_domain",
        "600001",
        "Example Co",
        theme_name="Alpha",
        chain_node_id="node-1",
        reason="score based",
        confidence=0.91,
        source="test",
    )
    register_followup_task(
        "demo_domain",
        "stock",
        "600001",
        "stock_score_backfill",
        "Backfill stock score",
        details={"stock_code": "600001", "stock_name": "Example Co"},
    )

    create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)
    actionable = get_latest_actionable_report("demo_domain")

    assert actionable is not None
    assert actionable["focus_section"].endswith("回填任务")
    assert any("题材候选" in line for line in actionable["digest_lines"])
    assert any("个股候选" in line for line in actionable["digest_lines"])
    assert any("待回填任务" in line for line in actionable["digest_lines"])


def test_report_refresh_preserves_reviewed_status_while_queue_still_pending(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import sync_domain_theme_registry
    from core.domain.change_report import create_or_update_domain_change_report, set_domain_change_report_status, list_domain_change_reports

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-04", "demo_domain", "Alpha", 88.0, 0, 0, 0, 0, "surging", 3),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("demo_domain", lookback_days=7, anchor_date="2026-07-04")
    report = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)
    set_domain_change_report_status(int(report["id"]), "reviewed", note="manual review")

    refreshed = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)

    assert refreshed["status"] == "reviewed"
    reports = list_domain_change_reports("demo_domain", limit=1)
    assert reports[0]["status"] == "reviewed"


def test_report_refresh_reopens_from_applied_when_new_actions_appear(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.change_report import create_or_update_domain_change_report, set_domain_change_report_status
    from core.domain.followup_tasks import register_followup_task

    setup_isolated_db(tmp_dir, monkeypatch).close()

    report = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)
    assert report["status"] == "applied"

    register_followup_task(
        "demo_domain",
        "stock",
        "600001",
        "stock_score_backfill",
        "Backfill stock score",
        details={"stock_code": "600001"},
    )
    refreshed = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)

    assert refreshed["status"] == "pending"



def test_change_report_persists_llm_digest_when_router_succeeds(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import sync_domain_theme_registry
    from core.domain.change_report import create_or_update_domain_change_report

    class FakeRouter:
        def run_task(self, task):
            assert task.task_type == "L5_governance_digest"
            return {
                "status": "success",
                "content": "governance digest summary",
                "model": "glm-4.7-flash",
                "key_slot": "glm_batch",
                "selection_reason": "preferred_slot",
                "cache_hit": False,
            }

    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: FakeRouter())

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-04", "demo_domain", "Alpha", 88.0, 0, 0, 0, 0, "surging", 3),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("demo_domain", lookback_days=7, anchor_date="2026-07-04")
    report = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)

    llm_digest = (report.get("summary") or {}).get("llm_digest") or {}
    assert llm_digest.get("status") == "success"
    assert llm_digest.get("text") == "governance digest summary"
    assert llm_digest.get("key_slot") == "glm_batch"


def test_change_report_falls_back_when_llm_digest_generation_fails(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import sync_domain_theme_registry
    from core.domain.change_report import create_or_update_domain_change_report, get_latest_actionable_report

    class BrokenRouter:
        def run_task(self, task):
            raise RuntimeError("router offline")

    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: BrokenRouter())

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-04", "demo_domain", "Alpha", 88.0, 0, 0, 0, 0, "surging", 3),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("demo_domain", lookback_days=7, anchor_date="2026-07-04")
    report = create_or_update_domain_change_report("demo_domain", report_date="2026-07-04", lookback_days=7)
    actionable = get_latest_actionable_report("demo_domain")

    llm_digest = (report.get("summary") or {}).get("llm_digest") or {}
    assert llm_digest.get("status") == "failed"
    assert "router offline" in str(llm_digest.get("reason") or "")
    assert actionable is not None
    assert actionable["action_counts"]["themes"] == 1
    assert actionable.get("llm_digest_text") == ""
