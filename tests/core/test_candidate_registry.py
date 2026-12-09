import uuid
from pathlib import Path

from datetime import date


def make_workspace_tmp_dir() -> Path:
    base = Path(__file__).resolve().parents[2] / "data_cache" / "pytest_tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = base / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def setup_isolated_db(tmp_dir: Path, monkeypatch):
    from db import connection

    db_path = tmp_dir / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_sync_domain_theme_registry_marks_research_themes_official(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_theme_registry, sync_domain_theme_registry

    anchor_date = date.today().isoformat()
    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (anchor_date, "solar_pv", "HJT", 88.0, 0, 0, 0, 0, "surging", 5),
    )
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (anchor_date, "solar_pv", "BC电池", 75.0, 0, 0, 0, 0, "budding", 2),
    )
    conn.execute(
        """INSERT INTO research_projects
           (created_date, domain_id, theme_name, source, status)
           VALUES (?,?,?,?,?)""",
        (anchor_date, "solar_pv", "HJT", "test", "active"),
    )
    conn.commit()
    conn.close()

    result = sync_domain_theme_registry("solar_pv", lookback_days=7)

    assert result["inserted"] == 2
    rows = list_theme_registry("solar_pv")
    status_map = {row["theme_name"]: row["status"] for row in rows}
    assert status_map["HJT"] == "official"
    assert status_map["BC电池"] == "candidate"


def test_generate_domain_change_report_surfaces_new_candidates(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import (
        generate_domain_change_report,
        set_theme_registry_status,
        sync_domain_theme_registry,
    )

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-03", "minor_metals_all", "稀土永磁", 81.0, 0, 0, 0, 0, "surging", 4),
    )
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-03", "minor_metals_all", "锑", 69.0, 0, 0, 0, 0, "budding", 1),
    )
    conn.commit()
    conn.close()

    sync_domain_theme_registry("minor_metals_all", lookback_days=7)
    set_theme_registry_status("minor_metals_all", "稀土永磁", "official", note="已人工确认")
    set_theme_registry_status("minor_metals_all", "锑", "candidate", note="待观察")

    report = generate_domain_change_report("minor_metals_all", report_date="2026-07-03", lookback_days=7)
    summary = report["summary"]

    assert summary["official_live_count"] == 1
    assert summary["new_candidate_count"] == 1
    assert summary["new_candidates"][0]["theme_name"] == "锑"


