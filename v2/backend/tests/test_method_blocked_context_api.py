"""Fixed actual tool evidence plus base context reaches the resident lead."""
import asyncio
from copy import deepcopy
import getpass
import json
from time import monotonic

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_blocked_method_context_and_real_capability_receipt_reach_lead(env, monkeypatch):
    root = env.ws.root
    project = env.f.create('比较方法的执行能力和限制。', env.d['dataset_id'])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, 'configured_route', lambda: deepcopy(ROUTE))
    calls, blocked_replies, owner_evidence = [], [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            raw = dict(business_decision=dict(initial_answer='先确定方法能力边界。', minimum_delivery='经尝试的方法建议或有依据的受阻说明。',
                assignments=[dict(task_ref='method', role='method', goal='核对并验证所选方法。',
                    completion_criteria='提交实际尝试及限制。', refs=sorted(body['materials']),
                    depends_on=[], method_delivery='validated_method')]))
        elif slot == 'method':
            raw = dict(tool_request=dict(op='prototype_capabilities'))
        elif slot == 'tool_method':
            receipt = json.loads(messages[-1]['content'])
            assert receipt['local_tool_receipt']['operators']
            raw = sample_reply('method', 'dataset')
            raw.update(disposition='partial', research_design=None, validation=None,
                reason='已核实际能力目录，暂不能推荐可执行方法，尚未运行样例。',
                method_blocked=dict(approaches=['核对原任务实际返回的受控算子目录。'],
                    evidence_refs=[receipt['source_ref'], 'dataset', '_question'],
                    unresolved='该设计仍缺所需能力。', decision_needed='负责人核对补能力或收窄范围。'))
            blocked_replies.append(deepcopy(raw))
        else:
            assert slot == 'owner_work' and body['stage_origin']['stage'] == 'summary'
            evidence = body['current_business_request']['evidence']
            assert evidence['items'][0]['reply']['method_blocked'] == blocked_replies[0]['method_blocked']
            owner_evidence.append(deepcopy(evidence))
            raw = dict(business_decision=answer(evidence, 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=None)

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
                version = (await client.get(base)).json()['review_version']
                response = await client.post(base + '/jobs', json=dict(review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
            deadline = monotonic() + 90
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state == 'completed':
                    break
                assert job.state not in ('blocked', 'needs_reconciliation'), job.model_dump()
                await asyncio.sleep(.05)
            else:
                raise AssertionError((job.model_dump(), calls))
            assert calls == ['owner_work', 'method', 'tool_method', 'owner_work']
            assert owner_evidence and owner_evidence[0]['items'][0]['state'] == 'returned'
            with env.ws.connection(readonly=True) as db:
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
            (root / 'blocked-method-context-resident-proof.json').write_text(json.dumps(dict(
                kind='fixed_blocked_method_with_real_capability_tool_and_base_context', calls=calls,
                original_reply=blocked_replies[0], owner_evidence=owner_evidence, final=job.model_dump(),
                actual_official_model_calls=0, synthetic_runs=0, formal_approvals=0, formal_starts=0,
                research_choices='fixed_engineering_only'), ensure_ascii=False, indent=2), encoding='utf-8')

    asyncio.run(run())
