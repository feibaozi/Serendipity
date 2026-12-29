from datetime import datetime
import json
from typing import Literal
from app.api.local_operator import require_local_operator
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, field_validator
from app.object_graph.models import StrictModel
from app.db.connection import get_conn
from app.news_policy.research import ask, list_research
from app.news_policy.research_routes import route_options, write_research_default
from app.news_policy.screening_route import screening_default, write_screening_default
from app.news_policy.screening_store import _transaction
from app.llm.profile_store import (
    activate_profile,
    create_profile,
    delete_profile,
    list_profiles_payload,
    set_task_route,
    test_profile_connection,
    update_profile,
)
from app.llm.slot_health import get_llm_slot_health
from app.llm.workflow_routes import workflow_routes

router = APIRouter(prefix='/text-research', tags=['text-research'])


class Question(StrictModel):
    news_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    object_id: str = Field(min_length=1, max_length=160)
    question: str = Field(min_length=1, max_length=32000)
    as_of: datetime
    parent_id: str | None = Field(default=None, pattern=r'^navresearch_[0-9a-f]{64}$')
    route: Literal['qwen', 'deepseek'] | None = None
    confirm_paid_llm: bool = False

    @field_validator('as_of', mode='before')
    @classmethod
    def iso_timestamp(cls, value):
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise ValueError('timezone_aware_ISO_timestamp_required')
        return value


def public(row):
    execution = next((a for a in reversed(json.loads(row['attempts_json'])) if a.get('model')), {})
    return {k: row[k] for k in ('research_id', 'news_id', 'object_id', 'status', 'answer', 'decided_at')} | {
        'question': row['input']['question'], 'parent_id': row['input']['parent_id'],
        'profile_version': row['input']['context']['profile_version'],
        'route': row['input'].get('route'), 'model': execution.get('model')}


class WorkflowRouteChange(StrictModel):
    research: Literal['qwen', 'deepseek'] | None = None
    screening: Literal['jev', 'deepseek'] | None = None


class LlmProfileCreateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    provider: Literal['deepseek', 'qwen', 'volcengine_ark', 'zhipu', 'custom'] = 'deepseek'
    base_url: str = Field(min_length=8, max_length=300)
    model_name: str = Field(min_length=1, max_length=120)
    api_key: str = Field(min_length=1, max_length=512)
    thinking_enabled: bool = False
    max_tokens: int = Field(default=16384, ge=1)
    context_window: int | None = Field(default=None, ge=4096, le=2000000)
    activate: bool = True
    notes: str = Field(default='', max_length=240)


class LlmProfileUpdateRequest(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    provider: Literal['deepseek', 'qwen', 'volcengine_ark', 'zhipu', 'custom'] | None = None
    base_url: str | None = Field(default=None, min_length=8, max_length=300)
    model_name: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    thinking_enabled: bool | None = None
    max_tokens: int | None = Field(default=None, ge=1)
    context_window: int | None = Field(default=None, ge=4096, le=2000000)
    notes: str | None = Field(default=None, max_length=240)


class LlmProfileTestRequest(StrictModel):
    confirm_paid_llm: bool = False


class LlmTaskRouteUpdateRequest(StrictModel):
    profile_id: str | None = Field(default=None, max_length=64)
    backup_profile_id: str | None = Field(default=None, max_length=64)
    fallback_enabled: bool = False
    max_tokens_override: int | None = Field(default=None, ge=1)
    thinking_override: bool | None = None


@router.get('/routes')
def research_routes():
    conn = get_conn()
    try:
        return route_options(conn) | {'screening': screening_default(conn)}
    finally:
        conn.close()


@router.get('/slot-health')
def read_slot_health():
    """Read-only sanitized LLM key-slot health telemetry (never exposes secrets)."""
    conn = get_conn()
    try:
        return get_llm_slot_health(conn)
    finally:
        conn.close()


@router.get('/workflow-routes')
def read_workflow_routes():
    conn = get_conn()
    try:
        return workflow_routes(conn)
    finally:
        conn.close()


@router.put('/workflow-routes')
def change_workflow_routes(payload: WorkflowRouteChange, request: Request):
    require_local_operator(request)
    conn = get_conn()
    try:
        with _transaction(conn):
            tasks = workflow_routes(conn)['tasks']
            for task, route in payload.model_dump(exclude_none=True).items():
                if not any(item['id'] == route and item['configured'] for item in tasks[task]['options']):
                    raise HTTPException(409, f'{task}_route_not_configured')
                if tasks[task]['current'] != route:
                    (write_research_default if task == 'research' else write_screening_default)(conn, route)
        return workflow_routes(conn)
    finally:
        conn.close()


@router.post('/ask')
def ask_question(payload: Question):
    if payload.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail='Explicit confirm_paid_llm=true is required before triggering paid LLM text research',
        )
    conn = get_conn()
    try:
        return public(ask(conn, **payload.model_dump(exclude={'confirm_paid_llm'})))
    except (ValueError, LookupError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get('/answers')
def answers(news_id: str, object_id: str, as_of: datetime):
    conn = get_conn()
    try:
        return {'items': [public(row) for row in list_research(conn, news_id=news_id, object_id=object_id, as_of=as_of)]}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get('/llm-profiles')
def read_llm_profiles():
    """Return sanitized UI LLM provider profiles and task route bindings (never exposes keys)."""
    return list_profiles_payload()


@router.post('/llm-profiles')
def create_llm_profile_endpoint(payload: LlmProfileCreateRequest, request: Request):
    require_local_operator(request)
    try:
        created = create_profile(**payload.model_dump())
        return {'ok': True, 'profile': created, 'store': list_profiles_payload()}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put('/llm-profiles/{profile_id}')
def update_llm_profile_endpoint(profile_id: str, payload: LlmProfileUpdateRequest, request: Request):
    require_local_operator(request)
    try:
        updated = update_profile(profile_id, **payload.model_dump())
        return {'ok': True, 'profile': updated, 'store': list_profiles_payload()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete('/llm-profiles/{profile_id}')
def delete_llm_profile_endpoint(profile_id: str, request: Request):
    require_local_operator(request)
    try:
        result = delete_profile(profile_id)
        return {'ok': True, **result, 'store': list_profiles_payload()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post('/llm-profiles/{profile_id}/activate')
def activate_llm_profile_endpoint(profile_id: str, request: Request):
    require_local_operator(request)
    try:
        activated = activate_profile(profile_id)
        return {'ok': True, 'profile': activated, 'store': list_profiles_payload()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post('/llm-profiles/{profile_id}/test')
def probe_llm_profile_endpoint(profile_id: str, payload: LlmProfileTestRequest, request: Request):
    require_local_operator(request)
    if payload.confirm_paid_llm is not True:
        raise HTTPException(
            status_code=403,
            detail='Explicit confirm_paid_llm=true is required before running a live LLM connectivity probe',
        )
    try:
        return test_profile_connection(profile_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put('/llm-task-routing/{task_id}')
def update_llm_task_routing_endpoint(task_id: str, payload: LlmTaskRouteUpdateRequest, request: Request):
    require_local_operator(request)
    try:
        updated = set_task_route(task_id, **payload.model_dump())
        return {'ok': True, 'route': updated, 'store': list_profiles_payload()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
