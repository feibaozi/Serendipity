from __future__ import annotations
from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys


def _load_dotenv_file(env_path: Path) -> None:
    """Load missing env vars from a .env file (override=False, silent, never logs values)."""
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        os.environ.setdefault(key, val)


def _autoload_project_dotenv() -> None:
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if os.environ.get("SERENDIPITY_SKIP_DOTENV", "").strip() == "1":
        return
    _load_dotenv_file(Path(__file__).resolve().parents[3] / ".env")


_autoload_project_dotenv()

from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response

from app.api.data_browser import router as data_browser_router
from app.api.evidence import router as evidence_router
from app.api.backtests import router as backtests_router
from app.api.data_history import router as data_history_router
from app.api.domains import router as domains_router
from app.api.health import router as health_router
from app.api.market import router as market_router
from app.api.market_discovery import router as market_discovery_router
from app.api.market_universe import router as market_universe_router
from app.api.llm import router as llm_router
from app.api.news_policy import router as news_policy_router
from app.api.object_graph import router as object_graph_router
from app.api.workbench import router as workbench_router
from app.api.overseas_facts import router as overseas_facts_router
from app.api.research import router as research_router
from app.api.stocks import router as stocks_router
from app.api.scores import router as scores_router
from app.api.signals import router as signals_router
from app.api.scheduler import router as scheduler_router
from app.api.quant_studio import router as quant_studio_router
from app.api.global_ref import router as global_ref_router
from app.api.research_notes import router as research_notes_router
from app.api.workspace_cockpit import router as workspace_cockpit_router

# Lazy-loaded only when SERENDIPITY_ENABLE_SEALED_MULTI_AGENT=1 (kept overridable for tests)
local_reviewer_lifespan = None
team_worker_lifespan = None


class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


@asynccontextmanager
async def research_lifespan(app):
    reviewer_fn = local_reviewer_lifespan
    if reviewer_fn is None:
        from app.api.research_team_local_reviewer import mounted as reviewer_fn
    worker_fn = team_worker_lifespan
    if worker_fn is None:
        from app.api.research_team_worker import lifespan as worker_fn
    with reviewer_fn(app) as dedicated:
        # None is the team worker's queue-only context: its inline inbox hook
        # receives no reviewer. The real app retains reviewer status for GET.
        async with worker_fn(None if dedicated else app):
            try:
                yield
            finally:
                if dedicated:
                    dedicated.stop()


def is_sealed_multi_agent_enabled() -> bool:
    """Explicit opt-in gate for sealed multi-agent routes and background workers."""
    raw = os.environ.get("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "")
    return raw.strip().lower() in {"1", "true"}


def create_app() -> FastAPI:
    enable_sealed_multi_agent = is_sealed_multi_agent_enabled()
    app = FastAPI(
        lifespan=research_lifespan if enable_sealed_multi_agent else None,
        title="Serendipity V2 API",
        version="0.1.0",
        description="React/FastAPI rewrite foundation for Serendipity.",
        default_response_class=UTF8JSONResponse,
    )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        return Response(
            content='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="#31536f"/><path d="M16 17h32v7H24v8h21v7H24v8h24v7H16z" fill="#ffffff"/></svg>',
            media_type="image/svg+xml",
        )

    @app.middleware("http")
    async def add_json_charset(request, call_next):
        response = await call_next(request)
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("application/json") and "charset=" not in content_type:
            response.headers["content-type"] = "application/json; charset=utf-8"
        return response

    app.include_router(health_router, prefix="/api/v2")
    app.include_router(data_browser_router, prefix="/api/v2")
    app.include_router(evidence_router, prefix="/api/v2")
    app.include_router(backtests_router, prefix="/api/v2")
    app.include_router(data_history_router, prefix="/api/v2")
    app.include_router(domains_router, prefix="/api/v2")
    app.include_router(market_router, prefix="/api/v2")
    app.include_router(market_discovery_router, prefix="/api/v2")
    app.include_router(market_universe_router, prefix="/api/v2")
    app.include_router(llm_router, prefix="/api/v2")
    app.include_router(news_policy_router, prefix="/api/v2")
    app.include_router(object_graph_router, prefix="/api/v2")
    app.include_router(workbench_router, prefix="/api/v2")
    from app.api.text_research import router as text_research_router
    app.include_router(text_research_router, prefix="/api/v2")
    app.include_router(overseas_facts_router, prefix="/api/v2")
    app.include_router(research_router, prefix="/api/v2")
    from app.api.single_agent import router as single_agent_router
    app.include_router(single_agent_router, prefix="/api/v2")
    if enable_sealed_multi_agent:
        from app.api.research_lab import router as research_lab_router
        from app.api.research_team_inbox import router as research_team_inbox_router
        from app.api.research_team_alignment import router as research_team_alignment_router
        from app.api.research_result_dialogue import router as research_result_dialogue_router

        app.include_router(research_lab_router, prefix="/api/v2")
        app.include_router(research_team_inbox_router, prefix="/api/v2")
        app.include_router(research_team_alignment_router, prefix="/api/v2")
        app.include_router(research_result_dialogue_router, prefix="/api/v2")
    app.include_router(stocks_router, prefix="/api/v2")
    app.include_router(scores_router, prefix="/api/v2")
    app.include_router(signals_router, prefix="/api/v2")
    app.include_router(scheduler_router, prefix="/api/v2")
    app.include_router(quant_studio_router, prefix="/api/v2")
    app.include_router(global_ref_router, prefix="/api/v2")
    app.include_router(research_notes_router, prefix="/api/v2")
    app.include_router(workspace_cockpit_router, prefix="/api/v2")
    return app


app = create_app()
