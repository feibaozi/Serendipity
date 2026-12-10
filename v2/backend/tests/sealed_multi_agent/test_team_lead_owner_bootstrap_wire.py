"""The real initial wire must advertise owner actions before a role selects them."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import project_closure, team_dispatch as dispatch
from app.research_lab import team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE


def test_actual_initial_wire_declares_progress_assistance_and_typed_lead_decision(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技盘中联动：先核目录口径及覆盖边界，再提出有据派工。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='f'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    question,materials,version,path=rounds.context(root,project)
    actual_wires=[]
    declared_progress=dict(task_progress=dict(summary='已读原题和获准目录，先明确派工前的证据缺口。',
        evidence_refs=['dataset'],unresolved='实际覆盖仍未核，需决定先请哪个职责核查。',next_action='continue',
        approach='先区分目录口径与覆盖观测，再提出具体协助。',decision_use='据此形成有据首答与派工。',wait_for=None))

    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        assert build_messages.__self__.purpose=='precompute_team:owner_work'
        actual_wires.append(deepcopy(messages))
        body=json.loads(messages[1]['content'])
        assert body['question']==question and body['stage_origin']['stage']=='lead'
        assert body['materials']==dict(materials,_question=question) and body['minimum_delivery'] is None
        assert body['terminal_context'] is None and body['parent_step_binding'] is None
        return dict(content=json.dumps(declared_progress),finish_reason='stop',
                    usage=dict(prompt_tokens=10,completion_tokens=20))

    monkeypatch.setattr(transport.model_channel,'send_once',send)
    provider=transport.team_provider(root,project,confirm_external=True,review_version=version)
    assert provider is not None
    authorization=transport.lead_start_context(root,project,version,provider.chain)
    with closing(sqlite3.connect(path)) as db,db:
        state=dispatch.bootstrap(db,version,project=project,question=authorization['question'],materials=authorization['materials'],
            lead_request_binding=authorization['lead_request_binding'],authorization_binding=authorization['authorization_binding'])
        prepared=dispatch._history(db,version)[0]
        work_id=owner.ensure(db,version,project,dict(stage='lead',request_binding=authorization['lead_request_binding']),
                             dict(stage='lead',prepare_binding=prepared['binding']))
        packet=owner.prepare(db,version,work_id)
    assert state['phase']=='preparing' and state['first_reply'] is None and state['tasks']=={}
    expected_ticket=transport.owner_work_ticket(project,version,packet)
    assert provider.owner_work(packet,expected_ticket)==declared_progress
    assert len(actual_wires)==1
    schema=json.loads(actual_wires[0][0]['content'].rsplit('\nJSON Schema: ',1)[1])
    assert schema==packet['schema']
    with env.ws.connection(readonly=True) as ledger:
        rows=ledger.execute('SELECT r.request_key,r.result,r.input_document,g.document FROM model_receipts r JOIN model_grants g USING(grant_id)').fetchall()
    ticket,result,wire,grant=rows[0]
    result,wire,grant=map(json.loads,(result,wire,grant))
    assert len(rows)==1 and ticket==expected_ticket and result['status']=='returned' and result['understanding']==declared_progress
    assert wire==actual_wires[0] and grant['purpose']=='precompute_team:owner_work'
    assert provider.known_owner_work(packet,ticket)==declared_progress and len(actual_wires)==1
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        state=dispatch.status(db,version)
        assert state['phase']=='preparing' and state['first_reply'] is None and state['tasks']=={}
        assert not any(row['event']['op']=='primary_publication' for row in dispatch._history(db,version))
    assert not project_closure.status(root,project)['closed']
    assert transport.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0

    def resolve(value):
        while '$ref' in value:
            value=schema['$defs'][value['$ref'].split('/')[-1]]
        return value

    variants=[resolve(item) for item in schema.get('oneOf',schema.get('anyOf',[schema]))]
    declared={name for variant in variants for name in variant.get('properties',{})}
    required={'task_progress','ask_role','business_decision'}
    print('LEAD_OWNER_BOOTSTRAP_WIRE_EVIDENCE '+json.dumps(dict(project=project,version=version,
        ticket=ticket,receipt=result['status'],purpose=grant['purpose'],
        declared=sorted(declared),missing=sorted(required-declared),
        primary_dispatched=False,formal_compute=0,actual_provider_calls=1,
        fixed_reply_kind='task_progress',actual_external_calls=0,owner_work=work_id),ensure_ascii=False))
    assert required<=declared,'Initial real wire has not published legal progress/assistance/lead-decision actions'
    business,=[variant['properties']['business_decision'] for variant in variants if 'business_decision' in variant.get('properties',{})]
    assert {'initial_answer','minimum_delivery','assignments'}<=set(resolve(business)['properties'])
