"""Normal result explanation chat; no computation or research scheduling entry point."""
from fastapi import APIRouter,Depends,HTTPException
from pydantic import Field
from . import research_lab as api
from .local_operator import require_local_operator
from app.research_lab import result_dialogue
from app.research_lab.planning import Contract

router=APIRouter(prefix='/research-lab',tags=['research-lab'],dependencies=[Depends(require_local_operator)])
class Question(Contract):
    request_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    question:str=Field(min_length=1,max_length=4000)

@router.get('/projects/{project}/runs/{approval}/dialogue')
def read(project:str,approval:str):
    return api._read(lambda:result_dialogue.read(api.WORKSPACE_ROOT,project,approval,route_factory=api.configured_route))

@router.post('/projects/{project}/runs/{approval}/dialogue',dependencies=[Depends(api.json_only)])
def ask(project:str,approval:str,body:Question):
    def operation():
        try:return result_dialogue.ask(api.WORKSPACE_ROOT,project,approval,body.request_id,body.question,route_factory=api.configured_route)
        except result_dialogue.DialogueError as error:
            raise HTTPException(409,dict(code=error.code,reason=error.reason))
    return api._read(operation)
