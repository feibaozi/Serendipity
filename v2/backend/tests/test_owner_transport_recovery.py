"""Fixed metadata tests; health and grants below are engineering fixtures."""
import json
import sqlite3
import pytest
from app.research_lab import owner_transport_recovery as recovery
from app.research_lab.planning import canonical, seal


def fixture():
    db=sqlite3.connect(':memory:')
    db.executescript("CREATE TABLE chain_model_links(chain_id,grant_id,request_key,project_id,round_number); CREATE TABLE model_grants(grant_id PRIMARY KEY,document,revoked); CREATE TABLE model_receipts(grant_id,request_key,token_charge,cost_charge,input_document,result,PRIMARY KEY(grant_id,request_key));")
    wire=[dict(role='system',content='fixed'),dict(role='user',content=canonical(dict(project='p',version='v',owner_work_id='o',binding='s')))]
    grant=dict(grant_id='old',project_id='p',chain_id='c',round_number=1,purpose='precompute_team:owner_work',protocol_id='precompute_team:owner_work',mode='live',external_allowed=True,packet_hash=seal(wire),route_hash='route')
    result=dict(request_key='ticket',mode='live',status='unknown',transport_phase='local_pre_send_rejected',http_status=None,elapsed_ms=None,usage=None,error_type='ValueError')
    db.execute('INSERT INTO model_grants VALUES (?,?,1)',('old',canonical(grant)))
    db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,1)',('c','old','ticket','p'))
    db.execute('INSERT INTO model_receipts VALUES (?,?,0,0,?,?)',('old','ticket',canonical(wire),canonical(result)))
    db.commit()
    source=dict(kind=recovery.KIND,route_hash='route',project='p',version='v',job_id='j',chain_id='c',round_number=1,owner_work_id='o',step_binding='s',ticket='ticket',parent_grant='old',wire_hash=seal(wire),grant_hash=seal(grant),result_hash=seal(result),operator='fixed',reason='fixed reviewed local failure',request_id='1'*64,health=dict(route_hash='route',probed_after_result_hash=seal(result),checked_at_ns=1,accounts=[dict(account='0',http_status=200,is_available=True)]))
    return db,wire,source



def reserved_child(db,wire,child='new',**changes):
    grant=json.loads(db.execute('SELECT document FROM model_grants WHERE grant_id=?',('old',)).fetchone()[0])
    grant.update(grant_id=child,**changes)
    result=dict(request_key='ticket',mode='live',status='unknown',transport_phase='reserved')
    db.execute('INSERT INTO model_grants VALUES (?,?,0)',(child,canonical(grant)))
    db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,1)',(grant['chain_id'],child,'ticket','p'))
    db.execute('INSERT INTO model_receipts VALUES (?,?,0,0,?,?)',(child,'ticket',canonical(wire),canonical(result)))
    return grant

def test_single_source_cas_and_rollback():
    db,wire,source=fixture()
    binding=recovery.append_source(db,source)
    assert recovery.append_source(db,source)==binding
    assert recovery.resolve(db,'p','ticket',wire=wire)['pending']==binding
    db.commit()
    db.execute('BEGIN IMMEDIATE')
    child=reserved_child(db,wire)
    recovery.bind(db,'p','ticket',child,wire)
    db.rollback()
    assert recovery.resolve(db,'p','ticket',wire=wire)['pending']==binding
    db.execute('BEGIN IMMEDIATE')
    child=reserved_child(db,wire)
    recovery.bind(db,'p','ticket',child,wire)
    with pytest.raises(ValueError): recovery.bind(db,'p','ticket',dict(grant_id='other',packet_hash=seal(wire),route_hash='route'),wire)
    db.rollback()
    assert recovery.resolve(db,'p','ticket',wire=wire)['grant']['grant_id']=='old'


@pytest.mark.parametrize('change',[
    dict(transport_phase='transport_authorized'),dict(transport_phase=None),dict(transport_phase='provider_returned'),
    dict(http_status=200),dict(elapsed_ms=0),dict(content='{}'),dict(request_id='provider'),dict(usage={}),dict(status='returned')])
def test_actual_unknown_or_provider_evidence_is_not_recoverable(change):
    db,wire,source=fixture()
    result=json.loads(db.execute('SELECT result FROM model_receipts').fetchone()[0]);result.update(change)
    db.execute('UPDATE model_receipts SET result=?',(canonical(result),))
    source['result_hash']=seal(result);source['health']['probed_after_result_hash']=seal(result)
    with pytest.raises(ValueError): recovery.append_source(db,source)


def test_health_wire_and_parent_are_exact():
    for key,value in [('parent_grant','other'),('wire_hash','f'*64),('grant_hash','f'*64),('owner_work_id','other'),('step_binding','other'),('route_hash','other')]:
        db,wire,source=fixture();source[key]=value
        with pytest.raises(ValueError): recovery.append_source(db,source)
    db,wire,source=fixture();source['health']['accounts'][0]['is_available']=False
    with pytest.raises(ValueError): recovery.append_source(db,source)


def test_resolver_accepts_only_one_source_bound_same_wire_successor():
    db,wire,source=fixture();binding=recovery.append_source(db,source);db.commit()
    db.execute('BEGIN IMMEDIATE')
    grant=reserved_child(db,wire)
    recovery.bind(db,'p','ticket',grant,wire)
    result=dict(request_key='ticket',mode='live',status='returned',transport_phase='provider_returned')
    db.execute('UPDATE model_grants SET revoked=1 WHERE grant_id=?',('new',))
    db.execute('UPDATE model_receipts SET result=? WHERE grant_id=?',(canonical(result),'new'))
    db.commit()
    assert recovery.resolve(db,'p','ticket',wire=wire)['grant']['grant_id']=='new'
    # An unknown after actual authorization cannot obtain another continuation.
    result.update(status='unknown',transport_phase='transport_authorized',elapsed_ms=0)
    db.execute('UPDATE model_receipts SET result=? WHERE grant_id=?',(canonical(result),'new'))
    second=dict(source,parent_grant='new',grant_hash=seal(grant),result_hash=seal(result),request_id='2'*64)
    second['health']=dict(source['health'],probed_after_result_hash=seal(result))
    with pytest.raises(ValueError): recovery.append_source(db,second)
    db.execute('DELETE FROM owner_transport_recovery_bindings')
    with pytest.raises(ValueError): recovery.resolve(db,'p','ticket',wire=wire)


def test_reject_health_bound_to_other_route():
    db,wire,source=fixture();source['health']['route_hash']='other'
    with pytest.raises(ValueError): recovery.append_source(db,source)


@pytest.mark.parametrize('changes',[dict(chain_id='other'),dict(route_hash='other')])
def test_wrong_child_reservation_cannot_consume_source(changes):
    db,wire,source=fixture();binding=recovery.append_source(db,source);db.commit()
    db.execute('BEGIN IMMEDIATE')
    child=reserved_child(db,wire,**changes)
    with pytest.raises(ValueError): recovery.bind(db,'p','ticket',child,wire)
    assert db.execute('SELECT count(*) FROM owner_transport_recovery_bindings').fetchone()[0]==0
    db.rollback()
    assert recovery.resolve(db,'p','ticket',wire=wire)['pending']==binding
