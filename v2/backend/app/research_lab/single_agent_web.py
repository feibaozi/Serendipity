"""Local browser view of the single research conversation."""
from html import escape
import json
import re
from threading import Lock

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel, Field

from .single_agent import ROOT, run
from . import single_agent_execution
from .single_agent_lifecycle import LOADED_VERSION
from .single_agent_state import current_state
from .single_agent_context import CurrentWork
from .single_agent_facts import render_plan, render_result

app = FastAPI(title='Single Agent Research')
_runs = Lock()


@app.get('/runtime')
def runtime():
    return dict(implementation_version=LOADED_VERSION)


@app.get('/research/{session}/artifacts/{filename:path}')
def artifact(session: str, filename: str):
    if not re.fullmatch(r'[A-Za-z0-9-]+', session):
        raise HTTPException(400, 'Invalid session')
    directory = ROOT / session
    plan = single_agent_execution.read_plan(directory)
    record = json.loads((directory / ('execution-' + plan['plan_id'] + '.json')).read_text(encoding='utf-8'))
    if record['state'] != 'succeeded' or filename not in {item['path'] for item in record['artifacts']}:
        raise HTTPException(404, 'No current result file')
    root = directory / 'outputs' / plan['plan_id']
    path = root / filename
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise HTTPException(404, 'No current result file')
    return FileResponse(path, filename=path.name, media_type='application/octet-stream')


class Message(BaseModel):
    text: str = Field(min_length=1)


class Start(BaseModel):
    plan_id: str = Field(pattern=r'^[a-f0-9]{64}$')
    approved: bool
    start: bool


@app.post('/research/{session}/execute')
def execute(session: str, body: Start):
    if not re.fullmatch(r'[A-Za-z0-9-]+', session):
        raise HTTPException(400, 'Invalid session')
    if not (ROOT / session / 'plan.json').is_file():
        raise HTTPException(404, 'No submitted plan')
    if not _runs.acquire(blocking=False):
        raise HTTPException(409, 'A research turn is already running')
    try:
        record = single_agent_execution.execute(ROOT / session, body.plan_id,
            approved=body.approved, start=body.start)
        if not current_state(ROOT / session)['delivered']:
            work = CurrentWork(ROOT / session)
            work.receive('用户已批准当前具体计划并授权启动，暂不结项。')
            run(ROOT / session, event='execution_completed')
        return record
    except PermissionError as error:
        raise HTTPException(403, str(error)) from error
    except (RuntimeError, ValueError) as error:
        raise HTTPException(409, str(error)) from error
    finally:
        _runs.release()


@app.post('/research/{session}/messages')
def message(session: str, body: Message):
    if not re.fullmatch(r'[A-Za-z0-9-]+', session):
        raise HTTPException(400, 'Invalid session')
    directory = ROOT / session
    if not (directory / 'checkpoint.sqlite').is_file():
        raise HTTPException(404, 'Conversation not found')
    if not body.text.strip():
        raise HTTPException(422, 'Message is empty')
    if not _runs.acquire(blocking=False):
        raise HTTPException(409, 'A research turn is already running')
    try:
        return dict(answer=run(directory, body.text))
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error
    finally:
        _runs.release()


@app.get('/research/{session}', response_class=HTMLResponse)
def research(session: str):
    if not re.fullmatch(r'[A-Za-z0-9-]+', session):
        raise HTTPException(400, 'Invalid session')
    path = ROOT / session / 'current.json'
    if not path.is_file():
        raise HTTPException(404, 'Conversation result not available yet')
    current = json.loads(path.read_text(encoding='utf-8'))
    state = current_state(ROOT / session)
    plan = ROOT / session / 'plan.json'
    plan_html = render_plan(json.loads(plan.read_text(encoding='utf-8'))) if plan.is_file() else ''
    if plan.is_file():
        identity = json.loads(plan.read_text(encoding='utf-8')).get('plan_id', '')
        result_path = ROOT / session / ('execution-' + identity + '.json')
        if result_path.is_file():
            executed = json.loads(result_path.read_text(encoding='utf-8'))
            if executed.get('state') == 'succeeded':
                result_html = render_result(ROOT / session, executed)
                plan_html = result_html + '<details><summary>查看批准的计划</summary>' + plan_html + '</details>'
            else:
                plan_html += '<p>执行尚未成功，请核对当前执行状态。</p>'
        elif state['phase'] == 'plan_outdated':
            plan_html += '<p>方法已改变，此计划不能启动；请查看 Agent 的当前修订。</p>'
        elif re.fullmatch(r'[a-f0-9]{64}', identity):
            plan_html += ('<label><input type="checkbox" id="approve">我已审阅此版计划，同意并授权启动</label>'
                '<button id="execute">启动批准的计算</button>'
                '<script>document.getElementById("execute").onclick=async()=>{'
                'if(!document.getElementById("approve").checked)return;'
                'const b=document.getElementById("execute");b.disabled=true;try{'
                'const r=await fetch(location.pathname+"/execute",{method:"POST",'
                'headers:{"Content-Type":"application/json"},body:JSON.stringify({'
                'plan_id:"' + identity + '",approved:true,start:true})});'
                'const d=await r.json();if(!r.ok)throw Error(d.detail);location.reload();'
                '}catch(e){alert(e.message);b.disabled=false;}};</script>')
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<title>研究会话</title><style>body{max-width:900px;margin:40px auto;'
            'padding:20px;font:16px/1.7 sans-serif}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
            '<h1>研究会话</h1>' + plan_html + '<pre id="answer">' +
            escape(current['answer']) + '</pre><form id="chat"><label for="text">继续对话</label><br>'
            '<textarea id="text" required rows="4" style="width:100%"></textarea>'
            '<button id="send">发送</button><p id="status" role="status"></p></form>'
            '<script>document.getElementById("chat").onsubmit=async e=>{e.preventDefault();'
            'const b=document.getElementById("send"),s=document.getElementById("status");'
            'b.disabled=true;s.textContent="研究中，请等待";try{'
            'const r=await fetch(location.pathname+"/messages",{method:"POST",'
            'headers:{"Content-Type":"application/json"},'
            'body:JSON.stringify({text:document.getElementById("text").value})});'
            'const d=await r.json();if(!r.ok)throw Error(d.detail);location.reload();'
            '}catch(e){s.textContent=e.message;}finally{b.disabled=false;}};</script></html>')
