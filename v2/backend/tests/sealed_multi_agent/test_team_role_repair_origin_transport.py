"""Only new paid origin branches; fixed v1 projection is an engineering protocol vector."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from app.research_lab import team_action_repair as action,team_assistance_repair as assistance,team_rejection as rejection
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env,lead_start,initial_owner,accept,decision
from test_team_owner_helper_repair_transport import progress
from test_team_dispatch import sample_reply


def test_v1_closed_initial_event_continues_same_family_with_fresh_paid_repair(initial_owner,tmp_path):
    s=initial_owner
    accept(s,s['packet'],decision(s['packet']))
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],task['task_id'])
    a=progress('方法A：先核原合成目录的资料身份。')
    s['outputs'].append(a);assert s['provider'].role('data',request)==a
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=a['task_progress'])
        request=dispatch.dispatch(db,s['version'],task['task_id'])
    s['outputs'].append(a);assert s['provider'].role('data',request)==a
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(ValueError) as error:
            dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=a['task_progress'])
        dispatch.collect(db,s['version'],task['task_id'],binding=request['binding'],error=str(error.value),rejected_reply=a)
        current=action.base(db,s['version'],task['task_id'],project=s['project'])
        assert current['kind']=='primary' and current['protocol']=='team_role_origin_v2'
        legacy={key:deepcopy(value) for key,value in current.items() if key!='protocol'}
        assert 'parent_origin' not in legacy and 'parent_task_id' not in legacy
        errors=rejection.safe_action_errors(legacy,a,error.value)
        # Reconstitute the exact closed v1 initial-event format against genuine
        # current paid role requests. This is not a naturally surviving old job,
        # and never uses caller field absence to enter the new-record writer.
        with pytest.raises(ValueError):
            rejection.record(db,s['version'],'task_action',legacy['origin_ticket'],raw=a,
                errors=errors,producer=legacy['origin_producer'],origin=legacy)
        assert rejection.replay(db,s['version'],'task_action',legacy['origin_ticket']) is None
        event=dict(op='rejected',raw=a,errors=rejection._errors(errors,evidence=legacy,stage='task_action'),
                   producer=legacy['origin_producer'],origin=legacy)
        rejection._append(db,s['version'],'task_action',legacy['origin_ticket'],[],event)
        original=rejection.history(db,s['version'],'task_action',legacy['origin_ticket'])[0]
        original_body=db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(original['binding'],)).fetchone()[0]
        family=rejection.replay(db,s['version'],'task_action',legacy['origin_ticket'])
        assert family['origin_protocol']=='team_role_origin_v1' and family['claims']==[]
        assert action.require_base(db,s['version'],family['origin'],current=True)==legacy
        claim=rejection.prepare(db,s['version'],'task_action',legacy['origin_ticket'],base_request=family['origin'],project=s['project'])
        assert claim['evidence']==legacy and 'protocol' not in claim['evidence']
    with closing(sqlite3.connect(s['root']/'metadata.sqlite')) as db:
        before_receipts=db.execute('SELECT * FROM model_receipts ORDER BY grant_id,request_key').fetchall()
        before_grants=db.execute('SELECT * FROM model_grants ORDER BY grant_id').fetchall()
    b=progress('方法B：按可回答内容和实际缺口分别核查，并明确用途。')
    ticket=rejection.ticket(s['project'],claim);s['outputs'].append(b)
    actual=s['provider'].repair_role('data',claim,ticket)
    producer=dict(slot='repair_data',ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        action.receive(db,s['version'],task['task_id'],packet=claim,raw=actual,producer=producer)
        family=rejection.replay(db,s['version'],'task_action',legacy['origin_ticket'])
        assert family['status']=='accepted' and family['origin']==legacy
        applied=next(row['event']['action_receipt'] for row in dispatch._history(db,s['version'])
                     if row['event']['op']=='action_repair_begin' and row['event']['task_id']==task['task_id'])
        assert db.execute('SELECT body FROM specialist_rounds WHERE binding=?',(original['binding'],)).fetchone()[0]==original_body
        assert rejection.history(db,s['version'],'task_action',legacy['origin_ticket'])[0]==original
        following=dispatch.dispatch(db,s['version'],task['task_id'])
    transport.verify_action_repair_completion(s['root'],s['project'],s['version'],s['chain'],applied,b['task_progress'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',following)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],task['task_id'],binding=following['binding'],reply=raw)
    assert s['provider'].known_role_repair('data',claim,ticket)==b
    with closing(sqlite3.connect(s['root']/'metadata.sqlite')) as db:
        assert all(row in db.execute('SELECT * FROM model_receipts').fetchall() for row in before_receipts)
        assert all(row in db.execute('SELECT * FROM model_grants').fetchall() for row in before_grants)
    assert s['calls']==['owner_work','data','data','repair_data','data']
    (tmp_path/'v1-engineering-projection.json').write_text(json.dumps(dict(kind='fixed_engineering_v1_initial_event',
        source_kind='primary',stage='task_action',original_event_binding=original['binding'],
        original_event_unchanged=True,original_model_receipts_grants_unchanged=True,repair_ticket=ticket,
        same_family=legacy['origin_ticket'],calls=s['calls'],natural_old_source=False,ttl_or_chain_changed=False),indent=2)+'\n',encoding='utf8')


def test_direct_assistance_final_repair_has_actual_repair_producer_and_returns_to_owner(initial_owner):
    s=initial_owner
    ask_packet=deepcopy(s['packet'])
    accept(s,ask_packet,dict(ask_role=dict(role='observer',question='核合成资料可答边界。',
        decision_use='帮助本人明确后续任务及限制。',refs=sorted(ask_packet['materials']),continuation=None)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],helper['task_id'])
    # Explicit malformed-format fixture for this distinct final producer path;
    # it is not a spontaneous research judgment or a fabricated work/receipt.
    raw=dict(status='supported',refs=['dataset'])
    s['outputs'].append(raw);assert s['provider'].role('observer',request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(ValueError) as error:peer.PeerAnswer.model_validate(raw)
        dispatch.collect(db,s['version'],helper['task_id'],binding=request['binding'],
            error='PeerAnswer lacks the required finding field.',rejected_reply=raw)
        base=assistance.base(db,s['version'],helper['task_id'],project=s['project'])
        assert base['protocol']=='team_role_origin_v2' and base['parent_task_id'] is None
        rejection.record(db,s['version'],'assistance',base['origin_ticket'],raw=raw,
            errors=rejection.safe_assistance_errors(base,raw,error.value),producer=base['origin_producer'],origin=base)
        claim=rejection.prepare(db,s['version'],'assistance',base['origin_ticket'],base_request=base,project=s['project'])
    answer=dict(status='supported',finding='目录支持资料身份说明；实际覆盖仍未核实，需保留该限制。',refs=['dataset'])
    ticket=rejection.ticket(s['project'],claim);s['outputs'].append(answer)
    actual=s['provider'].repair_role('observer',claim,ticket)
    producer=dict(slot='repair_observer',ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        assistance.receive(db,s['version'],helper['task_id'],packet=claim,raw=actual,producer=producer)
        consultation=peer.view(db,s['version'],helper['request_id'])
        message=consultation['answer']
        assert message['op']=='repair_answer' and message['repair_stage']=='assistance'
        assert message['producer']==producer and message['binding']==request['binding']
        work=dispatch.ws.view(db,dispatch.status(db,s['version'])['notebook'])['work'][message['work_id']]
        assert work['raw']['producer']==producer and work['raw']['repair_binding']==claim['binding']
        packet=owner.prepare(db,s['version'],s['wid'])
    transport.verify_role_repair_completion(s['root'],s['project'],s['version'],s['chain'],helper['task_id'],request['binding'],answer,producer)
    assert any(item['message']['producer']==producer for item in packet['peer_messages'] if item['message']['op']=='repair_answer')
    receipt=accept(s,packet,progress('本人已读实际修订终态，按有据意见继续明确职责边界。'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    assert s['provider'].known_role_repair('observer',claim,ticket)==answer
    assert s['calls']==['owner_work','observer','repair_observer','owner_work']
