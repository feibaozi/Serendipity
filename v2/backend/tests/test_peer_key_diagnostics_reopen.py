"""A bounded QDC diagnostic shared by the assigned helper wakes the exact original task."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as review, research_team_tools as tools
from app.research_lab import library_qualification, team_consultation as peer, team_dispatch as dispatch
from test_library_key_diagnostics import source
from test_library_qualification import library, metadata
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_owner_execution_boundaries import decision
from test_team_lead_owner_transport import accept


def test_wait_for_helper_key_diagnostic_receives_one_targeted_wake(initial_owner, library):
    s = initial_owner
    root, directory, _, _, diagnostic = source(library)
    library_qualification.admit(root, directory, authority_ref='fixture:read-only-library')
    plan=decision()
    specs=plan['business_decision']['assignments']
    specs.append(dict(specs[0],task_ref='unrelated',goal='Separately verify dictionary terminology.'))
    accept(s,s['packet'],plan)
    with closing(sqlite3.connect(s['path'])) as db, db:
        tasks=list(dispatch.status(db,s['version'])['tasks'].values())
        parent=next(task for task in tasks if task['task_ref']=='data')
        unrelated=next(task for task in tasks if task['task_ref']=='unrelated')
        packet=dispatch.dispatch(db,s['version'],parent['task_id'])
        other=dispatch.dispatch(db,s['version'],unrelated['task_id'])
    project, version = s['project'], s['version']
    provider = s['provider']
    parent_id = parent['task_id']
    def call(role, packet, reply):
        s['outputs'].append(reply)
        assert provider.role(role, packet) == reply
        return reply
    def receive(role, packet, reply, producer=None):
        with closing(sqlite3.connect(s['path'])) as db:
            review._receive_project_role(db, root, project, version, role, packet, reply, producer=producer)
    def progress(action, wait=None):
        return dict(summary='保留已知资料；当前需核实时间键的实际存储形态，随后判断能否调整查询。',
                    evidence_refs=['dataset'], unresolved='分区内时间键和代码形态尚待核查。',
                    next_action=action, wait_for=wait)
    ask = dict(role='observer',question='请核查目标合成分区内标识符与日期字段的实际存储形态。',
        decision_use='若样本显示整数时间键，区分物理位数和未证实的时间单位。',refs=['dataset'],
        continuation=progress('continue'))
    receive('data',packet,call('data',packet,dict(ask_role=ask)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        job=dispatch.status(db,version)['tasks'][parent_id]
        request_id,=job['peer_requests']
        helper_id=peer.view(db,version,request_id)['task_id']
        waiting=dispatch.dispatch(db,version,parent_id)
        helper=dispatch.dispatch(db,version,helper_id)
    wait=dict(task_progress=progress('wait',dict(kind='peer',request_id=request_id)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        with pytest.raises(ValueError,match='outside this task'):
            dispatch.checkpoint(db,version,unrelated['task_id'],binding=other['binding'],progress=wait['task_progress'])
    receive('data',waiting,call('data',waiting,wait))
    with closing(sqlite3.connect(s['path'])) as db, db:
        assert not dispatch.wake_ready(db,version,now=datetime(2099,1,1,tzinfo=timezone.utc))
    args=(root,project,version,helper_id,helper['binding'],s['chain'],1)
    discover=call('observer',helper,dict(tool_request=dict(op='library_metadata')))
    directory_result=tools.accept(*args,discover,turn=0)
    candidate=next(i['candidate_id'] for i in directory_result['items'] if i['logical_key']=='alpha')
    inspect=dict(tool_request=dict(diagnostic,candidate_id=candidate))
    s['outputs'].append(inspect)
    assert provider.tool_turn('observer',helper,0,directory_result)==inspect
    diagnostic_result=tools.accept(*args,inspect,turn=1)
    assert diagnostic_result['integer_digit_widths']=={'13':3}
    assert not diagnostic_result['format_confirmed']
    with closing(sqlite3.connect(s['path'])) as db, db:
        refs=tools.consumed_history(db,version,helper_id,helper['binding'],1)
        diagnostic_ref=refs[-1]['ref']
        assert not dispatch.wake_ready(db,version)
        assert dispatch.status(db,version)['tasks'][parent_id]['state']=='waiting_input'
    finding='合成分区的 3 个时间键都是 13 位整数，单位仍待证实。'
    reply=dict(status='supported',finding=finding,refs=[diagnostic_ref])
    s['outputs'].append(reply)
    assert provider.tool_turn('observer',helper,1,diagnostic_result)==reply
    producer=transport.confirm_tool_completion(root,project,version,s['chain'],helper,1,reply)
    receive('observer',helper,reply,producer)
    with closing(sqlite3.connect(s['path'])) as db, db:
        peer.publish_answer(db,version,helper_id)
        assert dispatch.wake_ready(db,version)
        peer.publish_answer(db,version,helper_id)
        assert not dispatch.wake_ready(db,version)
        resumed=dispatch.dispatch(db,version,parent_id)
        scope=json.loads(dispatch._sent(dispatch._history(db,version),parent_id)['task']['assignment'])
        assert scope['wake_receipt']['request_id']==request_id
        assert scope['peer_replies'][request_id]['reply']==reply
        assert scope['wake_receipt']['peer_work_id']==scope['peer_replies'][request_id]['work_id']
        assert resumed['task_id']==parent_id
        wakes=[i['event'] for i in dispatch._history(db,version) if i['event']['op']=='wake']
        assert [e['task_id'] for e in wakes]==[parent_id]
        other_state=dispatch.status(db,version)['tasks'][unrelated['task_id']]
        assert other_state['binding']==other['binding'] and not other_state['peer_replies']
    # Seeing a reply in a new step establishes the baseline for any further explicit wait.
    receive('data',resumed,call('data',resumed,wait))
    with closing(sqlite3.connect(s['path'])) as db, db:
        assert not dispatch.wake_ready(db,version,now=datetime(2099,1,1,tzinfo=timezone.utc))
        assert dispatch.status(db,version)['tasks'][parent_id]['state']=='waiting_input'
