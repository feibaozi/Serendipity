"""Actual paid lead prefix; unsent and unknown dispatched packets are distinct."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport,research_team_round as rounds,research_team_tools as tools
from app.research_lab import team_dispatch as dispatch
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,decision
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def ledger(s):
    with closing(sqlite3.connect((s['root']/'metadata.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        return {name:[dict(row) for row in db.execute('SELECT * FROM '+name+' ORDER BY rowid')]
                for name in ('model_grants','model_receipts','chain_model_links')}


@pytest.fixture
def dispatched_role(initial_owner,monkeypatch):
    s=initial_owner
    publication=accept(s,s['packet'],decision(s['packet']))
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        packet=dispatch.dispatch(db,s['version'],task['task_id'])
        prefix=deepcopy(dispatch._history(db,s['version']))
    s.update(role_packet=packet,role_task_id=task['task_id'],publication=publication,
        dispatch_prefix=prefix,resume_calls=[],resume_wires=[],role_unknown=False)
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        s['resume_calls'].append(slot);s['resume_wires'].append(deepcopy(messages))
        if slot=='data':
            if s['role_unknown']:
                # Explicit engineering transport-fault fixture, not natural
                # research difficulty or a business rejection.
                raise OSError('Fixed dispatched-role unknown engineering fixture')
            raw=sample_reply('data','dataset')
        else:
            assert slot=='owner_work' and body['stage_origin']['stage']=='summary'
            raw=dict(business_decision=answer(body['current_business_request']['evidence'],'wait_material'))
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    return s


def test_dispatched_without_any_model_attempt_resumes_first_send_on_the_exact_original_packet(dispatched_role):
    s=dispatched_role
    packet=deepcopy(s['role_packet'])
    ticket=transport.task_ticket(s['project'],s['version'],packet)
    wire=tools.messages('data',packet)
    before=ledger(s)
    assert not [row for row in before['model_grants'] if json.loads(row['document'])['packet_hash']==seal(wire)]
    assert not [row for row in before['model_receipts'] if row['request_key']==ticket]
    assert not [row for row in before['chain_model_links'] if row['request_key']==ticket]
    view=rounds.begin(s['root'],s['project'],s['version'],s['provider'],resume_existing=True)
    after=ledger(s)
    with closing(sqlite3.connect(s['path'])) as db:
        state=dispatch.status(db,s['version']);rows=dispatch._history(db,s['version'])
    report=dict(project=s['project'],version=s['version'],chain=s['chain'],task_id=s['role_task_id'],
        ticket=ticket,packet=packet,wire=wire,publication=s['publication'],dispatch_prefix=s['dispatch_prefix'],
        before=before,after=after,state=state,view=view,rows=rows,calls=s['resume_calls'],
        classification='A real dispatched task with no prior grant/receipt/link requires its first send under current valid authorization',
        real_model_calls=0,formal_compute=0)
    (s['root'].parent/'dispatched-unsent-resume-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('DISPATCHED_UNSENT '+json.dumps(dict(project=s['project'],version=s['version'],ticket=ticket,
        state=state['tasks'][s['role_task_id']]['state'],calls=s['resume_calls'],receipts=len(after['model_receipts']))))
    assert s['resume_calls']==['data','owner_work'],'Normal resume skipped an actually dispatched packet with no model attempt'
    assert s['resume_wires'][0]==wire
    actual,=[row for row in after['model_receipts'] if row['request_key']==ticket]
    assert json.loads(actual['result'])['status']=='returned'
    dispatches=[row for row in rows if row['event']['op']=='dispatch' and row['event']['task_id']==s['role_task_id']]
    assert dispatches==[s['dispatch_prefix'][-1]] and dispatches[0]['event']['request']==packet
    assert state['tasks'][s['role_task_id']]['state']=='returned' and view['summary']['next_step']=='wait_material'
    transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],view['summary_receipt'])


def test_actual_unknown_dispatched_role_is_not_reclassified_as_unattempted_on_resume(dispatched_role):
    s=dispatched_role;s['role_unknown']=True
    packet=deepcopy(s['role_packet']);ticket=transport.task_ticket(s['project'],s['version'],packet)
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].role('data',packet)
    before=ledger(s)
    original,=[row for row in before['model_receipts'] if row['request_key']==ticket]
    assert json.loads(original['result'])['status']=='unknown' and json.loads(original['result'])['error_type']=='OSError'
    assert len([row for row in before['chain_model_links'] if row['request_key']==ticket])==1
    before_calls=list(s['resume_calls'])
    view=rounds.begin(s['root'],s['project'],s['version'],s['provider'],resume_existing=True)
    after=ledger(s)
    with closing(sqlite3.connect(s['path'])) as db:
        state=dispatch.status(db,s['version']);rows=dispatch._history(db,s['version'])
    report=dict(project=s['project'],version=s['version'],chain=s['chain'],ticket=ticket,packet=packet,
        original_unknown=original,before=before,after=after,state=state,view=view,rows=rows,
        calls_before=before_calls,calls_after=s['resume_calls'],real_model_calls=0,formal_compute=0,
        classification='Explicit fixed supplier OSError created an actual durable unknown; not natural autonomous behavior')
    (s['root'].parent/'dispatched-unknown-resume-observation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('DISPATCHED_UNKNOWN '+json.dumps(dict(project=s['project'],version=s['version'],ticket=ticket,
        calls=s['resume_calls'],receipts=len(after['model_receipts']))))
    assert after==before and s['resume_calls']==before_calls==['data']
    assert state['tasks'][s['role_task_id']]['state']=='dispatched'
    assert rows==s['dispatch_prefix'] and view['summary'] is None
