"""Pure field projection checks; the transport independently proves work sources."""
from copy import deepcopy
import json

import pytest

from app.research_lab.role_opinion_projection import VERSION, SYNTHETIC_AUTHORITY, method_inputs, repair_messages
from app.research_lab.planning import canonical
from test_research_lab_dialogue_u2 import env


def sample():
    parent = dict(role='data', kind='primary', work_id='work', reply=dict(
        observed='Earlier complete catalogue observation stays local.', refs=['dataset'], limits=[dict(
            kind='timing', text='Historical availability remains unknown.', refs=['dataset'],
            recheck='A versioned availability declaration would change this limit.')]))
    assignment = dict(goal='Validate the assigned method.', pending_team_replies={'data-task': parent},
                      assignment='Original research instructions remain verbatim.')
    envelope = dict(assignment=canonical(assignment), target='task/method')
    inputs = dict(task=dict(materials={'dataset': 'Reviewed catalogue.'}, minimum_delivery=canonical(envelope)),
                  data=dict(observed=None, refs=[], limits=[]), pending_data={'data-task': parent},
                  methods=['original-method'])
    sources = {'data-task': dict(work_id='work', completion_binding='completed', source_versions={'dataset': 'v1'})}
    return inputs, sources


def test_projects_both_dependency_locations_and_preserves_local_packet():
    inputs, sources = sample()
    original = deepcopy(inputs)
    output = method_inputs(inputs)
    assert inputs == original
    assert output['projection_version'] == VERSION and 'pending_data' not in output
    opinion = output['dependency_opinions']['data-task']
    assert opinion['opinion']['limitations'] == original['pending_data']['data-task']['reply']['limits']
    assert opinion['source_task_id'] == 'data-task' and opinion['source_work_id'] == 'work'
    assert opinion['evidence_refs'] == ['dataset'] and opinion['material_content_hashes']
    assert opinion['full_submission_included'] is False
    assert 'Earlier complete catalogue observation stays local.' not in canonical(output)
    assert canonical(original['pending_data']['data-task']['reply']) not in canonical(output)
    envelope = json.loads(output['task']['minimum_delivery'])
    assignment = json.loads(envelope['assignment'])
    assert assignment['pending_team_replies'] == output['dependency_opinions']
    assert assignment['goal'] == 'Validate the assigned method.'
    assert assignment['assignment'] == 'Original research instructions remain verbatim.'
    assert output['methods'] == original['methods'] and output['data'] == original['data']
    opinion['opinion']['limitations'][0]['text'] = 'Caller mutation'
    assert inputs == original


@pytest.mark.parametrize('change', ['wrong_work', 'foreign_ref', 'changed_parent'])
def test_rejects_inexact_dependency_identity_or_material_scope(change):
    inputs, _ = sample()
    if change == 'wrong_work':
        for parent in inputs['pending_data'].values():
            parent['work_id'] = None
        envelope = json.loads(inputs['task']['minimum_delivery'])
        assignment = json.loads(envelope['assignment'])
        assignment['pending_team_replies'] = deepcopy(inputs['pending_data'])
        envelope['assignment'] = canonical(assignment)
        inputs['task']['minimum_delivery'] = canonical(envelope)
    elif change == 'foreign_ref':
        inputs['task']['materials'].clear()
    else:
        inputs['pending_data']['data-task']['work_id'] = 'changed'
    with pytest.raises(ValueError):
        method_inputs(inputs)


def test_additional_supported_role_keeps_its_necessary_opinion_and_identity():
    inputs, _ = sample()
    envelope = json.loads(inputs['task']['minimum_delivery'])
    assignment = json.loads(envelope['assignment'])
    assignment['pending_team_replies']['custodian-task'] = dict(role='custodian', kind='primary', work_id='asset-work',
        reply=dict(asset_ref='dataset', disposition='retain', reason='Archived whole reply reason.',
                   unresolved_checks=['Availability declaration is still missing.'], refs=['dataset']))
    envelope['assignment'] = canonical(assignment)
    inputs['task']['minimum_delivery'] = canonical(envelope)
    output = method_inputs(inputs)
    all_opinions = json.loads(json.loads(output['task']['minimum_delivery'])['assignment'])['pending_team_replies']
    assert all_opinions['custodian-task']['source_work_id'] == 'asset-work'
    assert all_opinions['custodian-task']['opinion'] == dict(disposition='retain', unresolved_checks=['Availability declaration is still missing.'])
    assert 'Archived whole reply reason.' not in canonical(output)


