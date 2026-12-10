from __future__ import annotations

from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
import threading

import pytest

from app.db.connection import (
    get_daily_facts_path,
    get_market_db_path,
    get_project_root,
    get_v2_db_path,
)
import app.main as main_module


def _run_sync_coro(coro):
    """Step an await-free coroutine without creating a Windows asyncio socketpair."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise AssertionError("Expected synchronous completion of lifespan coroutine")


def _route_paths(fastapi_app) -> set[str]:
    return {getattr(route, "path", "") for route in fastapi_app.routes}


def test_sealed_multi_agent_disabled_by_default_and_no_worker_threads(monkeypatch):
    monkeypatch.delenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raising=False)
    assert main_module.is_sealed_multi_agent_enabled() is False

    called = {"reviewer": False, "worker": False}

    @contextmanager
    def fake_reviewer(_app):
        called["reviewer"] = True
        yield None

    @asynccontextmanager
    async def fake_worker(_app):
        called["worker"] = True
        yield

    monkeypatch.setattr(main_module, "local_reviewer_lifespan", fake_reviewer)
    monkeypatch.setattr(main_module, "team_worker_lifespan", fake_worker)

    app = main_module.create_app()
    paths = _route_paths(app)
    multi_agent_paths = [p for p in paths if p.startswith("/api/v2/research-lab")]
    assert multi_agent_paths == []
    # Core business routes remain intact
    assert "/api/v2/health" in paths
    assert "/api/v2/workbench/graph" in paths
    assert "/api/v2/scheduler/runs" in paths

    before_threads = {t.name for t in threading.enumerate()}

    async def _run_lifespan():
        async with app.router.lifespan_context(app):
            during_threads = {t.name for t in threading.enumerate()}
            assert not any(
                "team-review-worker" in name or "result-review-worker" in name
                for name in during_threads - before_threads
            )

    _run_sync_coro(_run_lifespan())
    assert called == {"reviewer": False, "worker": False}


@pytest.mark.parametrize("raw_value", ["0", "false", "FALSE", "", "   ", "no"])
def test_sealed_multi_agent_falsy_values_stay_disabled(monkeypatch, raw_value):
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raw_value)
    assert main_module.is_sealed_multi_agent_enabled() is False
    app = main_module.create_app()
    assert not any(p.startswith("/api/v2/research-lab") for p in _route_paths(app))


@pytest.mark.parametrize("raw_value", ["1", "true", "TRUE", " 1 "])
def test_sealed_multi_agent_opt_in_restores_all_routes_and_lifespan(monkeypatch, raw_value):
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", raw_value)
    assert main_module.is_sealed_multi_agent_enabled() is True

    called = {"reviewer": False, "worker": False}

    @contextmanager
    def fake_reviewer(_app):
        called["reviewer"] = True
        yield None

    @asynccontextmanager
    async def fake_worker(_app):
        called["worker"] = True
        yield

    monkeypatch.setattr(main_module, "local_reviewer_lifespan", fake_reviewer)
    monkeypatch.setattr(main_module, "team_worker_lifespan", fake_worker)

    from app.api.research_lab import router as research_lab_router
    from app.api.research_result_dialogue import router as research_result_dialogue_router
    from app.api.research_team_alignment import router as research_team_alignment_router
    from app.api.research_team_inbox import router as research_team_inbox_router

    app = main_module.create_app()
    multi_agent_routes = [
        route
        for route in app.routes
        if getattr(route, "path", "").startswith("/api/v2/research-lab")
    ]
    expected_count = sum(
        len(router.routes)
        for router in (
            research_lab_router,
            research_team_inbox_router,
            research_team_alignment_router,
            research_result_dialogue_router,
        )
    )
    assert len(multi_agent_routes) == expected_count
    assert expected_count >= 100

    async def _run_lifespan():
        async with app.router.lifespan_context(app):
            pass

    _run_sync_coro(_run_lifespan())
    assert called == {"reviewer": True, "worker": True}


def test_sealed_multi_agent_lazy_load_in_fresh_process():
    import os
    import subprocess
    import sys

    backend_dir = Path(__file__).resolve().parents[1]
    base_env = dict(os.environ)
    base_env.pop("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", None)

    probe_default = (
        "import sys; from app.main import create_app; "
        "app = create_app(); "
        "assert 'app.api.research_team_worker' not in sys.modules, 'worker eagerly imported'; "
        "assert 'app.research_lab.team_dispatch' not in sys.modules, 'team_dispatch eagerly imported'; "
        "assert 'app.api.research_lab' not in sys.modules, 'research_lab eagerly imported'; "
        "assert not any(getattr(r, 'path', '').startswith('/api/v2/research-lab') for r in app.routes)"
    )
    res_default = subprocess.run(
        [sys.executable, "-c", probe_default],
        cwd=str(backend_dir),
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_default.returncode == 0, res_default.stderr

    opt_in_env = {**base_env, "SERENDIPITY_ENABLE_SEALED_MULTI_AGENT": "1"}
    probe_opt_in = (
        "import sys; from app.main import create_app; "
        "app = create_app(); "
        "routes = [getattr(r, 'path', '') for r in app.routes if getattr(r, 'path', '').startswith('/api/v2/research-lab')]; "
        "assert len(routes) >= 100, f'expected >=100 sealed routes, got {len(routes)}'; "
        "assert 'app.api.research_lab' in sys.modules"
    )
    res_opt_in = subprocess.run(
        [sys.executable, "-c", probe_opt_in],
        cwd=str(backend_dir),
        env=opt_in_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_opt_in.returncode == 0, res_opt_in.stderr


def test_dual_db_paths_env_override_and_default_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("SERENDIPITY_APP_DB", raising=False)
    monkeypatch.delenv("SERENDIPITY_MARKET_DB", raising=False)
    monkeypatch.delenv("SERENDIPITY_DAILY_FACTS_DB", raising=False)

    assert get_v2_db_path() == get_project_root() / "data" / "serendipity_v2.db"
    assert get_market_db_path(configured_only=True) is None
    assert get_market_db_path(True) is None
    assert get_market_db_path() == Path("D:/数据/SerendipityDATAbase/qdc_market.sqlite").resolve()
    assert get_daily_facts_path(configured_only=True) is None

    # Whitespace-only env values behave as unconfigured
    monkeypatch.setenv("SERENDIPITY_APP_DB", "   ")
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", "  ")
    assert get_v2_db_path() == get_project_root() / "data" / "serendipity_v2.db"
    assert get_market_db_path(configured_only=True) is None

    custom_app = tmp_path / "custom_app.sqlite"
    custom_market = tmp_path / "custom_market.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(custom_app))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(custom_market))

    assert get_v2_db_path() == custom_app.resolve()
    assert get_market_db_path() == custom_market.resolve()
    assert get_market_db_path(configured_only=True) == custom_market.resolve()


def test_first_contract_and_env_example_recorded():
    root = get_project_root()
    contract = (root / "v2/docs/audits/qdc-platform-database/first-contract.md").read_text(encoding="utf-8")
    assert "15/15" in contract
    assert "yuan" in contract
    assert "600519.XSHG" in contract
    assert "300750.XSHE" in contract
    assert "000001.XSHE" in contract

    env_example = (root / ".env.example").read_text(encoding="utf-8")
    for key in (
        "SERENDIPITY_QDC_ROOT=",
        "SERENDIPITY_MARKET_DB=",
        "SERENDIPITY_APP_DB=",
        "SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=0",
        "SERENDIPITY_DAILY_FACTS_DB=",
        "SERENDIPITY_BOARD_FACTS_DB=",
    ):
        assert key in env_example
