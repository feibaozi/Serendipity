from datetime import datetime, timezone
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
from app.llm.workflow_routes import workflow_routes
from app.knowledge.navigation_patch import preview, accept, reject
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.knowledge.change_set_repository import get_knowledge_change_set

router = APIRouter(prefix='/text-research',tags=['text-research'])


class Question(StrictModel):
    news_id: str = Field(pattern=r'^[0-9a-f]{64}$')
    object_id: str = Field(min_length=1,max_length=160)
    question: str = Field(min_length=1,max_length=2000)
    as_of: datetime
    parent_id: str | None = Field(default=None,pattern=r'^navresearch_[0-9a-f]{64}$')
    route: Literal['qwen','deepseek'] | None = None

    @field_validator('as_of', mode='before')
    @classmethod
    def iso_timestamp(cls,value):
        if isinstance(value,str):
            value=datetime.fromisoformat(value.replace('Z','+00:00'))
        if not isinstance(value,datetime) or value.tzinfo is None:
            raise ValueError('timezone_aware_ISO_timestamp_required')
        return value


class Selection(StrictModel):
    research_id: str = Field(pattern=r'^navresearch_[0-9a-f]{64}$')
    vault_path: str = Field(min_length=1,max_length=2000)


class Decision(Selection):
    change_set_id: str = Field(pattern=r'^kb_navigation_[0-9a-f]{24}$')
    confirm: bool


def public(row):
    execution = next((a for a in reversed(json.loads(row['attempts_json'])) if a.get('model')), {})
    return {k:row[k] for k in ('research_id','news_id','object_id','status','answer','decided_at')} | {
        'question':row['input']['question'],'parent_id':row['input']['parent_id'],
        'profile_version':row['input']['context']['profile_version'],
        'route':row['input'].get('route'), 'model':execution.get('model')}


class WorkflowRouteChange(StrictModel):
    research: Literal['qwen','deepseek'] | None = None
    screening: Literal['jev','deepseek'] | None = None


@router.get('/routes')
def research_routes():
    conn = get_conn()
    try:
        return route_options(conn) | {'screening':screening_default(conn)}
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
                if not any(item['id']==route and item['configured'] for item in tasks[task]['options']):
                    raise HTTPException(409,f'{task}_route_not_configured')
                if tasks[task]['current'] != route:
                    (write_research_default if task == 'research' else write_screening_default)(conn,route)
        return workflow_routes(conn)
    finally:
        conn.close()


@router.post('/ask')
def ask_question(payload: Question):
    conn = get_conn()
    try:
        return public(ask(conn,**payload.model_dump()))
    except (ValueError,LookupError) as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from exc
    finally: conn.close()


@router.get('/answers')
def answers(news_id: str, object_id: str, as_of: datetime):
    conn = get_conn()
    try:
        return {'items':[public(row) for row in list_research(conn,news_id=news_id,object_id=object_id,as_of=as_of)]}
    except ValueError as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from exc
    finally: conn.close()


@router.post('/knowledge/preview')
def knowledge_preview(payload: Selection):
    try: return preview(**payload.model_dump())
    except (ValueError,OSError) as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@router.post('/knowledge/accept')
def knowledge_accept(payload: Decision):
    try:
        return accept(research_id=payload.research_id,vault_path=payload.vault_path,
            change_set_id=payload.change_set_id,confirm_write=payload.confirm)
    except (ValueError,OSError) as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@router.post('/knowledge/rollback')
def knowledge_rollback(payload: Decision):
    try:
        existing = get_knowledge_change_set(payload.change_set_id)
        if existing is None or existing['relation_id'] != payload.research_id or existing['source_kind'] != 'navigation_research':
            raise ValueError('knowledge_change_scope_mismatch')
        return rollback_knowledge_change_set(change_set_id=payload.change_set_id,vault_path=payload.vault_path,confirm_rollback=payload.confirm)
    except (ValueError,OSError) as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc


@router.post('/knowledge/reject')
def knowledge_reject(payload: Decision):
    try: return reject(**payload.model_dump())
    except (ValueError,OSError) as exc: raise HTTPException(status_code=409,detail=str(exc)) from exc