def test_data_assistance_uses_peer_opinion_without_the_primary_data_schema():
    inputs, _ = sample()
    envelope = json.loads(inputs['task']['minimum_delivery'])
    assignment = json.loads(envelope['assignment'])
    assignment['pending_team_replies']['peer-task'] = dict(role='data', kind='assistance', work_id='peer-work',
        reply=dict(status='unknown', finding='The requested availability is still unknown.', refs=['dataset']))
    envelope['assignment'] = canonical(assignment)
    inputs['task']['minimum_delivery'] = canonical(envelope)
    output = method_inputs(inputs)
    parents = json.loads(json.loads(output['task']['minimum_delivery'])['assignment'])['pending_team_replies']
    assert parents['peer-task']['opinion'] == dict(status='unknown', finding='The requested availability is still unknown.')
    assert parents['peer-task']['source_work_id'] == 'peer-work'


def test_normal_new_dispatch_and_tool_reply_wire_share_projection(env, monkeypatch):
    from app.api import research_team_tools as tools
    from app.research_lab import team_dispatch as dispatch, specialist_skills as skills
    import asyncio
    import getpass
    import httpx
    from app.main import create_app
    from app.api import research_role_transport as transport, research_team_worker as worker
    from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
    from test_research_lab_dialogue_u2 import ROUTE, grant, invoke, quote
    from test_team_dispatch import sample_reply

    captured = []
    prepare = skills.prepare_skill_messages
    def record(packet, selected=()):
        prepared = prepare(packet, selected)
        if packet['role'] == 'method' and 'pending_data' in packet['inputs']:
            captured.append((deepcopy(packet), deepcopy(prepared)))
        return prepared
    monkeypatch.setattr(dispatch, 'prepare_skill_messages', record)
    project=env.client.post('/projects',json={'original_text':env.p['original_text']}).json()['project_id']
    assert invoke(env,project,grant(env,project,quote(env,project))).status_code==200
    alignment=env.client.get(f'/projects/{project}/intent-alignment').json()
    assert env.client.post(f'/projects/{project}/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='Describe a candidate method and its limitations.',
        confirm_intent=True)).status_code==200
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[]
    def send(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        wire=messages['messages'] if native_request else messages
        body=json.loads(wire[1]['content'])
        if slot=='owner_work':
            assignments=[dict(task_ref=role,role=role,goal='Describe the '+role+' scope.',
                completion_criteria='State limitations.',refs=sorted(body['material_directory']),
                depends_on=['data','custodian'] if role=='method' else [],
                method_delivery='candidate' if role=='method' else None) for role in ('data','custodian','method')]
            raw=dict(business_decision=dict(initial_answer='Inspect metadata.',
                minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=assignments))
        elif slot in ('data','custodian'):
            raw=sample_reply(slot,'_question')
        elif slot=='method_harness':
            from datetime import datetime,timedelta,timezone
            raw=dict(task_progress=dict(summary='Reviewed colleague limitations.',unresolved='Coverage unknown.',
                evidence_refs=['_question'],next_action='wait',wait_for=dict(kind='due',
                    at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),purpose='Review again.')))
            msg=dict(role='assistant',content=json.dumps(raw),tool_calls=None)
            return dict(content=msg['content'],tool_calls=None,provider_message=msg,finish_reason='stop',usage=None)
        else:raise AssertionError(slot)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    async def run():
        app=create_app()
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                base_url='http://127.0.0.1') as client:
            base=f'/api/v2/research-lab/projects/{project}/team-review'
            version=(await client.get(base)).json()['review_version']
            queued=await client.post(base+'/jobs',json=dict(review_version=version,allow_role_projection=True))
            assert queued.status_code==202,queued.text
            for _ in range(500):
                if captured:break
                await asyncio.sleep(.05)
            else:pytest.fail(str((calls,worker.jobs(env.ws.root,project))))
    asyncio.run(run())
    assert captured
    packet, request = captured[-1]
    first = tools.messages('method', request)
    first_inputs = json.loads(first[1]['content'])
    assert first_inputs['projection_version'] == VERSION
    assert SYNTHETIC_AUTHORITY in first[0]['content']
    parents = json.loads(json.loads(first_inputs['task']['minimum_delivery'])['assignment'])['pending_team_replies']
    assert {item['role'] for item in parents.values()} == {'data', 'custodian'}
    assert all(item['full_submission_included'] is False for item in parents.values())
    # A fixed diagnostic receipt checks continuation message construction only.
    history = [dict(ref='tool:fixed', request=dict(intent=dict(op='prototype_capabilities')),
                    result=dict(status='missing'))]
    continued = tools.messages('method', request, history, reply_packet=packet)
    assert json.loads(continued[1]['content']) == first_inputs
    assert SYNTHETIC_AUTHORITY in continued[0]['content']
    assert prepare(packet, request['manifest']['skills']) == request


