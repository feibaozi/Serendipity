"""Platform context follows a verified owner scope, not role-copied refs."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import getpass
import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import team_dispatch as dispatch, team_consultation as peer, team_owner_work as owner
from app.research_lab import specialist_rounds, team_work_assignment as assignment, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_assistance_tool_format_repair import env, initial_owner
from test_team_lead_owner_transport import accept
from test_team_dispatch import sample_reply
from test_research_lab_dialogue_u2 import ROUTE, quote, grant, invoke
from test_round_intent_confirmation import understood, confirm


@pytest.fixture
def lead_start(env, monkeypatch, request):
    if getattr(request, 'param', False):
        project = env.f.create(env.p['original_text'], env.d['dataset_id'])
        assert invoke(env, project, grant(env, project, quote(env, project))).status_code == 200
        alignment = env.client.get('/projects/' + project + '/intent-alignment').json()
        body = dict(expected_epoch=0, **alignment['proposal'], minimum_delivery='Check metadata scope.', confirm_intent=True)
    else:
        project, body = understood(env)
    assert confirm(env, project, body).status_code == 200
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='a' * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: deepcopy(ROUTE))
    from app.api import research_team_round as rounds
    question, materials, version, path = rounds.context(env.ws.root, project)
    return dict(root=env.ws.root, workspace=env.ws, project=project, chain=chain, question=question,
        materials=materials, version=version, path=path, base=rounds.lead_request(question, materials, version), calls=[])


def publish_after_data_assistance(s):
    accept(s, s['packet'], dict(ask_role=dict(role='data', question='核查目录范围。',
        decision_use='决定下步任务。', refs=['_question', 'research_intent'], continuation=None)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        request = dispatch.dispatch(db, s['version'], task['task_id'])
    intent = dict(tool_request=dict(op='catalogue_discover'))
    s['outputs'].append(intent)
    assert s['provider'].role('data', request) == intent
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], request['binding'],
                          s['chain'], 1, intent, turn=0)
    assert result['status'] == 'available', result
    with specialist_rounds.read_snapshot(s['path']) as db:
        ref = tools.consumed_history(db, s['version'], task['task_id'], request['binding'], 0)[0]['ref']
    reply = dict(status='unknown', finding='目录只支持资格核查设计。', refs=[ref, 'research_intent'])
    s['outputs'].append(reply)
    assert s['provider'].tool_turn('data', request, 0, result) == reply
    producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'],
                                                 s['chain'], request, 0, reply)
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], task['task_id'], binding=request['binding'], reply=reply, producer=producer)
        packet = owner.prepare(db, s['version'], s['wid'])
        record = peer.view(db, s['version'], task['request_id'])
        assert 'team_capabilities' in peer.answer_scope(db, s['version'], record['request_id'])['materials']
    selected = sorted(set(packet['materials']) - {'team_capabilities', 'dataset'})
    raw = dict(business_decision=dict(initial_answer='先报告可得性限制，再审查一致性。',
        minimum_delivery=packet['current_business_request']['minimum_delivery'], assignments=[
            dict(task_ref='display', role='display', goal='说明证据限制。', completion_criteria='给出有据限制。',
                 refs=selected, depends_on=[], method_delivery=None),
            dict(task_ref='challenge', role='challenge', goal='检查说明一致性。', completion_criteria='核对原题与限制。',
                 refs=selected, depends_on=['display'], method_delivery=None)]))
    original = deepcopy(raw)
    accept(s, packet, raw)
    assert raw == original
    with specialist_rounds.read_snapshot(s['path']) as db:
        tasks = dispatch.status(db, s['version'])['tasks']
    return {t['role']: t for t in tasks.values() if t['kind'] == 'primary'}, original


def test_qualified_platform_context_reaches_dependency_without_editing_role_refs(initial_owner):
    s = initial_owner
    tasks, raw = publish_after_data_assistance(s)
    with s['workspace'].connection(readonly=True) as db:
        model_count = db.execute('SELECT count(*) FROM model_receipts').fetchone()[0]
    with closing(sqlite3.connect(s['path'])) as db, db:
        display = dispatch.dispatch(db, s['version'], tasks['display']['task_id'])
        peer_ref = next(ref for ref in tasks['display']['refs'] if ref.startswith('peer:'))
        dispatch.collect(db, s['version'], tasks['display']['task_id'], binding=display['binding'],
                         reply=sample_reply('display', peer_ref))
        challenge = dispatch.dispatch(db, s['version'], tasks['challenge']['task_id'])
        sent = dispatch._sent(dispatch._history(db, s['version']), tasks['challenge']['task_id'])
        assert 'team_capabilities' in sent['task']['materials']
        assert 'dataset' not in sent['task']['materials']
        current = dispatch.status(db, s['version'])['tasks']
        assert all(current[t['task_id']]['refs'] == t['refs'] for t in tasks.values())
        assert all('team_capabilities' not in item['refs'] for item in raw['business_decision']['assignments'])
        old = assignment.selected_scope(db, s['version'], tasks['display']['task_id'], request_binding=display['binding'])
        assert 'team_capabilities' in old['scope']['materials']
        assert json.loads(sent['task']['assignment'])['platform_context_refs'] == sorted(
            {'_question', 'intent_confirmation', 'research_intent', 'team_capabilities'})
    assert challenge['kind'] == 'primary'
    with s['workspace'].connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM model_receipts').fetchone()[0] == model_count
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0


def test_original_sent_scope_is_not_expanded_when_current_context_rule_changes(initial_owner, monkeypatch):
    s = initial_owner
    tasks, _ = publish_after_data_assistance(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        # A real issued packet using the prior, question-only context rule.
        with monkeypatch.context() as scoped:
            scoped.setattr(assignment, 'SYSTEM_CONTEXT_REFS', frozenset(('_question',)))
            display = dispatch.dispatch(db, s['version'], tasks['display']['task_id'])
        sent = deepcopy(dispatch._sent(dispatch._history(db, s['version']), tasks['display']['task_id']))
        assert 'team_capabilities' not in sent['task']['materials']
        old_scope = assignment.selected_scope(db, s['version'], tasks['display']['task_id'],
                                               request_binding=display['binding'])
        assert 'team_capabilities' not in old_scope['scope']['materials']
        peer_ref = next(ref for ref in tasks['display']['refs'] if ref.startswith('peer:'))
        dispatch.collect(db, s['version'], tasks['display']['task_id'], binding=display['binding'],
                         reply=sample_reply('display', peer_ref))
        dispatch.dispatch(db, s['version'], tasks['challenge']['task_id'])
        assert dispatch._sent(dispatch._history(db, s['version']), tasks['display']['task_id']) == sent
        assert assignment.selected_scope(db, s['version'], tasks['display']['task_id'],
                                         request_binding=display['binding']) == old_scope
        # The historical missing-field encoder is read as its original scope.
        original_history = dispatch._history
        def old_encoder(connection, selected_version):
            rows = deepcopy(original_history(connection, selected_version))
            for row in rows:
                event = row['event']
                if event['op'] == 'dispatch' and event['request']['binding'] == display['binding']:
                    encoded = json.loads(event['task']['assignment'])
                    encoded.pop('platform_context_refs')
                    event['task']['assignment'] = json.dumps(encoded)
            return rows
        with monkeypatch.context() as scoped:
            scoped.setattr(dispatch, '_history', old_encoder)
            historical = assignment.selected_scope(db, s['version'], tasks['display']['task_id'],
                                                   request_binding=display['binding'])
        assert historical == old_scope


@pytest.mark.parametrize('change', ['value', 'version'])
def test_platform_context_current_content_and_version_are_required(initial_owner, change):
    s = initial_owner
    tasks, _ = publish_after_data_assistance(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = dispatch.status(db, s['version'])
        notebook = workspace.view(db, state['notebook'])
        value = notebook['sources']['team_capabilities']
        workspace.correct_source(db, notebook['project'], parent=notebook['head'], ref='team_capabilities',
            value='{"forged_context":true}', reason='Fixed currentness negative.')
        if change == 'version':
            current = workspace.view(db, notebook['project'])
            workspace.correct_source(db, notebook['project'], parent=current['head'], ref='team_capabilities',
                value=value, reason='Restore the original content with a new actual version.')
        before = deepcopy(dispatch._history(db, s['version']))
        with pytest.raises(ValueError, match='input scope changed'):
            dispatch.dispatch(db, s['version'], tasks['display']['task_id'])
        assert dispatch._history(db, s['version']) == before


@pytest.mark.parametrize('lead_start', [True], indirect=True)
def test_unselected_research_source_does_not_become_automatic_context(initial_owner):
    s = initial_owner
    tasks, _ = publish_after_data_assistance(s)
    with closing(sqlite3.connect(s['path'])) as db, db:
        display = dispatch.dispatch(db, s['version'], tasks['display']['task_id'])
        sent = dispatch._sent(dispatch._history(db, s['version']), tasks['display']['task_id'])
        assert 'dataset' not in sent['task']['materials']
        peer_ref = next(ref for ref in tasks['display']['refs'] if ref.startswith('peer:'))
        dispatch.collect(db, s['version'], tasks['display']['task_id'], binding=display['binding'],
                         reply=sample_reply('display', peer_ref))
        before = deepcopy(dispatch._history(db, s['version']))
        with pytest.raises(ValueError, match='dependency evidence is outside assigned material scope'):
            dispatch.dispatch(db, s['version'], tasks['challenge']['task_id'])
        assert dispatch._history(db, s['version']) == before


def test_foreign_task_scope_has_no_automatic_context_authority(initial_owner):
    s = initial_owner
    tasks, _ = publish_after_data_assistance(s)
    with specialist_rounds.read_snapshot(s['path']) as db:
        with pytest.raises((ValueError, KeyError)):
            assignment.selected_scope(db, 'foreign-project-version', tasks['display']['task_id'])
        with pytest.raises((ValueError, KeyError)):
            assignment.selected_scope(db, s['version'], 'unpublished-task')
