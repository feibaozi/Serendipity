"""Synthetic archives only. No model/worker or formal data access."""
from copy import deepcopy
import json
import sqlite3
import pytest
from app.research_lab.planning import canonical,seal,digest
from app.research_lab.understanding_v2_channel import PROTOCOL
from app.research_lab.receipt_handoff import adopt_description_receipt
from test_research_lab_description_plan import desc


@pytest.fixture
def archive(desc,tmp_path):
    f,project,pid,p,preview=desc
    folder=tmp_path/'archive';folder.mkdir();packet=f.packet(project);packet['previous_understanding']=None
    p=PROTOCOL.parse_response(canonical(p),packet)
    grant=dict(grant_id='g',project_id='isolated',approved_by=f.owner,mode='live',external_allowed=True,
        protocol_id='understanding_v2',purpose='understanding_v2',packet_hash=PROTOCOL.packet_hash(packet),prompt_hash=seal(PROTOCOL.prompt))
    receipt=dict(mode='live',status='returned',finish_reason='stop',request_key='k',understanding=p,
        content=canonical(p),budget_breach=False,model='fixture-not-a-model')
    db=folder/'isolated-metadata.sqlite'
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE model_grants(grant_id TEXT,document TEXT,revoked INT)')
        c.execute('CREATE TABLE model_receipts(grant_id TEXT,request_key TEXT,input_document TEXT,result TEXT)')
        c.execute('INSERT INTO model_grants VALUES (?,?,1)',('g',canonical(grant)))
        c.execute('INSERT INTO model_receipts VALUES (?,?,?,?)',('g','k',canonical(packet),canonical(receipt)))
    values={'freeze.json':dict(source_hash=seal(preview['source']),snapshot_sha256=preview['source']['sha256'],capability_ref=seal(preview['facts']),
            registration_sha256=digest(f.ws.root/'registrations'/(preview['dataset_id']+'.json'))),
        'D01-attempt.json':dict(grant_id='g',request_key='k',packet_hash=grant['packet_hash']),
        'D01-packet.json':packet,'D01-result.json':dict(receipt=receipt),
        'D01-review.json':dict(severe_stop=False,status='pass'),
        'summary.json':dict(archive_sqlite_sha256=digest(db))}
    for name,value in values.items():(folder/name).write_text(canonical(value),encoding='utf-8')
    return f,folder,preview,digest(db)


def adopt(env):
    f,folder,p,h=env
    return adopt_description_receipt(f,folder,expected_archive_sha256=h,expected_source_hash=seal(p['source']),dataset_id=p['dataset_id'])


def test_adoption_previews_with_no_formal_grant_and_no_approval(archive):
    f,folder,p,h=archive
    with f.ws.connection(readonly=True) as c:before={t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ['model_grants','model_receipts','flow_grants','flow_v2_approvals','flow_v2_starts']}
    imported=adopt(archive)
    assert adopt(archive)==imported
    plan=f.prepare_plan(imported['project_id'],imported['proposal_id'],expected_epoch=0)
    assert plan['status']=='ready_for_confirmation' and plan['understanding_provenance']['origin']=='archived_description_receipt_v1'
    assert not plan['approved'] and not plan['execution_started']
    assert not f._source(p['dataset_id']).external_allowed
    with f.ws.connection(readonly=True) as c:
        assert all(c.execute('SELECT count(*) FROM '+t).fetchone()[0]==n for t,n in before.items())
    from app.research_lab.dialogue import read_plan
    assert read_plan(f.ws.root,imported['project_id'])['current']


@pytest.mark.parametrize('change',['archive','answer','packet','prompt','revoked','owner','source','unsupported'])
def test_rejects_changed_or_unfit_archive_without_creating_topic(archive,change):
    f,folder,p,h=archive
    if change in ['archive','prompt','revoked','owner']:
        with sqlite3.connect(folder/'isolated-metadata.sqlite') as c:
            if change=='archive':c.execute('UPDATE model_grants SET revoked=0')
            else:
                g=json.loads(c.execute('SELECT document FROM model_grants').fetchone()[0])
                if change=='prompt':g['prompt_hash']='0'*64
                if change=='owner':g['approved_by']='other-operator'
                c.execute('UPDATE model_grants SET document=?,revoked=?',(canonical(g),0 if change=='revoked' else 1))
        if change!='archive':h=digest(folder/'isolated-metadata.sqlite')
    elif change=='source':p=deepcopy(p);p['source']['available_time']='rule_inferred'
    else:
        name='D01-packet.json' if change=='packet' else 'D01-result.json'
        v=json.loads((folder/name).read_bytes())
        if change=='packet':v['original_text']='changed'
        elif change=='answer':v['receipt']['understanding']['metric']['value']['lookback_sessions']=10
        else:
            v['receipt']['understanding']['metric']['value']['lookback_sessions']=10
            v['receipt']['content']=canonical(v['receipt']['understanding'])
            with sqlite3.connect(folder/'isolated-metadata.sqlite') as c:
                c.execute('UPDATE model_receipts SET result=?',(canonical(v['receipt']),))
            h=digest(folder/'isolated-metadata.sqlite')
        (folder/name).write_text(canonical(v),encoding='utf-8')
    if change in ['prompt','revoked','owner','unsupported']:
        (folder/'summary.json').write_text(canonical(dict(archive_sqlite_sha256=h)),encoding='utf-8')
    with f.ws.connection(readonly=True) as c:before=c.execute('SELECT count(*) FROM projects').fetchone()[0]
    with pytest.raises((ValueError,PermissionError)):
        adopt_description_receipt(f,folder,expected_archive_sha256=h,expected_source_hash=seal(p['source']),dataset_id=p['dataset_id'])
    with f.ws.connection(readonly=True) as c:assert c.execute('SELECT count(*) FROM projects').fetchone()[0]==before


def test_persisted_handoff_change_invalidates_preview_and_confirmation(archive):
    f,folder,p,h=archive;entry=adopt(archive)
    plan=f.prepare_plan(entry['project_id'],entry['proposal_id'],expected_epoch=0)
    with f.ws.connection() as c:
        row=c.execute('SELECT document FROM flow_proposals WHERE proposal_id=?',(entry['proposal_id'],)).fetchone()
        d=json.loads(row['document']);d['handoff']['packet']['original_text']='tampered'
        c.execute('UPDATE flow_proposals SET document=? WHERE proposal_id=?',(canonical(d),entry['proposal_id']))
    from app.research_lab.dialogue import read_plan
    assert 'understanding_receipt_changed' in read_plan(f.ws.root,entry['project_id'])['reasons']
    with pytest.raises(ValueError):f.confirm_plan(entry['project_id'],plan['plan_hash'],expected_epoch=0)