def test_v1_repair_uses_the_same_opinion_projection_without_changing_local_parser():
    from app.api.research_role_transport import _Provider
    inputs, _ = sample()
    claim = dict(stage='primary', instruction='Original restricted instructions.', schema=dict(type='object'),
                 binding='frozen-claim', evidence=dict(role='method', kind='primary', outbound_protocol=VERSION,
                 instruction='Original base instruction.', reply_packet=dict(role='method', binding='local-parser',
                 instruction='Original parser instructions.', inputs=inputs)))
    original = deepcopy(claim)
    wire = _Provider._messages(claim)
    assert wire == repair_messages(claim)
    assert claim == original
    body = json.loads(wire[1]['content'])
    assert body['projection_version'] == VERSION
    assert body['evidence']['reply_packet']['inputs'] == method_inputs(inputs)
    assert 'Earlier complete catalogue observation stays local.' not in canonical(wire)
    assert SYNTHETIC_AUTHORITY in wire[0]['content']
    assert SYNTHETIC_AUTHORITY in body['evidence']['reply_packet']['instruction']
    # The old frozen repair protocol retains its exact original message shape.
    old = deepcopy(claim)
    del old['evidence']['outbound_protocol']
    old_wire = _Provider._messages(old)
    assert SYNTHETIC_AUTHORITY not in old_wire[0]['content']
    assert json.loads(old_wire[1]['content'])['evidence']['reply_packet']['inputs'] == inputs


def test_repair_renderer_rejects_an_unbound_or_wrong_role_protocol():
    for evidence in ({}, dict(outbound_protocol=VERSION, role='data', kind='primary')):
        with pytest.raises(ValueError, match='explicit'):
            repair_messages(dict(stage='primary', evidence=evidence))


def test_new_repair_carries_confirmed_context_without_expanding_its_original_schema():
    from app.research_lab.team_research_context import INSTRUCTION
    inputs, _ = sample()
    context = dict(protocol='confirmed_research_context_v1', clarifications=[dict(value='confirmed cross section')],
                   delivery_intents=[dict(minimum_delivery='reviewable formal plan',stage_minimum_delivery='design checklist')])
    claim = dict(stage='primary', instruction='Original', schema=dict(type='object'),
                 evidence=dict(role='method',kind='primary',outbound_protocol=VERSION,
                               confirmed_research_context=context,instruction='Original',
                               reply_packet=dict(instruction='Original',inputs=inputs)))
    original=deepcopy(claim)
    wire=repair_messages(claim);body=json.loads(wire[1]['content'])
    assert body['evidence']['confirmed_research_context']==context
    assert INSTRUCTION in wire[0]['content']
    assert claim==original
    assert wire[0]['content'].endswith('JSON Schema: '+canonical(claim['schema']))
    assert body['evidence']['reply_packet']['inputs']['task']['materials']==inputs['task']['materials']
    assert 'Earlier complete catalogue observation stays local.' not in canonical(wire)
