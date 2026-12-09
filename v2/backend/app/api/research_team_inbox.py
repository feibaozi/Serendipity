"""Authenticated local supplement intake and durable wake discovery. No transport."""
from contextlib import closing
from pathlib import Path
import getpass
import json
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, StrictBool, model_validator

from app.research_lab import data_catalogue, dialogue, specialist_rounds, team_dispatch_summary, team_disposition, team_user_clarification
from app.research_lab.planning import Contract, canonical, seal
from . import research_lab as api, research_team_actions as actions, research_team_followup as follow
from . import research_team_successor as successor

router = APIRouter(prefix='/research-lab', tags=['research-lab'],
                   dependencies=[Depends(api.require_local_operator), Depends(api.project_lifecycle_guard)])
Digest = Annotated[str, Field(pattern='^[a-f0-9]{64}$')]


class Answer(Contract):
    ref: Literal['user_answer']
    value: str = Field(min_length=1, max_length=12000)


class Dataset(Contract):
    ref: Literal['dataset']
    preview_hash: Digest


class TeamClarification(Contract):
    expected_version: Digest
    expected_summary: Digest
    branch: Digest
    answer: str = Field(min_length=1, max_length=2000)
    confirm_official_model: StrictBool

    @model_validator(mode='after')
    def confirmed_projection(self):
        if not self.confirm_official_model:
            raise ValueError('explicit permission to share this research intent with the official model is required')
        return self


class OwnerRequestAnswer(Contract):
    expected_version: Digest
    expected_summary: Digest
    answer: str = Field(min_length=1,max_length=2000)
    confirm_official_model: Literal[True]
    actor: Literal['user','case_delegate'] = 'user'


class TeamSyntheticSupplement(Contract):
    expected_version: Digest
    expected_summary: Digest
    expected_decision: Digest
    branch: Digest
    ref: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=12000)
    confirm_synthetic_projection: StrictBool
    confirm_official_model: StrictBool

    @model_validator(mode='after')
    def explicit_use_permission(self):
        if not self.confirm_synthetic_projection or not self.confirm_official_model:
            raise ValueError('confirm the synthetic projection and its official model use')
        return self


class PlanMaterialSupplement(TeamSyntheticSupplement):
    request_id: Digest


class Supplement(Contract):
    expected_version: Digest
    expected_summary: Digest
    expected_decision: Digest
    branch: Digest
    material: Annotated[Answer | Dataset, Field(discriminator='ref')]
    allow_local_review: StrictBool
    allow_local_lead: StrictBool = False
    local_successor_rounds: int = Field(default=0, strict=True, ge=0, le=1)
    allow_local_challenge: StrictBool = False

    @model_validator(mode='after')
    def local_consent(self):
        if not self.allow_local_review:
            raise ValueError('explicit local-only review consent required')
        if self.local_successor_rounds and not self.allow_local_lead:
            raise ValueError('a successor requires explicit local lead consent')
        if self.allow_local_challenge and not self.local_successor_rounds:
            raise ValueError('challenge requires one authorized local successor')
        return self


def _path(root):
    path = Path(root) / 'team-inbox.sqlite'
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('invalid inbox location')
    return path


def _registered(root, project):
    dataset = dialogue.read_dialogue(root, project)['dataset_id']
    cap = data_catalogue.read_capability(root, dataset)
    preview = cap['preview']
    if (not preview or cap['facts_state'] != 'current'
            or not cap['current_file_checked'] or not cap['source']['research_allowed']):
        raise ValueError('current registered project evidence required')
    return cap


def _dataset(root, project, preview_hash):
    cap = _registered(root, project)
    if cap['preview']['preview_hash'] != preview_hash:
        raise ValueError('registration changed')
    dataset = cap['dataset_id']
    return canonical(dict(dataset_id=dataset, preview_hash=preview_hash,
                          semantics=cap['semantics'], calendar_basis=cap['calendar_basis']))


def attach(db, root):
    db.execute('ATTACH DATABASE ? AS inbox', (str(_path(root)),))
    for schema in ('main', 'inbox'):
        if db.execute(f'PRAGMA {schema}.journal_mode').fetchone()[0] != 'delete':
            raise ValueError('rollback journals required for atomic inbox submission')


