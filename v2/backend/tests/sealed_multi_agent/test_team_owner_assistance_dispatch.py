"""Local domain proof of real assistants attached to an independent owner stage."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_workspace as workspace
from test_team_owner_work import activated, owner, paid, progress
from test_team_coordination import decide


def ask_owner(db):
    ids, origin, activation, family = activated(db)
    work_id = owner().ensure(db,'v','fixture',origin,activation)
    first = owner().prepare(db,'v',work_id)
    owner().receive(db,'v',work_id,step_binding=first['binding'],raw=progress(),producer=paid(first))
    packet = owner().prepare(db,'v',work_id)
    raw = dict(ask_role=dict(role='observer',question='相关工作只证明目录口径时，怎样保留解释的证据边界？',
        decision_use='决定本案依赖应怎样调整并保留仍未知的覆盖。',refs=['catalog'],continuation=None))
    owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
    requests = [task for task in dispatch.status(db,'v')['tasks'].values() if task['kind']=='assistance']
    helper, = requests
    return ids,work_id,packet,raw,helper,family


def test_owner_progress_and_real_helper_return_to_business_finalizer_without_a_fake_primary(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        ids,work_id,packet,ask,helper,family = ask_owner(db)
        state = dispatch.status(db,'v')
        original_ids = set(ids.values())
        assert {key for key,task in state['tasks'].items() if task['kind']=='primary'}==original_ids
        assert work_id not in state['tasks'] and helper['parent_task_id'] is None
        assert helper['parent_origin']==dict(kind='owner_stage',owner_work_id=work_id,
            step_binding=packet['binding'],stage_origin=packet['stage_origin'])
        assert all(state['tasks'][key]['depends_on']==[] for key in original_ids)
        request = peer.view(db,'v',helper['request_id'])
        assert request['parent_origin']==helper['parent_origin']
        assert peer.submit_owner(db,'v',work_id,packet['binding'],ask)['task_id']==helper['task_id']
        receipt = owner().require_accepted_action(db,'v',work_id,packet['binding'])
        assert receipt['application']==dict(kind='ask_role',binding=request['request_binding'])
        sent = dispatch.dispatch(db,'v',helper['task_id'])
        actual = dict(status='supported',finding='目录存在支持口径解释，但不证明实际覆盖；交付需保留此限。',refs=['catalog'])
        dispatch.collect(db,'v',helper['task_id'],binding=sent['binding'],reply=actual)
        message = peer.view(db,'v',helper['request_id'])['answer']
        record = peer.require_owner_message(db,'v',work_id,helper['request_id'],message['message_id'])
        assert record['message']['reply']==actual and record['message']['work_id']==dispatch.status(db,'v')['tasks'][helper['task_id']]['work_id']
        ref = 'peer:'+helper['request_id']
        assert record['source_scope']['materials'][ref]==workspace.canonical(actual)
        assert not any(row['event']['op'] in ('peer_reply','peer_failure','peer_repair_reply') for row in dispatch._history(db,'v'))
        next_packet = owner().prepare(db,'v',work_id)
        assert ref in next_packet['materials'] and actual['finding'] in json.dumps(next_packet,ensure_ascii=False)
        decision = decide(dependencies=[dict(task_id=ids['a'],depends_on=[ids['b']])])
        decision['reason']='负责人结合目录边界复查，依赖实际已提交的相关工作；保留覆盖未知。'
        owner().receive(db,'v',work_id,step_binding=next_packet['binding'],
                        raw=dict(business_decision=decision),producer=paid(next_packet))
        assert dispatch.status(db,'v')['tasks'][ids['a']]['depends_on']==[ids['b']]
        resumed = dispatch.dispatch(db,'v',ids['a'])
        assignment = json.loads(json.loads(json.loads(resumed['messages'][1]['content'])['minimum_delivery'])['assignment'])
        projected, = assignment['coordination_decisions']
        assert projected['reason_visibility']=='outside_task_scope' and 'reason' not in projected
        assert projected['owner_work_id']==work_id and projected['scope_fingerprint']
        full = dispatch.coordination_reason_projection(db,'v',dispatch.status(db,'v')['coordinations'][packet['stage_origin']['case_id']]['decision'],
            next_packet['materials'],next_packet['source_versions'])
        assert full['reason_visibility']=='visible' and full['reason']==decision['reason']
        for key,request_binding in ((ids['a'],resumed['binding']),(ids['c'],dispatch.dispatch(db,'v',ids['c'])['binding'])):
            dispatch.collect(db,'v',key,binding=request_binding,reply=dict(observed='同题目录边界已核。',refs=['catalog'],limits=[]))
        preview = summary.preview(db,'v')
        assert len(preview['items'])==3 and len(preview['peer_assistance'])==1
        assert preview['peer_assistance'][0]['parent_origin']==helper['parent_origin']
        evidence, = preview['coordination_decisions']
        assert evidence['effective_origin']=='owner_continuation' and evidence['producer']==paid(next_packet)
        assert evidence['input_scope']['materials'][ref]==workspace.canonical(actual)


def test_owner_helper_known_bad_final_is_a_safe_real_message_not_an_unknown_transport(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        _,work_id,packet,_,helper,_ = ask_owner(db)
        sent = dispatch.dispatch(db,'v',helper['task_id'])
        bad = dict(status='supported',finding='LOCAL_BAD_OWNER_HELPER_RAW',refs=['LOCAL_BAD_OWNER_HELPER_REF'])
        dispatch.collect(db,'v',helper['task_id'],binding=sent['binding'],error='Known rejected helper final',rejected_reply=bad)
        actual = peer.view(db,'v',helper['request_id'])['failure']
        value = peer.require_owner_message(db,'v',work_id,helper['request_id'],actual['message_id'])
        assert value['message']['failure_code']=='owner_helper_repair_not_supported'
        assert 'LOCAL_BAD_OWNER_HELPER_' not in json.dumps(value) and 'error' not in value['message']
        assert not value['message'].get('ref') and not peer.view(db,'v',helper['request_id'])['answer']
        state = dispatch.status(db,'v')
        notebook = workspace.view(db,state['notebook'])
        assert state['tasks'][helper['task_id']]['state']=='failed'
        assert 'peer:'+helper['request_id'] not in notebook['sources']
        next_packet = owner().prepare(db,'v',work_id)
        assert 'owner_helper_repair_not_supported' in json.dumps(next_packet)
        assert 'LOCAL_BAD_OWNER_HELPER_' not in json.dumps(next_packet)
        with pytest.raises(ValueError,match='another parent'):
            peer.require_owner_message(db,'v','another-owner',helper['request_id'],actual['message_id'])
