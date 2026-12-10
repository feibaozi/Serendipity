"""A role selects frozen authorized material through the existing paid tool loop."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.api import research_team_tools as tools
from app.main import create_app
from app.research_lab import team_consultation, team_dispatch, specialist_pilot
from app.research_lab import team_work_assignment
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_native_contract_exposes_material_lookup_without_filesystem_access():
    schema = specialist_pilot.sdk_method_tool_contract()['schema']
    choice, = [item for item in schema['oneOf'] if item['properties']['op'].get('const') == 'material_lookup']
    assert set(choice['properties']) == {'op', 'ref'}
    assert choice['additionalProperties'] is False


@pytest.mark.parametrize('changed', [False, True])
def test_lookup_uses_original_dispatch_authority_and_rejects_unrevised_material_change(monkeypatch, changed):
    sent = dict(op='dispatch', task_id='task', request=dict(binding='request'))
    rows = [dict(event=sent), dict(event=dict(op='later_task_change'))]
    frozen = dict(materials={'dataset': 'approved-safe-metadata'}, source_versions={'dataset': 'version-1'}, input_origins=[])
    original = dict(task_material_protocol=team_work_assignment.TASK_MATERIAL_PROTOCOL, owner_assignment='owner-application')
    monkeypatch.setattr(team_dispatch, '_history', lambda *_: rows)
    monkeypatch.setattr(team_dispatch, '_state', lambda prefix: dict(notebook='notebook',
        tasks={'task': original if len(prefix) == 1 else dict(original, owner_assignment='unrelated-later-owner')}))
    def require_task(db, version, task_id, binding):
        assert (version, task_id, binding) == ('review', 'task', 'owner-application')
        return dict(row=dict(binding=binding), scope=deepcopy(frozen))
    monkeypatch.setattr(team_work_assignment, 'require_task', require_task)
    monkeypatch.setattr(team_work_assignment, 'selected_scope', lambda *a, **kw: dict(scope=dict(
        materials={'_question': 'Original question'}, source_versions={'_question': 'q1'}, input_origins=[])))
    monkeypatch.setattr(team_dispatch.ws, 'view', lambda *_: dict(sources={'dataset': 'changed' if changed else 'approved-safe-metadata'},
        source_versions={'dataset': 'version-2' if changed else 'version-1'}))
    result = tools._material_lookup_result(None, 'review', 'task', 'request', 'dataset')
    assert result['status'] == ('rejected' if changed else 'available')
    if changed:
        assert result['code'] == 'material_version_changed' and 'value' not in result
    historical = tools._material_lookup_result(None, 'review', 'task', 'request', 'dataset', current=False)
    assert historical['value'] == 'approved-safe-metadata' and historical['original_source_version'] == 'version-1'


@pytest.mark.parametrize('original,kind', [('_question', 'intent'), ('prototype:' + '1' * 64, 'synthetic_prototype')])
def test_material_reference_preserves_original_evidence_kind(monkeypatch, original, kind):
    lookup = 'tool:' + '2' * 64
    def source(db, version, ref):
        if ref == lookup:
            return dict(evidence_kind='material_reference', value=json.dumps(dict(
                operation='material_lookup', status='available', original_ref=original)))
        assert ref == original
        return dict(evidence_kind=kind, value='{}')
    monkeypatch.setattr(tools, 'validate_source', source)
    monkeypatch.setattr(team_dispatch, 'status', lambda *_: dict(notebook='notebook'))
    monkeypatch.setattr(team_dispatch.ws, 'view', lambda *_: dict(sources={'_question': 'Original question'}))
    assert team_consultation.evidence_roots(None, 'review', lookup) == {original: kind}
    with pytest.raises(ValueError, match='cyclic'):
        team_consultation.evidence_roots(None, 'review', lookup, {lookup})


def test_role_lookup_is_journaled_then_consumed_in_next_paid_wire_and_owner_review(e, monkeypatch):
    root = e.ws.root
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    for module in (api, worker):
        monkeypatch.setattr(module, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    project = e.f.create('银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？', commit(e)['dataset_id'])
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    calls, fetched, original = [], {}, {}

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        calls.append((slot, stage))
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='Check metadata boundaries only.',
                minimum_delivery='Document catalogue limits without observations.',
                assignments=[dict(task_ref='catalogue', role='data', goal='Check supplied metadata.',
                    completion_criteria='Record only supported limits.', refs=sorted(body['materials']),
                    depends_on=[], method_delivery=None)]))
        elif slot == 'data' and sum(item[0] == 'data' for item in calls) == 1:
            raw = sample_reply('data', 'dataset')
        elif slot == 'data':
            assert 'dataset' not in body['materials']
            assigned = json.loads(json.loads(body['minimum_delivery'])['assignment'])
            assert 'dataset' in assigned['authorized_material_refs']
            original['task'] = assigned['task_id']
            original['body'] = deepcopy(body)
            raw = dict(tool_request=dict(op='material_lookup', ref='dataset'))
        elif slot == 'tool_data':
            receipt = json.loads(messages[-1]['content'])
            result, ref = receipt['local_tool_receipt'], receipt['source_ref']
            assert result['operation'] == 'material_lookup' and result['status'] == 'available'
            assert result['original_ref'] == 'dataset' and result['value']
            assert not result['formal_execution_authorized']
            fetched.update(result=result, ref=ref)
            raw = dict(observed=None, refs=[], limits=[dict(kind='missing', text='The authorized catalogue does not establish observations.',
                refs=[ref], recheck='Obtain permitted observational evidence before formal research.')])
        elif stage == 'summary':
            evidence = body['current_business_request']['evidence']
            if not evidence.get('owner_assignments'):
                raw = dict(assign_work=dict(reason='A narrow metadata follow-up is sufficient.',
                    approach='Start from the original question and query authorized metadata if needed.',
                    decision_use='Check whether the stated limits remain necessary.',
                    tasks=[dict(task_ref='followup', role='data', goal='Check metadata limits using authorized evidence as needed.',
                        completion_criteria='Cite the actual material used; preserve limits.',
                        refs=['_question'], depends_on=[], method_delivery=None)]))
            else:
                assert fetched
                raw = dict(business_decision=answer(evidence, 'stop_round'))
        else:
            raise AssertionError((slot, stage))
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
                deadline = monotonic() + 60
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ('completed', 'blocked', 'needs_reconciliation'):
                        break
                    await asyncio.sleep(.05)
                assert job.state == 'completed', (job.model_dump(), calls)
                assert fetched and not job.decision['authorized_to_execute']
                path = root / ('team-review-' + version + '.sqlite')
                with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
                    source = tools.validate_source(db, version, fetched['ref'])
                    assert source['evidence_kind'] == 'material_reference'
                    assert team_consultation.evidence_roots(db, version, fetched['ref']) == team_consultation.evidence_roots(db, version, 'dataset')
                    sent = team_dispatch._sent(team_dispatch._history(db, version), original['task'])
                    assert 'dataset' not in sent['task']['materials']
                    assert tools._material_lookup_result(db, version, original['task'], sent['request']['binding'], 'not_authorized')['code'] == 'material_not_authorized'
                    with pytest.raises(ValueError, match='exact dispatched task'):
                        tools._material_lookup_result(db, version, 'another-task', sent['request']['binding'], 'dataset')
                    before = db.total_changes
                    with pytest.raises(ValueError, match='cycle|cyclic'):
                        team_consultation.evidence_roots(db, version, fetched['ref'], frozenset({fetched['ref']}))
                    assert db.total_changes == before
                with e.ws.connection(readonly=True) as db:
                    assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
                (root / 'material-lookup-proof.json').write_text(json.dumps(dict(kind='fixed_provider_material_lookup',
                    calls=calls, result=fetched, job=job.model_dump(), actual_official_model_calls=0),
                    ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        asyncio.run(run())
    finally:
        (root / 'material-lookup-observation.json').write_text(json.dumps(dict(calls=calls,
            jobs=[job.model_dump() for job in worker.jobs(root, project)]), ensure_ascii=False, indent=2), encoding='utf-8')