def test_set_candidate_row_status_updates_stock_candidate(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_stock_candidates, register_stock_candidate, set_candidate_row_status

    setup_isolated_db(tmp_dir, monkeypatch).close()
    row = register_stock_candidate(
        "solar_pv",
        "600438",
        "通威股份",
        theme_name="TOPCon",
        chain_node_id="cell",
        reason="题材热度联动",
        confidence=0.86,
        source="test",
    )

    updated = set_candidate_row_status("stock_candidate_pool", row["id"], "applied", note="人工转正")

    assert updated["status"] == "applied"
    rows = list_stock_candidates("solar_pv")
    assert rows[0]["approval_note"] == "人工转正"


def test_sync_domain_theme_registry_can_auto_generate_report(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_domain_change_reports, sync_domain_theme_registry

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO theme_hot_score
           (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
            score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-03", "ai_hardware", "CPO", 91.0, 0, 0, 0, 0, "surging", 7),
    )
    conn.commit()
    conn.close()

    result = sync_domain_theme_registry("ai_hardware", lookback_days=7, anchor_date="2026-07-03", auto_report=True)

    assert result["total_runtime_themes"] == 1
    reports = list_domain_change_reports("ai_hardware", limit=1)
    assert len(reports) == 1
    assert reports[0]["summary"]["new_candidate_count"] == 1


def test_sync_graph_supplement_candidates_creates_chain_candidates(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_chain_candidates, sync_graph_supplement_candidates

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO graph_supplement_suggestions
           (suggestion_id, domain_id, subchain_id, project_chain_id, confidence, status, payload_json)
           VALUES (?,?,?,?,?,?,?)""",
        (
            "sg-1",
            "solar_pv",
            "cell_chain",
            "proj-1",
            0.82,
            "pending",
            '{"node_label":"银包铜浆料","payload":{"label":"银包铜浆料","kind":"material"}}',
        ),
    )
    conn.commit()
    conn.close()

    result = sync_graph_supplement_candidates("solar_pv")

    assert result["inserted"] == 1
    rows = list_chain_candidates("solar_pv", statuses=["pending"])
    assert rows[0]["node_name"] == "银包铜浆料"


def test_sync_stock_candidates_from_scores_respects_watchlist(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_stock_candidates, sync_stock_candidates_from_scores

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO stock_five_dim_score
           (date, domain_id, stock_code, stock_name, theme_name, chain_node_id, total_score,
            score_purity, score_financial, score_capital, score_technical, score_risk, purity_grade, publish_date_used)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-03", "solar_pv", "600438", "通威股份", "TOPCon", "cell", 78.0, 0, 0, 0, 0, 0, "A", "2026-07-03"),
    )
    conn.execute(
        """INSERT INTO stock_five_dim_score
           (date, domain_id, stock_code, stock_name, theme_name, chain_node_id, total_score,
            score_purity, score_financial, score_capital, score_technical, score_risk, purity_grade, publish_date_used)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-03", "solar_pv", "601012", "隆基绿能", "TOPCon", "cell", 73.0, 0, 0, 0, 0, 0, "A", "2026-07-03"),
    )
    conn.execute(
        """INSERT INTO user_watchlist
           (stock_code, stock_name, domain_id, theme_name, chain_node_id, added_date, status)
           VALUES (?,?,?,?,?,?,?)""",
        ("600438", "通威股份", "solar_pv", "TOPCon", "cell", "2026-07-03", "watching"),
    )
    conn.commit()
    conn.close()

    result = sync_stock_candidates_from_scores("solar_pv", anchor_date="2026-07-03", score_threshold=55.0, per_theme_limit=3)

    assert result["inserted"] == 1
    rows = list_stock_candidates("solar_pv", statuses=["pending"])
    assert len(rows) == 1
    assert rows[0]["stock_code"] == "601012"


def test_refresh_domain_governance_aggregates_component_results(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain import candidate_registry as registry

    setup_isolated_db(tmp_dir, monkeypatch).close()

    monkeypatch.setattr(
        registry,
        "sync_domain_theme_registry",
        lambda domain_id, lookback_days, anchor_date, auto_report: {"inserted": 2, "total_runtime_themes": 3},
    )
    monkeypatch.setattr(
        registry,
        "sync_graph_supplement_candidates",
        lambda domain_id: {"inserted": 1, "scanned": 4},
    )
    monkeypatch.setattr(
        registry,
        "sync_stock_candidates_from_scores",
        lambda domain_id, anchor_date, score_threshold: {"inserted": 3, "themes": 2},
    )
    monkeypatch.setattr(
        registry,
        "generate_domain_change_report",
        lambda domain_id, report_date, lookback_days: {"id": 99, "domain_id": domain_id, "report_date": report_date},
    )

    result = registry.refresh_domain_governance(
        "solar_pv",
        anchor_date="2026-07-05",
        lookback_days=5,
        score_threshold=60.0,
        component_workers=3,
    )

    assert result["themes"]["inserted"] == 2
    assert result["chain_candidates"]["inserted"] == 1
    assert result["stock_candidates"]["inserted"] == 3
    assert result["report"]["id"] == 99


def test_refresh_domain_governance_can_run_serially(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain import candidate_registry as registry

    setup_isolated_db(tmp_dir, monkeypatch).close()
    call_order = []

    monkeypatch.setattr(
        registry,
        "sync_domain_theme_registry",
        lambda domain_id, lookback_days, anchor_date, auto_report: call_order.append("themes") or {"inserted": 1},
    )
    monkeypatch.setattr(
        registry,
        "sync_graph_supplement_candidates",
        lambda domain_id: call_order.append("chains") or {"inserted": 0},
    )
    monkeypatch.setattr(
        registry,
        "sync_stock_candidates_from_scores",
        lambda domain_id, anchor_date, score_threshold: call_order.append("stocks") or {"inserted": 0},
    )
    monkeypatch.setattr(
        registry,
        "generate_domain_change_report",
        lambda domain_id, report_date, lookback_days: None,
    )

    registry.refresh_domain_governance("solar_pv", component_workers=1)

    assert call_order == ["themes", "chains", "stocks"]


def test_register_stock_candidate_resolves_code_only_name(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_stock_candidates, register_stock_candidate

    setup_isolated_db(tmp_dir, monkeypatch).close()
    register_stock_candidate(
        "solar_pv",
        "002460",
        "002460",
        theme_name="solar_pv",
        reason="score candidate",
        confidence=0.7,
        source="test",
    )

    rows = list_stock_candidates("solar_pv", statuses=["pending"])
    assert rows[0]["stock_code"] == "002460"
    assert rows[0]["stock_name"] == "\u8d63\u950b\u9502\u4e1a"


def test_sync_stock_candidates_from_scores_resolves_missing_stock_name(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.domain.candidate_registry import list_stock_candidates, sync_stock_candidates_from_scores

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO stock_five_dim_score
           (date, domain_id, stock_code, stock_name, theme_name, chain_node_id, total_score,
            score_purity, score_financial, score_capital, score_technical, score_risk, purity_grade, publish_date_used)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-15", "solar_pv", "000426", "", "solar_pv", None, 66.0, 0, 0, 0, 0, 0, "B", "2026-07-15"),
    )
    conn.commit()
    conn.close()

    result = sync_stock_candidates_from_scores("solar_pv", anchor_date="2026-07-15", score_threshold=55.0, per_theme_limit=3)

    assert result["inserted"] == 1
    rows = list_stock_candidates("solar_pv", statuses=["pending"])
    assert rows[0]["stock_code"] == "000426"
    assert rows[0]["stock_name"] == "\u5174\u4e1a\u94f6\u9521"

