"""Fixed paid normal-entry questions share the author's selected attachments only."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import intent_alignment, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import env, initial_owner, accept, prepare


def question(refs, role='observer'):
    return dict(ask_role=dict(role=role, question='哪些依据足以判断覆盖仍未知？',
        decision_use='决定后续需要核查什么。', refs=refs))


def helper_packet(s):
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper, = [job for job in dispatch.status(db, s['version'])['tasks'].values()
                   if job['kind'] == 'assistance']
        packet = dispatch.dispatch(db, s['version'], helper['task_id'])
        sent = dispatch._sent(dispatch._history(db, s['version']), helper['task_id'])
    return helper, packet, sent


@pytest.mark.parametrize('refs', [[], ['dataset']])
def test_owner_question_shares_only_selected_attachments_and_returns_once(initial_owner, refs):
    s = initial_owner
    original = s['packet']
    result = accept(s, original, question(refs))
    helper, packet, sent = helper_packet(s)
    assert set(sent['task']['materials']) == {'_question', *refs}
    with closing(sqlite3.connect(s['path'])) as db, db:
        request = peer.view(db, s['version'], helper['request_id'])
        assert request['materials'] == original['materials']  # identity, not attachments
        assert peer.submit_owner(db, s['version'], s['wid'], original['binding'], question(refs))['task_id'] == helper['task_id']
    answer = dict(status='supported' if refs else 'unknown', finding='仅保留实际所知范围。', refs=refs)
    s['outputs'].append(answer)
    assert s['provider'].role('observer', packet) == answer
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=packet['binding'], reply=answer)
        dispatch.collect(db, s['version'], helper['task_id'], binding=packet['binding'], reply=answer)
        message = peer.view(db, s['version'], helper['request_id'])['answer']
        actual = peer.require_owner_message(db, s['version'], s['wid'], helper['request_id'], message['message_id'])
        assert actual['message']['reply'] == answer
    assert answer['finding'] in json.dumps(prepare(s), ensure_ascii=False)
    transport.verify_owner_work_completion(s['root'], s['project'], s['version'], s['chain'], result)
    assert s['provider'].known_owner_work(original, transport.owner_work_ticket(s['project'], s['version'], original)) == question(refs)
    assert s['calls'] == ['owner_work', 'observer']


def test_method_helper_unknown_returns_through_real_fixed_sdk(initial_owner):
    pytest.importorskip('langgraph.checkpoint.sqlite')
    s = initial_owner
    original = s['packet']
    accept(s, original, question([], 'method'))
    helper, packet, sent = helper_packet(s)
    assert set(sent['task']['materials']) == {'_question'}
    assert all(set(item['refs']) <= {'_question'} for item in sent['task']['context'].values())
    answer = dict(status='unknown', finding='纯问题没有事实附件，保留未知。', refs=[])
    s['outputs'].append(dict(content=json.dumps(answer), tool_calls=[]))
    raw, producer = rounds._run_method_sdk(s['root'], s['project'], s['version'], s['provider'], packet)
    assert raw == answer
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'method', packet, raw, producer=producer)
        assert dispatch.status(db, s['version'])['tasks'][helper['task_id']]['state'] == 'returned'
        message = peer.view(db, s['version'], helper['request_id'])['answer']
        assert peer.require_owner_message(db, s['version'], s['wid'], helper['request_id'], message['message_id'])['message']['reply'] == answer
    assert answer['finding'] in json.dumps(prepare(s), ensure_ascii=False)
    assert s['calls'] == ['owner_work', 'method_harness']


def test_specialist_pure_question_returns_to_its_original_task(initial_owner):
    s = initial_owner
    minimum = intent_alignment.read(s['root'], s['project'])['confirmation']['minimum_delivery']
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='先核附件可支持的范围。',
        minimum_delivery=minimum, assignments=[dict(role='data', goal='核覆盖说明。',
            completion_criteria='交付有据范围及缺项。', refs=['dataset'], depends_on=[])])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        parent, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], parent['task_id'])
    s['outputs'].append(question([]))
    raw = s['provider'].role('data', packet)
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', packet, raw)
    helper, packet, sent = helper_packet(s)
    assert helper['parent_task_id'] == parent['task_id']
    assert set(sent['task']['materials']) == {'_question'}
    answer = dict(status='unknown', finding='缺少事实材料，不能判断实际覆盖。', refs=[])
    s['outputs'].append(answer)
    assert s['provider'].role('observer', packet) == answer
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=packet['binding'], reply=answer)
        current = dispatch.status(db, s['version'])['tasks'][parent['task_id']]
        assert current['peer_replies'][helper['request_id']]['reply'] == answer
    assert s['calls'] == ['owner_work', 'data', 'observer']


def test_foreign_attachment_and_supported_without_evidence_stay_rejected(initial_owner):
    s = initial_owner
    with pytest.raises(ValueError):
        owner._parse(s['packet'], question(['unshared-draft']))
    with pytest.raises(ValueError):
        peer.PeerAnswer.model_validate(dict(status='supported', finding='Unsupported assertion.', refs=[]))
    with closing(sqlite3.connect(s['path'])) as db:
        assert not dispatch.status(db, s['version'])['tasks']
    assert s['calls'] == []


def test_normal_collect_preserves_method_reference_field_diagnostic(initial_owner):
    from app.research_lab.method_validation import MethodEvidenceError
    from test_team_dispatch import sample_reply
    s = initial_owner
    minimum = intent_alignment.read(s['root'], s['project'])['confirmation']['minimum_delivery']
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='只要有据候选设计。', minimum_delivery=minimum,
        assignments=[dict(role='method', goal='提出候选设计。', completion_criteria='保留证据与限制。',
            refs=sorted(s['materials']), depends_on=[], method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        packet = dispatch.dispatch(db, s['version'], task['task_id'])
        raw = sample_reply('method', 'dataset')
        raw.update(disposition='design', method_id=None, pilot=None, validation=None,
            research_design=dict(evidence_refs=['_question'], steps=['Inspect metadata.'],
                output='Candidate only.', stop='No execution.', execution=None))
        with pytest.raises(MethodEvidenceError) as rejected:
            dispatch.collect(db, s['version'], task['task_id'], binding=packet['binding'], reply=raw)
        assert rejected.value.path == ['research_design', 'evidence_refs', 0]
        assert rejected.value.rule == 'material_references'


def test_frozen_action_menu_keeps_new_prototype_wait_and_named_capability(initial_owner):
    from app.research_lab import prototype, specialist_pilot as pilot
    from app.research_lab.planning import canonical, seal
    s = initial_owner
    minimum = intent_alignment.read(s['root'], s['project'])['confirmation']['minimum_delivery']
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='只要有据候选设计。', minimum_delivery=minimum,
        assignments=[dict(role='method', goal='提出候选设计。', completion_criteria='保留证据与限制。',
            refs=sorted(s['materials']), depends_on=[], method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = dispatch.status(db, s['version'])['tasks'].values()
        dispatch.dispatch(db, s['version'], task['task_id'])
        base = dispatch._sent(dispatch._history(db, s['version']), task['task_id'])['method_packet']
    # Compile frozen author note fields without claiming these unit IDs are paid facts.
    note_inputs = deepcopy(base['inputs'])
    brief = json.loads(note_inputs['task']['minimum_delivery'])
    assignment = json.loads(brief['assignment'])
    assignment.update(task_inbox_v1={'fixed-message': 'unread'}, allow_note_changes=True)
    brief['assignment'] = canonical(assignment)
    note_inputs['task']['minimum_delivery'] = canonical(brief)
    base = pilot.packet('method', note_inputs, trial_binding_protocol=base.get('trial_binding_protocol'),
        peer_request_protocol=base.get('peer_request_protocol'), progress_protocol=base.get('progress_protocol'),
        confirmed_research_context=base.get('confirmed_research_context'))
    # Schema composition only: real built-in capability metadata, no tool execution.
    capability = dict(prototype.capabilities(), operation='prototype_capabilities')
    ref = 'tool:' + seal(capability)
    inputs = deepcopy(base['inputs'])
    inputs['task']['materials'][ref] = canonical(capability)
    inputs['role_design_refs'].append(ref)
    fresh = pilot.packet('method', inputs, trial_binding_protocol=base.get('trial_binding_protocol'),
        peer_request_protocol=base.get('peer_request_protocol'), progress_protocol=base.get('progress_protocol'),
        confirmed_research_context=base.get('confirmed_research_context'))
    projected = pilot.bind_issued_actions(base, fresh)
    progress = next(branch['properties']['task_progress'] for branch in projected['schema']['oneOf']
                    if 'task_progress' in branch.get('properties', {}))
    assert progress['properties']['wait_for']['anyOf'].count({'$ref': '#/$defs/TaskPrototypeWait'}) == 1
    assert set(progress['properties']['inbox_updates']['properties']) == {'fixed-message'}
    assert not {'summary', 'unresolved', 'evidence_refs'} & set(progress['required'])
    wait = projected['schema']['$defs']['TaskPrototypeWait']
    assert wait['properties']['catalogue_ref']['enum'] == [ref]
    assert projected['instruction'].count('可登记 prototype_capability 等待') == 1
    assert projected['instruction'].count(pilot.TASK_TOOL_INSTRUCTION) == 1
    ask = lambda packet: next(branch['properties']['ask_role'] for branch in packet['schema']['oneOf']
                              if 'ask_role' in branch.get('properties', {}))
    assert ask(projected)['properties']['refs'].get('minItems') == ask(base)['properties']['refs'].get('minItems')
    assert ref in ask(projected)['properties']['refs']['items']['enum']