def submit(root, project, body):
    scope = body.model_dump(include={'expected_version', 'expected_summary', 'expected_decision'})
    with actions._current(root, project, scope['expected_version'], scope['expected_summary']) as (db, saved):
        material = body.material
        value = material.value if isinstance(material, Answer) else _dataset(root, project, material.preview_hash)
        result = team_disposition.branch_resume(db, project, scope['expected_version'], saved,
            expected_decision=scope['expected_decision'], branch=body.branch, ref=material.ref, value=value)
        if not result['resume']:
            return dict(state='unchanged', wake=None)
        task = next(w for w in follow._work(db, saved, project, scope['expected_version'], scope['expected_decision'])
                    if w['packet']['resume'] == result['resume'] and w['packet']['branch'] == body.branch)
        binding = dict(project=project, owner=getpass.getuser(), scope=scope, branch=body.branch,
                       ref=material.ref, resume=result['resume'], value_hash=seal(task['packet']['value']),
                       preview_hash=material.preview_hash if isinstance(material, Dataset) else None)
        # SQLite's multi-file rollback journal commits the resume and wake together.
        attach(db, root)
        db.execute('''CREATE TABLE IF NOT EXISTS inbox.wakes (
            wake TEXT PRIMARY KEY, project TEXT NOT NULL, owner TEXT NOT NULL, binding TEXT NOT NULL,
            state TEXT NOT NULL, receipt TEXT)''')
        # The first submission freezes consent. An old wake has no lead grant.
        with_lead = dict(binding, allow_local_lead=True)
        variants = [binding, with_lead, dict(with_lead, local_successor_rounds=1)]
        variants.append(dict(variants[-1], allow_local_challenge=True))
        binding = variants[int(body.allow_local_lead) + body.local_successor_rounds + int(body.allow_local_challenge)]
        wake = seal(binding)
        others = [seal(v) for v in variants if v != binding]
        if db.execute('SELECT 1 FROM inbox.wakes WHERE wake IN (?,?,?)', others).fetchone():
            raise ValueError('consent differs from the original supplement')
        db.execute("""INSERT INTO inbox.wakes VALUES (?,?,?,?,'pending',NULL)
                      ON CONFLICT(wake) DO NOTHING""",
                   (wake, project, binding['owner'], canonical(binding)))
        state = db.execute('SELECT state FROM inbox.wakes WHERE wake=?', (wake,)).fetchone()[0]
        return dict(state=state, wake=wake)


def _read(root, where, params):
    path = _path(root)
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='wakes'").fetchone():
            return []
        return db.execute('SELECT * FROM wakes WHERE '+where, params).fetchall()


def _journal(path):
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)
    db.execute('BEGIN')
    return db


def status(root, project, installed):
    from app.research_lab.team_followup_handoff import handoff_id
    _, _, version, path = actions.context(root, project)
    rows = _read(root, 'project=? AND owner=? ORDER BY rowid DESC', (project, getpass.getuser()))
    if not rows or not path.is_file():
        return []
    result = []
    with closing(_journal(path)) as db:
        saved = team_dispatch_summary.status(db, version)
        if saved['state'] != 'summarized':
            return []
        for row in rows:
            b = json.loads(row['binding'])
            if seal(b) != row['wake'] or b['owner'] != row['owner'] or b['project'] != project:
                raise ValueError('invalid wake binding')
            scope = b['scope']
            if scope['expected_version'] != version or scope['expected_summary'] != saved['receipt']:
                continue
            decision = scope['expected_decision']
            work = next((w for w in follow._work(db, saved, project, version, decision)
                         if w['packet']['resume'] == b['resume'] and w['packet']['branch'] == b['branch']), None)
            if not work or work['packet']['ref'] != b['ref'] or seal(work['packet']['value']) != b['value_hash']:
                raise ValueError('misbound wake')
            lead = work['lead'] if b.get('allow_local_lead') is True else None
            local_lead = dict(state='not_authorized', receipt=None, specialist_receipt=None)
            if b.get('allow_local_lead') is True:
                local_lead.update(state=lead['state'] if lead else 'waiting_branch',
                                  specialist_receipt=work['receipt'])
                if lead and lead['state'] == 'returned':
                    reply = lead['reply']
                    if reply['specialist_receipt'] != work['receipt']:
                        raise ValueError('misbound lead disposition')
                    # Free-text reasons may quote the supplement. Expose only
                    # the typed disposition and its source receipt here.
                    local_lead.update(receipt=lead['receipt'], outcome=reply['outcome'], next_step=reply['next_step'])
                    if reply['next_step'] == 'targeted_review':
                        s = lead['successor']
                        s.update(round_limit=b.get('local_successor_rounds', 0), wake_state=row['state'])
                        local_lead['successor'] = s
            state = work['state'] if work['state'] in ('returned', 'claimed', 'consumed_elsewhere') else row['state']
            messages = dict(pending='等待本地审阅。' if installed else '补料已保存；尚未安装离线审阅器，不会外发。',
                            returned='本地分支复审已返回；不是负责人结论。', blocked='本地核验未通过，已停止。',
                            claimed='本地复审已领取，结果待核对，不重复处理。', consumed_elsewhere='补料已由其他本地任务领取。')
            message = messages[state]
            if b.get('allow_local_challenge') is True and 'successor' in local_lead:
                s = local_lead['successor']
                message = ('缺少可独立核验的原断言或登记出处，已暂停。' if s.get('reason') == 'missing_independent_source'
                           else '本地挑战回执待核对，不重复派发。' if row['state'] == 'successor_claimed'
                           else '本地挑战核验未通过。' if row['state'] == 'blocked'
                           else '独立挑战已由负责人处置。' if s.get('decision_receipt')
                           else '等待本地审阅器，不会外发。' if not installed and row['state'] == 'successor_ready'
                           else message)
            elif lead and lead['state'] != 'returned':
                if row['state'] == 'blocked':
                    local_lead['state'] = 'blocked'
                    message = '负责人复核未通过核验；专员回执已保留，不自动重发。'
                elif lead['state'] == 'claimed':
                    message = '负责人已领取，结果待核对；专员回执已保留，不自动重发。'
            result.append(dict(wake=row['wake'], handoff_id=handoff_id(project,version,row['wake']),
                state=state, receipt=work['receipt'], version=version,
                summary=saved['receipt'], decision=decision, branch=b['branch'], ref=b['ref'],
                message=message, local_only=True, external_allowed=False, local_lead=local_lead,
                local_reviewer_available=installed))
    return result


