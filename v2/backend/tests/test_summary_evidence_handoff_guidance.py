"""Ordinary summary gaps use the existing owner question, not a tool worksheet."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_round as rounds
from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_workspace as workspace
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import env, initial_owner, accept, prepare
from test_team_summary_owner_transport import summary_owner


@pytest.fixture
def published_summary_owner(summary_owner, monkeypatch):
    """Use the existing normal fixture with today's real round publication step."""
    import test_team_summary_owner_transport as original
    from app.research_lab import team_research_rounds
    original_accept = original.accept
    def accepted_and_published(s, *args, **kwargs):
        receipt = original_accept(s, *args, **kwargs)
        with closing(sqlite3.connect(s['path'])) as db, db:
            publication = dispatch.require_primary_publication(db, s['version'])
            team_research_rounds.publish(db, s['version'], s['project'], publication['binding'])
        return receipt
    monkeypatch.setattr(original, 'accept', accepted_and_published)
    return summary_owner


def ordinary_guidance(text):
    assert text.find('普通缺证') >= 0, 'Explain ordinary missing evidence in the actual summary menu.'
    assert 'ask_role' in text
    assert all(field in text for field in ('question', 'decision_use', 'refs'))
    assert '专员' in text and '工具' in text and '来源' in text
    assert '内部核查的来源任务及数据任务同样按候选逐字引用。' not in text
    assert '如果存在尚未尝试、可由已登记工具查证且影响下一步的数据缺口，选择 check_internal，' not in text


def test_actual_summary_owner_guides_question_and_reply_does_not_replace_primary(published_summary_owner):
    s = published_summary_owner()
    packet = s['packet']
    assert packet['stage_origin']['stage'] == 'summary'
    assert s['calls'] == ['owner_work', 'data']
    assert 'intraday_catalogue' not in packet['materials']
    wire = s['provider']._messages(packet)
    guidance = wire[0]['content'].split('\nJSON Schema: ', 1)[0]
    print('NORMAL_SUMMARY_OWNER_READY ' + json.dumps(dict(stage='summary', prior_fixed_calls=s['calls'],
        owner_work_id=s['wid'], actual_wire=True, real_model_calls=0)))
    ordinary_guidance(guidance)
    with closing(sqlite3.connect(s['path'])) as db:
        state = dispatch.status(db, s['version'])
        original_work_id = state['tasks'][s['data_task']]['work_id']
        original_work = deepcopy(workspace.view(db, state['notebook'])['work'][original_work_id])
    raw = dict(ask_role=dict(role='observer', question='原数据交件还缺什么依据才能判断覆盖？',
        decision_use='决定保留哪些限制及后续需要补查什么。', refs=[]))
    accept(s, packet, raw)
    with closing(sqlite3.connect(s['path'])) as db, db:
        helper, = [task for task in dispatch.status(db, s['version'])['tasks'].values() if task['kind'] == 'assistance']
        request = dispatch.dispatch(db, s['version'], helper['task_id'])
    reply = dict(status='unknown', finding='没有事实附件，不能据此认定实际覆盖。', refs=[])
    s['outputs'].append(reply)
    assert s['provider'].role('observer', request) == reply
    with closing(sqlite3.connect(s['path'])) as db, db:
        dispatch.collect(db, s['version'], helper['task_id'], binding=request['binding'], reply=reply)
        state = dispatch.status(db, s['version'])
        assert state['tasks'][s['data_task']]['work_id'] == original_work_id
        assert workspace.view(db, state['notebook'])['work'][original_work_id] == original_work
        assert summary._saved(db, s['version']) is None
        message = peer.view(db, s['version'], helper['request_id'])['answer']
        assert peer.require_owner_message(db, s['version'], s['wid'], helper['request_id'], message['message_id'])['message']['reply'] == reply
    following = prepare(s)
    assert following['owner_work_id'] == packet['owner_work_id']
    assert reply['finding'] in json.dumps(following, ensure_ascii=False)
    assert s['calls'] == ['owner_work', 'data', 'owner_work', 'observer']


@pytest.mark.parametrize('intraday', [False, True])
def test_summary_request_default_is_business_question_and_keeps_explicit_mechanical_branch(intraday):
    materials = {}
    if intraday:
        materials['intraday_catalogue'] = json.dumps(dict(partitions=[
            dict(reading_contract=dict(read_operation='lookup_industry_index'))]))
    packet = dict(question='Review a stated coverage gap.', materials=materials,
        first_reply=dict(minimum_delivery='Explain evidence and remaining gaps.'),
        items=[dict(task_id='data', role='data', state='returned', work_id='data-work',
            refs=['intraday_catalogue'] if intraday else [], depends_on=[], reply=dict(observed=None,
                refs=['intraday_catalogue'] if intraday else [], limits=[dict(refs=['intraday_catalogue'],
                text='Identity remains unknown.', recheck='Resolve the identity.')] if intraday else []))])
    request = rounds.summary_request(packet)
    assert ('check_internal' in request['schema']['properties']['next_step']['enum']) is intraday
    ordinary_guidance(request['instruction'])
    if intraday:
        assert '机械核查' in request['instruction'] and 'check_internal' in request['instruction']
