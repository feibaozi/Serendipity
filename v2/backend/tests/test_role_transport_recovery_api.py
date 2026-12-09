"""A normal role job resumes a proven local rejection on its original ticket."""
from contextlib import closing
import json
import sqlite3
import time

import pytest

from app.api import research_role_transport as transport, research_team_worker as worker, research_lab as api, research_team_tools as tools
from app.research_lab import dialogue, owner_transport_recovery, role_transport_recovery
from app.research_lab import team_dispatch as dispatch, team_research_rounds, specialist_rounds, team_rejection
from app.research_lab.planning import seal
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data
from test_research_lab_dialogue_u2 import ROUTE


class StopAtOwner(BaseException):
    pass


@pytest.mark.parametrize('initial_phase', ['local_pre_send_rejected','transport_authorized'])
@pytest.mark.parametrize('failure_slot', ['data','tool_data','repair_data'])
def test_original_role_job_recovers_only_proven_local_account_failure(initial_owner,env,monkeypatch,initial_phase,failure_slot):
    s=initial_owner
    task,packet=prepare_data(s)
    with closing(sqlite3.connect(s['path'])) as db,db:
        publication=dispatch.require_primary_publication(db,s['version'])
        team_research_rounds.publish(db,s['version'],s['project'],publication['binding'])
    monkeypatch.setattr(worker,'configured_route',lambda:dict(ROUTE))
    def factory(**kwargs):
        return transport.team_provider(s['root'],s['project'],**kwargs)
    job=worker.enqueue(s['root'],s['project'],s['version'],factory)
    calls=[]
    def reject(route,wire,output,*,before_send,build_messages,native_request=False):
        slot=build_messages.__self__.purpose
        if failure_slot=='tool_data' and slot=='precompute_team:data':
            before_send()
            return dict(content=json.dumps(dict(tool_request=dict(op='catalogue_discover'))),finish_reason='stop',usage=None)
        if failure_slot=='repair_data' and slot=='precompute_team:data':
            before_send()
            return dict(content=json.dumps(dict(invalid='Fixed rejected original role response.')),finish_reason='stop',usage=None)
        assert slot=='precompute_team:'+failure_slot
        if initial_phase=='transport_authorized':
            before_send()
            raise OSError('Fixed outcome remains unknown.')
        raise transport.model_channel.NoVerifiedAvailableAccount('Fixed account unavailable.')
    monkeypatch.setattr(transport.model_channel,'send_once',reject)
    assert worker.consume_one(s['root'],job_id=job.job_id)
    row,=worker._rows(s['root'],'job_id=?',(job.job_id,))
    assert row['state']=='needs_reconciliation'
    recovery_packet=packet
    ticket=transport.task_ticket(s['project'],s['version'],packet)
    if failure_slot=='tool_data':
        with closing(sqlite3.connect(s['path'])) as db:
            result=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],0)[0]['result']
        recovery_packet=dict(packet=packet,turn=0,result=result)
        ticket=seal(['precompute_team_tool',s['project'],s['version'],'data',packet['binding'],0])
    elif failure_slot=='repair_data':
        with closing(sqlite3.connect(s['path'])) as db:
            family=team_rejection.replay(db,s['version'],'primary',ticket)
            recovery_packet=family['claim']
        ticket=transport.role_repair_ticket(s['project'],s['version'],recovery_packet)
    with dialogue.connection(s['root']) as db:
        original,=db.execute('SELECT grant_id,result FROM model_receipts WHERE request_key=?',(ticket,)).fetchall()
        original_grant,original_raw=original
        assert json.loads(original_raw)['transport_phase']==initial_phase
    availability=[False]
    probes=[]
    def healthy(route):
        probes.append(availability[0])
        return dict(route_hash=seal(route),checked_at_ns=time.time_ns(),accounts=[dict(account='0',http_status=200,is_available=availability[0])])
    monkeypatch.setattr(owner_transport_recovery,'_probe_accounts',healthy)
    body=dict(review_version=s['version'],slot=failure_slot,packet=recovery_packet,original_ticket=ticket,
              original_grant=original_grant,request_id='a'*64,reason='Fixed account health restored.')
    url='/projects/'+s['project']+'/team-review/jobs/'+job.job_id+'/role-transport-recovery'
    failures=[]
    original_read=api._read
    def observed_read(fn,*args):
        def observe():
            try:
                return fn(*args)
            except Exception as error:
                failures.append(type(error).__name__+': '+str(error))
                raise
        return original_read(observe)
    monkeypatch.setattr(api,'_read',observed_read)
    response=env.client.post(url,json=body)
    if initial_phase=='transport_authorized':
        assert response.status_code==409,response.text
        assert probes==[]
        assert not role_transport_recovery.pending_sources(s['root'],s['project'],s['version'],job.job_id)
        with dialogue.connection(s['root']) as db:
            assert db.execute('SELECT count(*) FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0]==1
        return
    assert response.status_code==201 and response.json()['state']=='accounts_unavailable',response.text
    assert not role_transport_recovery.pending_sources(s['root'],s['project'],s['version'],job.job_id)
    with dialogue.connection(s['root']) as db:
        assert db.execute('SELECT count(*) FROM model_receipts WHERE request_key=?',(ticket,)).fetchone()[0]==1
    availability[0]=True
    response=env.client.post(url,json=body)
    assert response.status_code==201,(response.text,failures)
    assert env.client.post(url,json=body).json()==response.json()
    def returned(route,wire,output,*,before_send,build_messages,native_request=False):
        slot=build_messages.__self__.purpose
        if slot!='precompute_team:'+failure_slot:
            raise StopAtOwner
        before_send()
        calls.append(slot)
        raw=dict(observed=None,refs=[],limits=[dict(kind='missing',text='Only the fixed metadata scope is known.',
            refs=['_question'],recheck='Provide versioned observation evidence.')])
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',returned)
    with pytest.raises(StopAtOwner):
        for _ in range(6):
            worker.consume_one(s['root'])
    with closing(sqlite3.connect(s['path'])) as db:
        current=dispatch.status(db,s['version'])['tasks'][task['task_id']]
        assert current['state']=='returned' and current['work_id']
    with dialogue.connection(s['root']) as db:
        attempts=db.execute('SELECT grant_id,result FROM model_receipts WHERE request_key=?',(ticket,)).fetchall()
        assert len(attempts)==2
        assert next(raw for grant,raw in attempts if grant==original_grant)==original_raw
        resolved=role_transport_recovery.resolve(db,s['project'],ticket,slot=failure_slot,chain=s['chain'])
        assert resolved['result']['status']=='returned' and resolved['pending'] is None
    assert calls==['precompute_team:'+failure_slot]
    assert env.client.post(url,json=body).json()==response.json()
    if failure_slot=='repair_data':
        assert s['provider'].known_role_repair('data',recovery_packet,ticket)['observed'] is None
    else:
        with specialist_rounds.read_snapshot(s['path']) as db:
            raw,_=transport.known_role_completion(db,s['root'],s['project'],s['version'],s['chain'],packet)
            assert raw['observed'] is None
    assert calls==['precompute_team:'+failure_slot]