def dataset_option(root, project, version, summary, decision, branch):
    _, _, current, path = actions.context(root, project)
    if current != version or not path.is_file():
        return None
    with closing(_journal(path)) as db:
        saved = team_dispatch_summary.status(db, current)
        if saved['state'] != 'summarized' or saved['receipt'] != summary:
            return None
        rows = specialist_rounds.history(db, ['team_disposition', project, version, summary])
        if not rows or rows[0]['binding'] != decision or 'dataset' not in rows[0]['event']['gates'].get(branch, {}):
            return None
        try:
            cap = _registered(root, project)
        except (ValueError, FileNotFoundError):
            return None
        return dict(ref='dataset', dataset_id=cap['dataset_id'], preview_hash=cap['preview']['preview_hash'])


def consume_wake(root, *, local_review, challenge_index=None):
    """One scheduler tick. No reviewer means no authorization and no claims."""
    if not callable(local_review):
        return False
    rows = _read(root, "owner=? AND state IN ('pending','successor_ready') ORDER BY rowid LIMIT 1", (getpass.getuser(),))
    if not rows:
        return False
    row = rows[0]
    binding = json.loads(row['binding'])
    receipt = None
    try:
        project, scope = row['project'], binding['scope']
        if (row['wake'] != seal(binding) or binding['project'] != project
                or binding['owner'] != getpass.getuser()):
            raise ValueError('invalid wake binding')
        if row['state'] == 'successor_ready':
            successor.consume(root, row['wake'], binding, local_review, challenge_index=challenge_index)
            return True
        work = next((w for w in follow.next_work(root, project, **scope)
                     if w['packet']['resume'] == binding['resume'] and w['packet']['branch'] == binding['branch']), None)
        if work is None:
            raise ValueError('missing bound follow-up')
        packet = work['packet']
        if (packet['ref'] != binding['ref'] or seal(packet['value']) != binding['value_hash']
                or packet['external_allowed'] is not False or packet['authorized_to_execute'] is not False):
            raise ValueError('follow-up material changed')
        if binding['preview_hash'] and _dataset(root, project, binding['preview_hash']) != packet['value']:
            raise ValueError('registered material changed')
        follow.authorize_local(root, project, **scope, ticket=work['ticket'])
        result = follow.advance(root, project, **scope, ticket=work['ticket'], local_review=local_review)
        state = result['state']
        receipt = result.get('receipt')
        if state == 'returned' and binding.get('allow_local_lead') is True:
            lead = result['lead']
            if not lead or lead['packet']['specialist_receipt'] != receipt:
                raise ValueError('missing bound lead handoff')
            follow.authorize_local(root, project, **scope, ticket=lead['ticket'])
            reviewed = follow.advance(root, project, **scope, ticket=lead['ticket'], local_review=local_review)
            state = reviewed['state']
            child_state = reviewed.get('successor', {}).get('state')
            if (state == 'returned' and (child_state == 'proposed' or
                    (child_state == 'held' and binding.get('allow_local_challenge') is True))
                    and binding.get('local_successor_rounds') == 1):
                state = 'successor_ready'
        if state not in ('returned', 'claimed', 'consumed_elsewhere', 'successor_ready'):
            raise ValueError('unexpected follow-up state')
    except (ValueError, PermissionError, FileNotFoundError, KeyError):
        state = 'blocked'
    with closing(sqlite3.connect(_path(root))) as db, db:
        db.execute("""UPDATE wakes SET state=?, receipt=COALESCE(?,receipt) WHERE wake=? AND
                   (state=? OR (state='claimed' AND ?='pending' AND ? IN ('returned','successor_ready')))""",
                   (state, receipt, row['wake'], row['state'], row['state'], state))
    return True


