"""A real question is shareable intent before any dataset or primary dispatch."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api.research_team_round import lead_request
from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_owner_work as owner, team_workspace as workspace
from app.research_lab import team_workspace_roles as roles
from app.research_lab.planning import seal


def _paid(packet):
    return dict(slot='owner_work', ticket=owner.ticket(packet), wire_hash=seal(packet))


def _prepare(db, question):
    bare = lead_request(question, {}, 'v')
    initial = dispatch.bootstrap(db, 'v', project='fixture', question=question, materials={},
        lead_request_binding=seal(bare), authorization_binding=seal(['fixture-authorization']))
    preparation, = dispatch._history(db, 'v')
    work_id = owner.ensure(db, 'v', 'fixture',
        dict(stage='lead', request_binding=seal(bare)),
        dict(stage='lead', prepare_binding=preparation['binding']))
    return work_id, initial, owner.prepare(db, 'v', work_id)


def _ask():
    return {'ask_role': dict(role='observer', question='请核清原题中同一时段比较的意图与尚待澄清项。',
        decision_use='据此拟定最低交付并决定是否需要资料。', refs=['_question'], continuation=None)}


def _answer(db, helper):
    request = dispatch.dispatch(db, 'v', helper['task_id'])
    answer = dict(status='supported', finding='题面要求同一时段比较，尚未提供可核查联动的观测资料。', refs=['_question'])
    dispatch.collect(db, 'v', helper['task_id'], binding=request['binding'], reply=answer)
    return answer


def test_lead_can_ask_a_real_idle_helper_about_only_the_question_intent(tmp_path):
    question = '银行与科技盘中联动：先明确同一时段比较的研究意图与最低交付。'
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        work_id, initial, packet = _prepare(db, question)
        original = deepcopy(workspace.view(db, initial['notebook']))
        assert packet['materials'] == {'_question': question}
        assert packet['minimum_delivery'] is None and packet['terminal_context'] is None
        assert dispatch.status(db, 'v')['tasks'] == {}
        raw = _ask()
        result = owner.receive(db, 'v', work_id, step_binding=packet['binding'], raw=raw,
            producer=_paid(packet))
        known = owner.require_known_result(db, 'v', work_id, packet['binding'])
        current = dispatch.status(db, 'v')
        notebook = workspace.view(db, initial['notebook'])
        assert notebook['sources'] == original['sources'] == {'_question': question}
        assert notebook['source_versions'] == original['source_versions']
        assert current['phase'] == 'preparing' and current['first_reply'] is None
        assert current['primary_publication'] is None and not notebook['work']
        db.commit()  # Retain the actual known result even when the feature assertion fails.
        print({'owner_state': result['state'], 'known_status': known['status'],
               'safe_errors': known['safe_errors'], 'helper_count': len(current['tasks'])})
        assert known['status'] == 'accepted', 'a declared intent-only AskRole must register a real helper'
        helper, = current['tasks'].values()
        assert helper['kind'] == 'assistance' and helper['role'] == 'observer'
        assert helper['refs'] == ['_question'] and helper['parent_task_id'] is None
        assert helper['parent_origin']['owner_work_id'] == work_id
        request = peer.view(db, 'v', helper['request_id'])
        assert request['materials'] == packet['materials']
        assert request['material_versions'] == packet['source_versions']
        assert request['request'] == raw['ask_role']
        assert peer.evidence_roots(db, 'v', '_question') == {'_question': 'intent'}
        assert not peer.has_material_basis(db, 'v', '_question')
        answer = _answer(db, helper)
        ref = 'peer:'+helper['request_id']
        following = owner.prepare(db, 'v', work_id)
        assert following['owner_work_id'] == work_id
        assert following['parent_step_binding'] == known['result_binding']
        assert following['prior_requests'] == [dict(step_binding=packet['binding'], ask_role=raw['ask_role'])]
        message, = following['peer_messages']
        assert message['owner_step_binding'] == packet['binding']
        assert message['message']['reply'] == answer and message['message']['ref'] == ref
        assert set(following['materials']) == {'_question', ref}
        notebook = workspace.view(db, initial['notebook'])
        assert notebook['sources']['_question'] == question
        assert notebook['source_versions']['_question'] == original['source_versions']['_question']
        assert set(notebook['items']) == {'scope', 'task/'+helper['task_id']}
        assert len(notebook['work']) == 1  # Only the real helper's PeerAnswer submission.
        assert dispatch.status(db, 'v')['first_reply'] is None
        assert peer.evidence_roots(db, 'v', ref) == {'_question': 'intent'}
        assert not peer.has_material_basis(db, 'v', ref)


@pytest.mark.parametrize('basis', ['question', 'intent_peer'])
def test_question_and_real_intent_peer_cannot_become_data_observations(tmp_path, basis):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        work_id, initial, packet = _prepare(db, '银行与科技盘中联动：核清同窗比较的意图。')
        owner.receive(db, 'v', work_id, step_binding=packet['binding'], raw=_ask(), producer=_paid(packet))
        helper, = dispatch.status(db, 'v')['tasks'].values()
        _answer(db, helper)
        ref = 'peer:'+helper['request_id']
        final = owner.prepare(db, 'v', work_id)
        raw = dict(business_decision=dict(initial_answer='题意已获协助解释，尚无观测资料。',
            minimum_delivery='列明可核查信息和实际缺口。', assignments=[dict(task_ref='check', role='data',
                goal='核清现有资料是否支持联动。', completion_criteria='区分意图与观测资料。',
                refs=sorted(final['materials']), depends_on=[])]))
        assert owner.receive(db, 'v', work_id, step_binding=final['binding'], raw=raw,
            producer=_paid(final))['state'] == 'completed'
        primary, = [job for job in dispatch.status(db, 'v')['tasks'].values() if job['kind']=='primary']
        request = dispatch.dispatch(db, 'v', primary['task_id'])
        sent = dispatch._sent(dispatch._history(db, 'v'), primary['task_id'])
        actual_packet, _ = roles._packet(db, sent['task'], (), None)
        observed_refs = actual_packet['schema']['oneOf'][0]['properties']['refs']['items']['enum']
        assert '_question' not in observed_refs and ref in observed_refs
        cited = '_question' if basis=='question' else ref
        assert cited in actual_packet['inputs']['materials']
        assert peer.evidence_roots(db, 'v', cited) == {'_question': 'intent'}
        before = deepcopy(workspace.view(db, initial['notebook'])['work'])
        with pytest.raises(ValueError, match='intent.*not observational'):
            dispatch.collect(db, 'v', primary['task_id'], binding=request['binding'],
                reply=dict(observed='同窗价格联动已经得到验证。', refs=[cited], limits=[]))
        assert dispatch.status(db, 'v')['tasks'][primary['task_id']]['state'] == 'dispatched'
        assert workspace.view(db, initial['notebook'])['work'] == before
