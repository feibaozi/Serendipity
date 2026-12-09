"""Only proven pre-send account failures may acquire one same-ticket successor."""
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.research_lab import role_transport_recovery as recovery
from app.research_lab.planning import canonical, seal


@pytest.fixture
def attempt():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE model_grants(grant_id TEXT PRIMARY KEY,document TEXT,revoked INTEGER)')
    db.execute('CREATE TABLE model_receipts(grant_id TEXT,request_key TEXT,input_document TEXT,result TEXT)')
    db.execute('CREATE TABLE chain_model_links(project_id TEXT,request_key TEXT,chain_id TEXT,grant_id TEXT,round_number INTEGER)')
    recovery._schema(db)
    wire = [dict(role='system',content='Synthetic contract.'),dict(role='user',content='Synthetic task.')]
    grant = dict(grant_id='parent',project_id='project',chain_id='chain',round_number=1,
                 purpose='precompute_team:data',protocol_id='precompute_team:data',mode='live',
                 external_allowed=True,packet_hash=seal(wire),route_hash='route')
    result = dict(request_key='ticket',mode='live',status='unknown',transport_phase='local_pre_send_rejected',
                  error_type='NoVerifiedAvailableAccount')
    insert(db, grant, wire, result, revoked=1)
    yield db, grant, wire, result
    db.close()


def insert(db, grant, wire, result, revoked=0):
    db.execute('INSERT INTO model_grants VALUES (?,?,?)',(grant['grant_id'],canonical(grant),revoked))
    db.execute('INSERT INTO model_receipts VALUES (?,?,?,?)',(grant['grant_id'],'ticket',canonical(wire),canonical(result)))
    db.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,1)',('project','ticket','chain',grant['grant_id']))


def source(db, grant, wire, result):
    doc = dict(kind=recovery.KIND,project='project',ticket='ticket',slot='data',parent_grant=grant['grant_id'],
               chain_id='chain',wire_hash=seal(wire),grant_hash=seal(grant),result_hash=seal(result),
               route_hash='route',operator='owner',reason='Account health restored.',
               health=dict(route_hash='route',probed_after_result_hash=seal(result),checked_at_ns=1,
                           accounts=[dict(http_status=200,is_available=True)]))
    binding = seal(doc)
    recovery._source(db,binding,doc)
    db.execute('INSERT INTO role_transport_recoveries VALUES (?,?,?,?,?,?)',
               (binding,'project','ticket',grant['grant_id'],'request',canonical(doc)))
    return binding


def test_same_ticket_successor_binds_once_and_preserves_original(attempt):
    db, parent, wire, result = attempt
    original = db.execute('SELECT result FROM model_receipts WHERE grant_id=?',('parent',)).fetchone()[0]
    binding = source(db,parent,wire,result)
    assert recovery.resolve(db,'project','ticket',slot='data')['pending']==binding
    child = dict(parent,grant_id='child')
    reserved = dict(request_key='ticket',mode='live',status='unknown',transport_phase='reserved')
    insert(db,child,wire,reserved)
    recovery.bind(db,'project','ticket',child,wire,'data')
    current = recovery.resolve(db,'project','ticket',slot='data',chain='chain',wire=wire)
    assert current['grant']['grant_id']=='child' and current['pending'] is None
    with pytest.raises(ValueError):
        recovery.require_send(db,'project','ticket','competing',wire,'data')
    assert db.execute('SELECT result FROM model_receipts WHERE grant_id=?',('parent',)).fetchone()[0]==original
    assert db.execute('SELECT count(*) FROM role_transport_recovery_attempts').fetchone()[0]==1


@pytest.mark.parametrize('change', [dict(transport_phase='transport_authorized'), dict(transport_phase='reserved'),
    dict(status='returned'),dict(error_type='TimeoutError'),dict(elapsed_ms=1),dict(http_status=200),dict(content='response')])
def test_ambiguous_or_completed_attempt_never_becomes_recoverable(attempt,change):
    db, grant, wire, result = attempt
    result.update(change)
    db.execute('UPDATE model_receipts SET result=?',(canonical(result),))
    with pytest.raises(ValueError):
        source(db,grant,wire,result)
    assert db.execute('SELECT count(*) FROM role_transport_recoveries').fetchone()[0]==0


def test_recovery_does_not_accept_changed_role_wire_or_chain(attempt):
    db, grant, wire, result = attempt
    source(db,grant,wire,result)
    for args in [dict(slot='display'),dict(slot='data',wire=[]),dict(slot='data',chain='other')]:
        with pytest.raises(ValueError):
            recovery.resolve(db,'project','ticket',**args)


def test_unavailable_accounts_cannot_attest_recovery(attempt):
    db, grant, wire, result = attempt
    source(db,grant,wire,result)
    raw=db.execute('SELECT document FROM role_transport_recoveries').fetchone()[0]
    doc=json.loads(raw)
    doc['health']['accounts'][0]['is_available']=False
    with pytest.raises(ValueError):
        recovery._source(db,seal(doc),doc)


def test_two_reservation_writers_bind_only_one_successor(attempt,tmp_path):
    db,parent,wire,result=attempt
    source(db,parent,wire,result)
    db.commit()
    path=tmp_path/'attempts.sqlite'
    with sqlite3.connect(path) as target:
        db.backup(target)
    def compete(index):
        child=dict(parent,grant_id='child'+str(index))
        reserved=dict(request_key='ticket',mode='live',status='unknown',transport_phase='reserved')
        try:
            with sqlite3.connect(path) as writer:
                writer.execute('BEGIN IMMEDIATE')
                recovery.require_send(writer,'project','ticket',child['grant_id'],wire,'data')
                insert(writer,child,wire,reserved)
                recovery.bind(writer,'project','ticket',child,wire,'data')
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(compete,range(2)))==[False,True]
    with sqlite3.connect(path) as reader:
        assert reader.execute('SELECT count(*) FROM model_receipts').fetchone()[0]==2
        assert reader.execute('SELECT count(*) FROM role_transport_recovery_attempts').fetchone()[0]==1
        assert recovery.resolve(reader,'project','ticket',slot='data')['pending'] is None
