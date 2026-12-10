"""Read-only and approval-gated API routes for the active single-agent research lab.

Mounted independently of the sealed multi-agent routes so /?tool=research-lab
works out of the box on host Python (no deepagents/docker required for read-only
session/plan/artifact browsing) when SERENDIPITY_ENABLE_SEALED_MULTI_AGENT is disabled.
Zero background worker threads and zero automatic LLM or Docker execution.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db.connection import get_project_root
from app.research_lab import single_agent_bridge, single_agent_dataset
from app.research_lab.planning import seal
from app.research_lab.single_agent_facts import plan_facts

router = APIRouter(prefix="/single-agent", tags=["single-agent"])
_execute_lock = Lock()
_SESSION_RE = re.compile(r"^[A-Za-z0-9-]+$")


def get_single_agent_root() -> Path:
    configured = (os.environ.get("SERENDIPITY_SINGLE_AGENT_ROOT") or "").strip()
    if configured:
        return Path(configured).resolve()
    return (get_project_root() / "data" / "single_agent").resolve()


def _session_dir(session_id: str) -> Path:
    if not _SESSION_RE.fullmatch(session_id) or session_id == "shared":
        raise HTTPException(status_code=400, detail="Invalid session id")
    root = get_single_agent_root()
    target = (root / session_id).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        raise HTTPException(status_code=404, detail="Single-agent session not found")
    return target


def _safe_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _read_verified_plan(directory: Path) -> dict[str, Any]:
    plan = _safe_json(directory / "plan.json")
    if plan is None:
        raise ValueError("No submitted plan")
    if plan.get("plan_id") != seal({k: v for k, v in plan.items() if k != "plan_id"}):
        raise ValueError("Plan changed; review current version")
    return plan


def _read_session_state(directory: Path) -> dict[str, Any]:
    """Pure read-only state derivation matching single_agent_state.current_state without docker/deepagents."""
    closure = single_agent_bridge.read_closure(directory)
    state: dict[str, Any] = {
        "phase": "research",
        "reviewed": False,
        "delivered": False,
        "closed": bool(closure and closure.get("closed")),
        "closed_at": closure.get("closed_at") if closure else None,
        "closure_note": closure.get("note") if closure else None,
    }
    plan = _safe_json(directory / "plan.json")
    if plan is None or not plan.get("plan_id"):
        return state
    identity = str(plan["plan_id"])
    method = _safe_json(directory / "method.json")
    plan_method_ver = (plan.get("method") or {}).get("version")
    if method is None or method.get("version") != plan_method_ver:
        state.update(phase="plan_outdated", plan_id=identity)
        return state
    state.update(plan_id=identity, phase="awaiting_approval")
    execution = _safe_json(directory / f"execution-{identity}.json")
    if execution is None:
        return state
    exec_state = str(execution.get("state") or "unknown")
    state.update(
        phase=exec_state,
        approved=bool(execution.get("approved", exec_state == "succeeded")),
    )
    if exec_state != "succeeded":
        return state
    review = _safe_json(directory / f"review-{identity}.json")
    state["phase"] = "awaiting_review"
    if review is None or review.get("passed") is not True:
        return state
    binding = seal(execution)
    if review.get("binding") != binding:
        return state
    state.update(
        phase="awaiting_delivery",
        reviewed=True,
        review={k: review.get(k) for k in ("checks", "passed", "calendar_verified")},
    )
    current = _safe_json(directory / "current.json")
    if current is not None and current.get("delivered_execution") == binding:
        state.update(phase="delivered", delivered=True)
    return state


def _session_summary(directory: Path) -> dict[str, Any]:
    state = _read_session_state(directory)
    plan = _safe_json(directory / "plan.json")
    session_meta = _safe_json(directory / "session_meta.json")
    turn_status = single_agent_bridge.read_turn_status(directory)
    plan_id = (plan or {}).get("plan_id") or state.get("plan_id")
    execution = _safe_json(directory / f"execution-{plan_id}.json") if plan_id else None
    stat = directory.stat()
    updated_ts = stat.st_mtime
    for fname in (
        "current.json",
        "plan.json",
        "turn_status.json",
        "closure.json",
        f"execution-{plan_id}.json" if plan_id else "",
    ):
        if fname and (directory / fname).is_file():
            updated_ts = max(updated_ts, (directory / fname).stat().st_mtime)
    return {
        "session_id": directory.name,
        "phase": state.get("phase", "research"),
        "plan_id": plan_id,
        "reviewed": bool(state.get("reviewed")),
        "delivered": bool(state.get("delivered")),
        "closed": bool(state.get("closed")),
        "closed_at": state.get("closed_at"),
        "closure_note": state.get("closure_note"),
        "turn_state": turn_status.get("status", "idle"),
        "research_purpose": (plan or {}).get("research_purpose") or (session_meta or {}).get("title"),
        "artifact_count": len((execution or {}).get("artifacts") or []),
        "execution_state": (execution or {}).get("state"),
        "updated_at": datetime.fromtimestamp(updated_ts, tz=timezone.utc).isoformat(),
    }


@router.get("/runtime-status")
def single_agent_runtime_status() -> dict[str, Any]:
    """Read-only probe of the isolated .venv research runtime and active turn lock (0 LLM)."""
    return {"ok": True, "data": single_agent_bridge.get_runtime_status()}


@router.get("/catalogue")
def single_agent_catalogue(publication_id: int | None = None) -> dict[str, Any]:
    """Read-only published daily catalogue (qdc_market.sqlite when configured)."""
    try:
        data = single_agent_dataset.published_daily_catalogue(publication_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "data": data}


@router.get("/sessions")
def list_single_agent_sessions() -> dict[str, Any]:
    """List single-agent research sessions read-only (excluding shared cache dir)."""
    root = get_single_agent_root()
    if not root.is_dir():
        return {"ok": True, "data": {"root": str(root), "items": []}}
    items: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.name == "shared" or not _SESSION_RE.fullmatch(entry.name):
            continue
        items.append(_session_summary(entry))
    items.sort(key=lambda item: item["updated_at"], reverse=True)
    return {"ok": True, "data": {"root": str(root), "items": items}}


@router.get("/sessions/{session_id}")
def get_single_agent_session(session_id: str) -> dict[str, Any]:
    """Read-only detail of one single-agent session, plan, execution, and artifacts."""
    directory = _session_dir(session_id)
    summary = _session_summary(directory)
    plan_raw = _safe_json(directory / "plan.json")
    plan_view: dict[str, Any] | None = None
    plan_id = summary.get("plan_id")
    if plan_raw is not None:
        code_files: dict[str, str] = {}
        for name, val in (plan_raw.get("method") or {}).get("files", {}).items():
            try:
                code_files[name] = base64.b64decode(val["data"]).decode("utf-8", errors="replace")
            except Exception:
                code_files[name] = "<binary>"
        try:
            facts = plan_facts(plan_raw)
        except Exception:
            facts = {}
        plan_view = {
            "plan_id": plan_raw.get("plan_id"),
            "research_purpose": plan_raw.get("research_purpose"),
            "limitations": plan_raw.get("limitations"),
            "synthetic_trial": plan_raw.get("synthetic_trial"),
            "facts": facts,
            "code_files": code_files,
        }
    execution = _safe_json(directory / f"execution-{plan_id}.json") if plan_id else None
    review = _safe_json(directory / f"review-{plan_id}.json") if plan_id else None
    current = _safe_json(directory / "current.json")
    turn_status = single_agent_bridge.read_turn_status(directory)
    closure = single_agent_bridge.read_closure(directory)
    return {
        "ok": True,
        "data": {
            "summary": summary,
            "plan": plan_view,
            "execution": execution,
            "review": review,
            "answer": (current or {}).get("answer"),
            "delivered_execution": (current or {}).get("delivered_execution"),
            "turn_status": turn_status,
            "closure": closure,
        },
    }


@router.get("/sessions/{session_id}/artifacts/{filename:path}")
def download_single_agent_artifact(session_id: str, filename: str):
    """Read-only download of a verified single-agent execution artifact."""
    directory = _session_dir(session_id)
    try:
        plan = _read_verified_plan(directory)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="No valid plan for session") from exc
    record = _safe_json(directory / f"execution-{plan['plan_id']}.json")
    if record is None or record.get("state") != "succeeded":
        raise HTTPException(status_code=404, detail="No succeeded execution result file")
    expected_art = next(
        (item for item in record.get("artifacts", []) if item.get("path") == filename),
        None,
    )
    if expected_art is None:
        raise HTTPException(status_code=404, detail="Artifact not found in succeeded execution")
    output_root = (directory / "outputs" / plan["plan_id"]).resolve()
    target = (output_root / filename).resolve()
    if not target.is_relative_to(output_root) or target.is_symlink() or not target.is_file():
        raise HTTPException(status_code=404, detail="Invalid artifact path")
    if expected_art.get("sha256") and hashlib.sha256(target.read_bytes()).hexdigest() != expected_art["sha256"]:
        raise HTTPException(status_code=409, detail="Artifact integrity check failed")
    return FileResponse(target, filename=target.name, media_type="application/octet-stream")


class CreateSessionRequest(BaseModel):
    session_id: str | None = None
    question: str = Field(min_length=1)
    model: str | None = None
    confirm_paid_llm: bool = False
    context_meta: dict[str, Any] | None = None


class SendMessageRequest(BaseModel):
    text: str = Field(min_length=1)
    model: str | None = None
    confirm_paid_llm: bool = False


class CloseSessionRequest(BaseModel):
    confirmed: bool = False
    note: str | None = None


@router.post("/sessions", status_code=202)
def create_single_agent_session(body: CreateSessionRequest) -> dict[str, Any]:
    """Start a new single-agent research session via the controlled .venv bridge (requires confirm_paid_llm=true)."""
    if body.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before invoking external LLM",
        )
    try:
        session_id, turn_status = single_agent_bridge.start_turn(
            prompt_text=body.question,
            is_new_session=True,
            session_id=body.session_id,
            model=body.model,
            context_meta=body.context_meta,
        )
    except single_agent_bridge.VenvUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (single_agent_bridge.TurnBusyError, FileExistsError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "data": {"session_id": session_id, "turn_status": turn_status}}


@router.post("/sessions/{session_id}/messages", status_code=202)
def post_single_agent_message(session_id: str, body: SendMessageRequest) -> dict[str, Any]:
    """Send a follow-up message to an existing open single-agent session via the controlled .venv bridge."""
    if body.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit confirm_paid_llm=true is required before invoking external LLM",
        )
    _session_dir(session_id)
    try:
        resolved_id, turn_status = single_agent_bridge.start_turn(
            prompt_text=body.text,
            is_new_session=False,
            session_id=session_id,
            model=body.model,
        )
    except single_agent_bridge.VenvUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (single_agent_bridge.TurnBusyError, single_agent_bridge.SessionClosedError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "data": {"session_id": resolved_id, "turn_status": turn_status}}


@router.get("/sessions/{session_id}/turn-status")
def get_single_agent_turn_status(session_id: str) -> dict[str, Any]:
    """Read-only poll of the latest turn status for a single-agent session."""
    directory = _session_dir(session_id)
    return {"ok": True, "data": single_agent_bridge.read_turn_status(directory)}


@router.post("/sessions/{session_id}/close")
def close_single_agent_session(session_id: str, body: CloseSessionRequest) -> dict[str, Any]:
    """Explicit human closure of a single-agent session; blocks future messages while preserving artifacts."""
    if body.confirmed is not True:
        raise HTTPException(status_code=403, detail="Explicit confirmed=true is required to close session")
    directory = _session_dir(session_id)
    try:
        closure = single_agent_bridge.close_session(directory, note=body.note)
    except single_agent_bridge.TurnBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "data": closure}


class ExecutePlanRequest(BaseModel):
    plan_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved: bool
    start: bool


@router.post("/sessions/{session_id}/execute")
def execute_single_agent_plan(session_id: str, body: ExecutePlanRequest) -> dict[str, Any]:
    """Approval-gated formal Docker execution endpoint (requires approved=True & start=True)."""
    if body.approved is not True or body.start is not True:
        raise HTTPException(status_code=403, detail="Approve this plan and explicitly authorize start")
    directory = _session_dir(session_id)
    if single_agent_bridge.read_closure(directory) is not None:
        raise HTTPException(status_code=409, detail="Session is closed")
    if not (directory / "plan.json").is_file():
        raise HTTPException(status_code=404, detail="No submitted plan")
    try:
        from app.research_lab import single_agent_execution
    except ModuleNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Formal container execution requires the isolated .venv research runtime",
        ) from exc
    if not _execute_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Another execution is already running")
    try:
        record = single_agent_execution.execute(
            directory,
            body.plan_id,
            approved=body.approved,
            start=body.start,
        )
        return {"ok": True, "data": record}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        _execute_lock.release()