@router.post('/projects/{project}/team-review/inbox', dependencies=[Depends(api.json_only)], status_code=202)
def supplement(project: str, body: Supplement):
    return dict(api._read(submit, api.WORKSPACE_ROOT, project, body), local_only=True, external_allowed=False,
                allow_local_lead=body.allow_local_lead,
                allow_local_challenge=body.allow_local_challenge,
                local_successor_rounds=body.local_successor_rounds,
                message=('仅限本地分支与负责人复核；' if body.allow_local_lead else '仅限本地分支复审；')+'不授权云端发送或计算。')


@router.post('/projects/{project}/team-review/clarification', dependencies=[Depends(api.json_only)], status_code=202)
def team_clarification(project: str, body: TeamClarification):
    binding = api._read(team_user_clarification.accept_owner_answer, api.WORKSPACE_ROOT, project,
        body.expected_version, body.expected_summary, body.branch, body.answer)
    return dict(binding=binding, authorized_to_execute=False)


@router.post('/projects/{project}/team-review/user-requests/{request_id}/answer',
             dependencies=[Depends(api.json_only)],status_code=202)
def owner_request_answer(project:str,request_id:Digest,body:OwnerRequestAnswer):
    binding=api._read(lambda:team_user_clarification.accept_request_answer(api.WORKSPACE_ROOT,project,
        body.expected_version,body.expected_summary,request_id,body.answer,actor=body.actor))
    return dict(binding=binding,authorized_to_execute=False)


@router.post('/projects/{project}/team-review/supplement', dependencies=[Depends(api.json_only)], status_code=202)
def synthetic_supplement(project: str, body: TeamSyntheticSupplement):
    from app.research_lab import team_supplement
    return api._read(lambda: team_supplement.submit(api.WORKSPACE_ROOT, project, **body.model_dump()))


@router.post('/projects/{project}/team-review/plan-material-supplement', dependencies=[Depends(api.json_only)], status_code=202)
def plan_material_supplement(project: str, body: PlanMaterialSupplement):
    from app.research_lab import team_plan_material_supplement
    return api._read(lambda: team_plan_material_supplement.submit(api.WORKSPACE_ROOT, project, **body.model_dump()))


@router.get('/projects/{project}/team-review/inbox')
def inbox(project: str, request: Request, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return api._read(status, api.WORKSPACE_ROOT, project, callable(getattr(request.app.state, 'local_team_reviewer', None)))


@router.get('/projects/{project}/team-review/inbox/dataset-option')
def option(project: str, version: Digest, summary: Digest, decision: Digest, branch: Digest, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return api._read(dataset_option, api.WORKSPACE_ROOT, project, version, summary, decision, branch)


class ResearchInput(Contract):
    expected_version: Digest
    source_message_id: Digest
    text: str = Field(min_length=1,max_length=2000)
    confirm_official_model: Literal[True]
    source_kind: Literal['authenticated_owner_input','manual_developer_transcription']


@router.post('/projects/{project}/team-review/research-inputs',dependencies=[Depends(api.json_only)],status_code=201)
def research_input(project:str,body:ResearchInput):
    from app.research_lab import team_research_input
    return api._read(lambda:team_research_input.submit(api.WORKSPACE_ROOT,project,**body.model_dump()))
